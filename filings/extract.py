"""Offline, operator-reviewed extraction for scanned pages and ruled tables."""

import argparse
import hashlib
import io
import json
import subprocess
from pathlib import Path

import pdfplumber


def extract(source, output, ocr=False):
    if source.stat().st_size > 12000000 or source.suffix.lower() != ".pdf":
        raise ValueError("Select a trusted PDF of at most 12 MB")
    sidecar = output.with_suffix(".source.json")
    if output.suffix.lower() != ".txt" or output.exists() or sidecar.exists():
        raise ValueError("Choose a new .txt path and a free .source.json path")
    raw = source.read_bytes()
    audit = dict(original=source.name, sha256=hashlib.sha256(raw).hexdigest(), pages=[])
    pages = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if not 1 <= len(pdf.pages) <= 400:
            raise ValueError("Use 1–400 pages")
        for n, page in enumerate(pdf.pages, 1):
            body = (page.extract_text() or "").strip()
            mode = "native" if body else "empty"
            if ocr and len(body) < 20:
                if (
                    min(page.width, page.height) <= 0
                    or max(page.width, page.height) > 1500
                ):
                    raise ValueError(f"Page {n} has unsupported dimensions")
                stream = io.BytesIO()
                page.to_image(resolution=165).original.save(stream, format="PNG")
                result = subprocess.run(
                    ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6"],
                    input=stream.getvalue(),
                    capture_output=True,
                    timeout=30,
                    check=True,
                )
                scanned = result.stdout.decode("utf-8").strip()
                if scanned:
                    body = scanned
                    mode = "OCR"
            tables = page.extract_tables()
            rows = []
            for number, table in enumerate(tables, 1):
                for i, row in enumerate(table, 1):
                    cells = [
                        " ".join((cell or "").split()) or "[blank]" for cell in row
                    ]
                    rows.append(f"Table {number} row {i} | " + " | ".join(cells))
            content = "\n".join([body, *rows]).replace("\f", " ")
            pages.append(content)
            if sum(map(len, pages)) > 2000000:
                raise ValueError("Index limit exceeded")
            audit["pages"].append(
                dict(
                    page=n,
                    method=mode,
                    characters=len(content),
                    tables=len(tables),
                    rows=len(rows),
                )
            )
            page.close()
    if not any(s.strip() for s in pages):
        raise ValueError("No text. Try --ocr with Tesseract installed.")
    text = "\f".join(pages).encode()
    audit["index_sha256"] = hashlib.sha256(text).hexdigest()
    audit["review"] = (
        "Check digits, signs, units, columns and each original page. Extraction does not populate valuation inputs."
    )
    output.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with output.open("xb") as fh:
        fh.write(text)
    with sidecar.open("x", encoding="utf8") as fh:
        json.dump(audit, fh, indent=2)
    return audit


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("text", type=Path)
    p.add_argument("--ocr", action="store_true")
    args = p.parse_args()
    report = extract(args.pdf, args.text, args.ocr)
    print(len(report["pages"]), "pages.", report["review"])
