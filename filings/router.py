"""Optional CPU semantic routing. Only evidence-producing tasks can be selected."""

from functools import lru_cache
from .retrieval import embed
import time

TASKS = {
    "fundamentals": [
        "How profitable is the company? Review annual accounts, earnings and growth.",
        "Is leverage high? Look at debt, liquidity and interest cover.",
    ],
    "valuation": [
        "Estimate fair value per share under discounted free cash flow assumptions, WACC and terminal growth.",
        "Compare relative valuation with the price to earnings multiples of peers.",
    ],
    "risk": [
        "What is the largest fall from a peak? Assess drawdown, price risk or volatility.",
        "Portfolio concentration, allocation and sector exposure.",
    ],
    "filings": [
        "What do the annual report and filings disclose? Cite pages and sources.",
        "Find the passage in the attached document that discusses my question.",
    ],
}


@lru_cache(maxsize=1)
def examples():
    return embed([q for examples in TASKS.values() for q in examples])


def classify(question):
    start = time.perf_counter()
    v = examples() @ embed([question])[0]
    scores = {
        key: round(float(x), 4) for key, x in zip(TASKS, v.reshape(-1, 2).max(axis=1))
    }
    best = max(scores.values())
    return dict(
        tasks=[k for k, v in scores.items() if v >= max(0.32, best - 0.12)],
        scores=scores,
        elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
    )
