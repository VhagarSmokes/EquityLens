"""Optional pgvector adapter for the same bounded document repository."""

import json, os
from contextlib import contextmanager
import numpy as np


def configured():
    return bool(os.environ.get("GENESIS_VECTOR_URL"))


@contextmanager
def connect(kind):
    import psycopg

    if kind not in ("retail", "filing"):
        raise ValueError("Unknown corpus")
    with psycopg.connect(os.environ["GENESIS_VECTOR_URL"], connect_timeout=5) as db:
        db.execute("SET LOCAL statement_timeout='15s'")
        yield Index(db, kind)


def migrate(kind):
    with connect(kind) as ix:
        db = ix.db
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        if kind == "retail":
            db.execute("""CREATE TABLE IF NOT EXISTS retail_chunks (
            name text NOT NULL, version text NOT NULL, encoder text NOT NULL, store int CHECK(store BETWEEN 1 AND 12),
            page integer NOT NULL,seq integer NOT NULL,excerpt text NOT NULL,vector vector(384) NOT NULL, PRIMARY KEY(name,seq))""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS retail_scope ON retail_chunks(store,encoder)"
            )
        else:
            db.execute("""CREATE TABLE IF NOT EXISTS filing_chunks(
            name text NOT NULL,version text NOT NULL,encoder text NOT NULL,ticker text NOT NULL,period date NOT NULL,
            filed date NOT NULL CHECK(filed>=period),page integer NOT NULL,seq integer NOT NULL,excerpt text NOT NULL,
            vector vector(384) NOT NULL, PRIMARY KEY(ticker,name,version,filed,seq))""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS filing_scope ON filing_chunks(ticker,filed,encoder)"
            )


class Index:
    def __init__(self, db, kind):
        self.db = db
        self.table = {"retail": "retail_chunks", "filing": "filing_chunks"}[kind]

    def query(self, s):
        return (
            s.replace("IS ?", "IS NOT DISTINCT FROM ?")
            .replace("chunks", self.table)
            .replace("?", "%s")
        )

    def execute(self, s, params=()):
        return self.db.execute(self.query(s), params)

    def executemany(self, s, records):
        text = self.query(s).rstrip()
        with self.db.cursor() as cur:
            cur.executemany(
                text[:-1] + "::vector)",
                [
                    (
                        *row[:-1],
                        json.dumps(
                            np.frombuffer(row[-1], dtype="<f4").tolist(),
                            allow_nan=False,
                        ),
                    )
                    for row in records
                ],
            )

    def candidates(self, sql, params, query):
        vector = json.dumps(query.tolist(), allow_nan=False)
        # Exact cosine KNN after issuer/store and date filters. Corpus cap bounds sort cost.
        return self.execute(
            sql + " ORDER BY vector <=> ?::vector, name, seq LIMIT 120",
            (*params, vector),
        )


def decode(value):
    return (
        np.array(json.loads(value), dtype=np.float32)
        if isinstance(value, str)
        else np.frombuffer(value, dtype="<f4")
    )


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser()
    args.add_argument("corpus", choices=["retail", "filing"])
    migrate(args.parse_args().corpus)
