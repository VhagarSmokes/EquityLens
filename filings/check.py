"""Run the real CPU encoder against small synthetic fixtures and test time isolation."""

from tempfile import TemporaryDirectory
from pathlib import Path
from search import add, find

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    db = root / "test.db"
    path = root / "annual.txt"
    path.write_text(
        "The company spent money building a new factory in Pune.\fInterest payments on outstanding debt declined this year.\fNew energy-efficient machines reduced electricity use."
    )
    assert add("LAB", "2024-03-31", "2024-05-05", path, db) == 3
    assert not add("LAB", "2024-03-31", "2024-05-05", path, db)
    assert not find("LAB", "2024-05-04", "factory", db)
    assert not find("OTHER", "2024-08-04", "factory", db)
    cases = [
        ("Where was the factory built?", 1),
        ("Did debt interest payments fall?", 2),
        ("Electricity consumption", 3),
    ]
    for method in ["lexical", "dense", "hybrid", "reranked"]:
        pages = []
        for q, expected in cases:
            hits = find("LAB", "2024-05-05", q, db, method)
            pages.append(hits[0]["page"] if hits else None)
        print(method, "top pages", pages)
        if method in ("hybrid", "reranked"):
            assert pages == [1, 2, 3]
    path.write_text("A satellite office opened in Delhi.")
    assert add("LAB", "2025-03-31", "2025-05-01", path, db) == 1
    assert all(
        r["filed"] == "2024-05-05" for r in find("LAB", "2025-04-01", "factory", db)
    )
    assert find("LAB", "2025-05-01", "satellite office", db)[0]["filed"] == "2025-05-01"
    print("PASS index deduplication, date cutoff, issuer isolation and filing versions")
