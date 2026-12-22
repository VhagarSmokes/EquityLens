"""Explicit, operator-only ingestion. No web endpoint can name a local file."""

import argparse
from datetime import date
import json
import csv
import hashlib
import io
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path


if __package__:
    from . import semantic_pg as pg
    from .retrieval import MODEL, ROOT, embed, rank
else:
    import semantic_pg as pg
    from retrieval import MODEL, ROOT, embed, rank

DEFAULT = ROOT / "private" / "filings.sqlite3"


def pages(path):
    if path.stat().st_size > 12_000_000:
        raise ValueError("12 MB maximum")
    raw = path.read_bytes()
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(io.BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 400:
            raise ValueError("Use unlocked PDFs up to 400 pages")
        texts = [p.extract_text() or "" for p in pdf.pages]
    elif ext in {".csv", ".txt"}:
        text = raw.decode("utf-8-sig")
        if ext == ".csv":
            reader = csv.reader(io.StringIO(text), strict=True)
            head = next(reader, [])
            lines = []
            for row in reader:
                if len(row) != len(head):
                    raise ValueError("CSV width mismatch")
                lines.append(" | ".join(k + " = " + v for k, v in zip(head, row)))
            text = "\n".join(lines)
        texts = text.split(chr(12))
    else:
        raise ValueError("Expected PDF, TXT or CSV")
    if sum(map(len, texts)) > 2000000:
        raise ValueError("Text exceeds 2,000,000 characters")
    chunks = []
    for page, txt in enumerate(texts, 1):
        words = txt.split()
        for i in range(0, len(words), 80):
            chunk = " ".join(words[i : i + 95])
            if len(chunk) > 2000 or "\x00" in chunk:
                raise ValueError("Unexpected binary or overlong content")
            chunks.append((page, chunk))
            if i + 95 >= len(words):
                break
    if not 0 < len(chunks) <= 2600:
        raise ValueError("Need 1–2600 text chunks. Scans require OCR before import.")
    return hashlib.sha256(raw).hexdigest(), chunks


@contextmanager
def connect(db):
    if db == DEFAULT and pg.configured():
        with pg.connect("filing") as handle:
            yield handle
        return
    db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    c = sqlite3.connect(db)
    try:
        c.execute("PRAGMA secure_delete=ON")
        c.execute(
            "CREATE TABLE IF NOT EXISTS chunks (name TEXT,version TEXT,encoder TEXT,ticker TEXT,period TEXT,filed TEXT,page INTEGER,seq INTEGER,excerpt TEXT,vector BLOB,PRIMARY KEY(ticker,name,version,filed,seq))"
        )
        with c:
            yield c
    finally:
        c.close()


def scope(ticker, when):
    if not re.fullmatch(r"[A-Z0-9&.-]{1,30}", ticker):
        raise ValueError("Use a ticker such as INFY.NS")
    value = date.fromisoformat(when)
    if value.isoformat() != when or value > date.today():
        raise ValueError("Use a real date through today, YYYY-MM-DD")
    return value


def add(ticker, period, filed, path, db=DEFAULT):
    if scope(ticker, period) > scope(ticker, filed):
        raise ValueError("Fiscal period ends after filing date")
    version, parts = pages(path)
    with connect(db) as c:
        previous = c.execute(
            "SELECT period FROM chunks WHERE ticker=? AND version=? AND filed=? LIMIT 1",
            (ticker, version, filed),
        ).fetchone()
        if previous:
            if str(previous[0]) != period:
                raise ValueError("Fiscal date differs for identical content")
            return 0
        if (
            c.execute(
                "SELECT count(*) FROM chunks WHERE ticker=?", (ticker,)
            ).fetchone()[0]
            + len(parts)
            > 10000
        ):
            raise ValueError("Per-issuer limit reached")
        vectors = embed([txt for _, txt in parts])
        c.executemany(
            "INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    path.name,
                    version,
                    MODEL,
                    ticker,
                    period,
                    filed,
                    page,
                    i,
                    t,
                    v.astype("<f4").tobytes(),
                )
                for i, ((page, t), v) in enumerate(zip(parts, vectors), 1)
            ],
        )
        return len(parts)


def find(ticker, asof, question, db=DEFAULT, method="reranked"):
    scope(ticker, asof)
    if not question.strip() or len(question) > 500:
        raise ValueError("Query must contain 1 to 500 characters")
    if not db.exists() and not (db == DEFAULT and pg.configured()):
        return []
    with connect(db) as c:
        sql = "SELECT name,version,period,filed,page,seq,excerpt,vector FROM chunks WHERE ticker=? AND encoder=? AND filed<=? AND period<=?"
        params = (ticker, MODEL, asof, asof)
        hits = (
            c.candidates(sql, params, embed([question])[0])
            if isinstance(c, pg.Index)
            else c.execute(sql + " ORDER BY filed DESC,version,seq", params)
        )
        rows = [
            dict(
                source=n,
                version=v,
                ticker=ticker,
                period=str(p),
                filed=str(f),
                page=page,
                chunk=i,
                text=t,
                vector=pg.decode(b),
            )
            for n, v, p, f, page, i, t, b in hits
        ]
    results = rank(question, rows, method, k=10)
    return [
        x
        for x in results
        if (
            x["bm25"] > 0
            if method == "lexical"
            else x["cosine"] >= 0.35
            or (
                method in ("hybrid", "reranked")
                and x["bm25"] > 0
                and x["cosine"] >= 0.18
            )
        )
    ][:3]


def main():
    p = argparse.ArgumentParser(description="Private, issuer-specific filing evidence")
    sub = p.add_subparsers(dest="action", required=True)
    ingest = sub.add_parser("index")
    lookup = sub.add_parser("search")
    delete = sub.add_parser("remove")
    for cmd in (lookup, ingest, delete):
        cmd.add_argument("ticker", type=str.upper)
    ingest.add_argument("period")
    ingest.add_argument("filed")
    ingest.add_argument("path", type=Path)
    lookup.add_argument("asof")
    lookup.add_argument("question")
    lookup.add_argument(
        "--method",
        choices=["hybrid", "lexical", "dense", "reranked"],
        default="reranked",
    )
    delete.add_argument("version")
    args = p.parse_args()
    if args.action == "index":
        print("Chunks indexed", add(args.ticker, args.period, args.filed, args.path))
    elif args.action == "remove":
        if not re.fullmatch("[0-9a-f]{64}", args.version):
            p.error("Use the complete document SHA-256")
        with connect(DEFAULT) as c:
            print(
                "Removed chunks",
                c.execute(
                    "DELETE FROM chunks WHERE ticker=? AND version=?",
                    (args.ticker, args.version),
                ).rowcount,
            )
    else:
        from grounded import compose

        hits = find(args.ticker, args.asof, args.question, method=args.method)
        print(
            json.dumps(
                dict(
                    as_of=args.asof,
                    method=args.method,
                    evidence=hits,
                    answer=compose(args.question, hits),
                    status="review excerpts" if hits else "insufficient evidence",
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
