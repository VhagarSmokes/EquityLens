"""Local CPU embeddings and hybrid ranking. The small index fits in memory."""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parent
MODEL = "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1"
TOKENIZER = "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"
LIMIT = threading.BoundedSemaphore(2)


def file(name, expected):
    b = (ROOT / "encoder" / name).read_bytes()
    if hashlib.sha256(b).hexdigest() != expected:
        raise ValueError("Encoder checksum mismatch")
    return b


@lru_cache(maxsize=1)
def session():
    t = Tokenizer.from_str(file("tokenizer.json", TOKENIZER).decode())
    t.enable_padding()
    t.enable_truncation(max_length=256)
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    engine = ort.InferenceSession(
        file("model_quantized.onnx", MODEL),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )
    return t, engine


def embed(texts):
    result = []
    with LIMIT:
        token, model = session()
        for start in range(0, len(texts), 16):
            rows = token.encode_batch(texts[start : start + 16])
            inputs = {
                name: np.asarray([getattr(r, k) for r in rows], dtype=np.int64)
                for name, k in [
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                ]
            }
            x = model.run(["last_hidden_state"], inputs)[0]
            mask = inputs["attention_mask"][..., None].astype("float32")
            pooled = (x * mask).sum(axis=1) / mask.sum(axis=1)
            result.append(
                pooled
                / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1.0e-8)
            )
    return np.vstack(result)


STOP = set(
    "a an the for in at is was of what how does do did it are i by from tell about me to and with much were my on our".split()
)


def terms(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def bm25(query, docs):
    bins = [Counter(terms(t)) for t in docs]
    n = len(docs)
    avg = max(1, sum(sum(d.values()) for d in bins) / n)
    scores = np.zeros(n)
    for term in set(terms(query)):
        hits = sum(term in d for d in bins)
        weight = math.log(1 + (n - hits + 0.5) / (hits + 0.5))
        for i, d in enumerate(bins):
            scores[i] += (
                weight
                * d[term]
                * 2.2
                / (d[term] + 1.2 * (0.25 + 0.75 * sum(d.values()) / avg))
            )
    return scores


def rank(question, rows, method="hybrid", k=3):
    if not rows or not terms(question):
        return []
    original = terms(question)
    if method == "reranked":
        rewrite = {
            "outage": "stockout",
            "replenishment": "reorder",
            "unfulfilled": "shortage",
            "unmet": "shortage",
            "promotional": "promotion",
            "capex": "capital expenditure",
            "borrowings": "debt",
            "turnover": "revenue",
            "profitability": "margin",
        }
        question = (
            question + " " + " ".join(rewrite[w] for w in original if w in rewrite)
        )
    lex = bm25(question, [d["text"] for d in rows])
    sim = np.asarray([d["vector"] for d in rows]) @ embed([question])[0]

    def reciprocal(a, cutoff):
        rr = np.zeros(len(a))
        for rank, i in enumerate(np.argsort(-a, kind="stable"), 1):
            if a[i] > cutoff:
                rr[i] = 1 / (20 + rank)
        return rr

    score = {
        "lexical": lex,
        "dense": sim,
        "hybrid": reciprocal(lex, 0) + reciprocal(sim, 0),
    }["hybrid" if method == "reranked" else method]
    if method == "reranked":
        pool = np.argsort(-score, kind="stable")[: max(12, k)]
        reranked = np.full_like(score, -1.0)
        for i in pool:
            coverage = len(set(original) & set(terms(rows[i]["text"]))) / max(
                1, len(set(original))
            )
            reranked[i] = 0.48 * sim[i] + 0.32 * score[i] * 10.5 + 0.2 * coverage
        score = reranked
    answer = []
    for i in np.argsort(-score, kind="stable")[:k]:
        r = {key: value for key, value in rows[i].items() if key != "vector"}
        answer.append(
            dict(
                **r,
                cosine=round(float(sim[i]), 4),
                bm25=round(float(lex[i]), 4),
                score=round(float(score[i]), 6),
            )
        )
    return answer
