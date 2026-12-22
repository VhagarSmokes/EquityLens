"""A local trace and private archive integration test with one illustrative report."""

import sys, os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accounts
from filings import router, search
from filings.grounded import compose

if os.getenv("GENESIS_VECTOR_URL"):
    raise SystemExit("Unset GENESIS_VECTOR_URL for this test.")
queries = [
    ("How profitable is this company?", "fundamentals"),
    ("Estimate fair value using discounted free cash flows", "valuation"),
    ("What is the risk of a large drawdown?", "risk"),
    ("Find a citation in the annual report", "filings"),
]
with TemporaryDirectory() as t:
    root = Path(t)
    path = root / "archive.db"
    token = accounts.issue("local", "research", path)
    for question, task in queries:
        result = accounts.dispatch(
            token,
            dict(op="plan", ticker="TEST.NS", mode="provider", question=question),
            path,
        )
        assert task in result["tasks"]
        print(task, result)
    file = root / "example.txt"
    file.write_text(
        "The company operates two plants.\fCapital expenditure reached 560 million rupees for factory expansion."
    )
    db = root / "filings.db"
    search.add("TEST.NS", "2024-03-31", "2024-05-01", file, db)
    from functools import partial

    with (
        patch.object(search, "find", partial(search.find, db=db)),
        patch.dict(os.environ, GENESIS_OLLAMA_MODEL=""),
    ):
        query = dict(
            op="search",
            ticker="TEST.NS",
            mode="provider",
            question="Capital expenditure on factory expansion",
        )
        assert not accounts.dispatch(token, dict(**query, asof="2024-04-01"), path)[
            "citations"
        ]
        answer = accounts.dispatch(token, dict(**query, asof="2024-06-01"), path)
        assert answer["citations"][0]["page"] == 2 and "560" in answer["answer"]
        print(
            "PASS research access, semantic tool routing, evidence selection and dated page citation"
        )
