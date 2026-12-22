"""Self-hosted, operator-issued access for research archives. Never exposed by static builds."""

from contextlib import contextmanager, closing
from pathlib import Path
import os, sqlite3, hashlib, secrets, json, re, time, math
from datetime import date

DB = Path(
    os.environ.get(
        "EQUITYLENS_ARCHIVE", Path(__file__).parent / "private" / "research.sqlite3"
    )
)


@contextmanager
def connection(path=None):
    path = path or DB
    path.parent.mkdir(exist_ok=True, mode=0o700, parents=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, digest TEXT UNIQUE, plan TEXT CHECK(plan in ('reader','research')), active INTEGER);
        CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, owner TEXT REFERENCES accounts(id), ticker TEXT, mode TEXT, saved TEXT DEFAULT CURRENT_TIMESTAMP, report TEXT);
        CREATE INDEX IF NOT EXISTS by_owner ON snapshots(owner,ticker,mode,id);
        CREATE TABLE IF NOT EXISTS audit(account TEXT, at INTEGER, event TEXT);
        CREATE INDEX IF NOT EXISTS budget ON audit(account,at);""")
        yield db


def issue(name, plan, dbpath=None):
    if not re.fullmatch("[A-Za-z0-9_-]{2,40}", name):
        raise ValueError("Invalid account name")
    token = secrets.token_urlsafe(32)
    with connection(dbpath) as db:
        db.execute(
            "INSERT INTO accounts VALUES(?,?,?,1) ON CONFLICT(id) DO UPDATE SET digest=excluded.digest,plan=excluded.plan,active=1",
            (name, hashlib.sha256(token.encode()).hexdigest(), plan),
        )
        db.execute("INSERT INTO audit VALUES(?,?,?)", (name, int(time.time()), "issue"))
    return token


def revoke(name, dbpath=None):
    with connection(dbpath) as db:
        db.execute("UPDATE accounts SET active=0,digest=NULL WHERE id=?", (name,))
        db.execute(
            "INSERT INTO audit VALUES(?,?,?)", (name, int(time.time()), "revoke")
        )


def dispatch(token, payload, dbpath=None):
    if not isinstance(payload, dict):
        raise ValueError()
    action = payload.get("op")
    if action not in ("list", "read", "save", "delete", "search", "plan"):
        raise ValueError()
    ticker = payload.get("ticker", "")
    mode = payload.get("mode", "")
    if (
        not isinstance(ticker, str)
        or not re.fullmatch(r"[A-Z0-9&._-]{1,30}", ticker)
        or mode not in ("demo", "provider")
    ):
        raise ValueError()
    if not token or len(token) > 128:
        raise PermissionError()
    now = int(time.time())
    with connection(dbpath) as db:
        db.execute("BEGIN IMMEDIATE")
        owner = db.execute(
            "SELECT id,plan FROM accounts WHERE digest=? AND active=1",
            (hashlib.sha256(token.encode()).hexdigest(),),
        ).fetchone()
        if not owner:
            raise PermissionError()
        name, plan = owner
        if (
            db.execute(
                "SELECT count(*) FROM audit WHERE account=? AND at>?", (name, now - 60)
            ).fetchone()[0]
            >= 30
        ):
            raise TimeoutError()
        if plan != "research" and action in ("search", "plan"):
            raise PermissionError()
        db.execute("INSERT INTO audit VALUES(?,?,?)", (name, now, action))
        key = (name, ticker, mode)
        if action == "save":
            r = payload.get("report")
            if (
                not isinstance(r, dict)
                or r.get("symbol") != ticker
                or r.get("mode") != mode
                or not isinstance(r.get("trace"), list)
            ):
                raise ValueError()
            text = json.dumps(r, allow_nan=False)
            if len(text.encode()) > 125000:
                raise ValueError()
            if (
                db.execute(
                    "SELECT count(*) FROM snapshots WHERE owner=?", (name,)
                ).fetchone()[0]
                >= 200
            ):
                raise OverflowError()
            return {
                "saved": db.execute(
                    "INSERT INTO snapshots(owner,ticker,mode,report) VALUES(?,?,?,?)",
                    (*key, text),
                ).lastrowid
            }
        if action == "list":
            return {
                "account": name,
                "plan": plan,
                "rows": [
                    {"id": i, "saved": d}
                    for i, d in db.execute(
                        "SELECT id,saved FROM snapshots WHERE owner=? AND ticker=? AND mode=? ORDER BY id DESC LIMIT 200",
                        key,
                    )
                ],
            }
        if action in ("read", "delete"):
            i = payload.get("id")
            if type(i) != int or not 0 < i < 2**63:
                raise ValueError()
            row = db.execute(
                "SELECT report FROM snapshots WHERE owner=? AND ticker=? AND mode=? AND id=?",
                (*key, i),
            ).fetchone()
            if not row:
                raise LookupError()
            if action == "read":
                return {"report": json.loads(row[0])}
            db.execute("DELETE FROM snapshots WHERE owner=? AND id=?", (name, i))
            return {"removed": i}
    q = payload.get("question")
    if not isinstance(q, str) or not 2 <= len(q.strip()) <= 400:
        raise ValueError()
    if action == "plan":
        from filings.router import classify

        return classify(q)
    if mode != "provider":
        raise ValueError("Use provider mode for real filings")
    from filings.search import find
    from filings.grounded import compose

    hits = find(ticker, payload["asof"], q)
    return compose(q, hits)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(
        description="Create, rotate or disable a local research account"
    )
    p.add_argument("action", choices=["issue", "revoke"])
    p.add_argument("user")
    p.add_argument("--plan", choices=["reader", "research"], default="reader")
    args = p.parse_args()
    if args.action == "issue":
        print(issue(args.user, args.plan))
    else:
        revoke(args.user)
