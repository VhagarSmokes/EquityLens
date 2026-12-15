from __future__ import annotations

import base64
import html
import importlib.util
import json
import math
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MACRO_SYMBOLS = {"^NSEI", "^NSEBANK", "^BSESN", "^INDIAVIX", "INR=X", "GC=F"}
FIELDS = {
    "income": {
        "rev": ["Total Revenue", "Operating Revenue"],
        "cost": ["Cost Of Revenue"],
        "gp": ["Gross Profit"],
        "ebit": ["EBIT", "Operating Income"],
        "interest": ["Interest Expense", "Interest Expense Non Operating"],
        "dep": ["Reconciled Depreciation", "Depreciation And Amortization"],
        "pre": ["Pretax Income"],
        "tax": ["Tax Provision"],
        "ni": ["Net Income", "Net Income Common Stockholders"],
        "eps": ["Diluted EPS", "Basic EPS"],
    },
    "balance": {
        "cash": ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"],
        "ca": ["Current Assets"],
        "ppe": ["Net PPE"],
        "assets": ["Total Assets"],
        "cl": ["Current Liabilities"],
        "lt": ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"],
        "debt": ["Total Debt"],
        "liab": ["Total Liabilities Net Minority Interest", "Total Liabilities"],
        "equity": ["Stockholders Equity", "Total Equity Gross Minority Interest"],
        "shares": ["Ordinary Shares Number", "Share Issued"],
    },
    "cashflow": {
        "ocf": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
        "icf": ["Investing Cash Flow", "Cash Flow From Continuing Investing Activities"],
        "fin": ["Financing Cash Flow", "Cash Flow From Continuing Financing Activities"],
        "capex": ["Capital Expenditure"],
        "fcf": ["Free Cash Flow"],
        "change": ["Changes In Cash"],
    },
}


def number(value, factor=1.0):
    try:
        result = float(value) * factor
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def merge_statement(book: dict, frame, schema: dict):
    """Align fiscal periods by date. Never combine fields just by column position."""
    if frame is None or frame.empty:
        return
    for when in frame.columns:
        row = {}
        for key, alternatives in schema.items():
            for tag in alternatives:
                if tag in frame.index:
                    val = number(frame.at[tag, when])
                    if val is not None:
                        row[key] = val
                        break
        if row:
            book.setdefault(str(when)[:10], {}).update(row)


def get_market(symbol: str, depth: str):
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    result = {"s": symbol, "bars": []}
    # Provider Close is kept separate from dividend-adjusted series.
    try:
        history = ticker.history(
            period="5y" if depth == "full" else "3mo", auto_adjust=False, interval="1d", timeout=10
        )
        for d, row in history.sort_index().iterrows():
            c = number(row.get("Close"))
            if c is None or c <= 0:
                continue
            result["bars"].append(
                {
                    "d": str(d)[:10],
                    "c": round(c, 4),
                    "o": number(row.get("Open")),
                    "h": number(row.get("High")),
                    "l": number(row.get("Low")),
                    "v": number(row.get("Volume")),
                }
            )
    except Exception:
        pass
    if depth == "quote" or symbol in MACRO_SYMBOLS or not result["bars"]:
        return result
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    result["name"] = str(info.get("longName") or info.get("shortName") or symbol)
    result["sector"] = str(info.get("sector") or "Sector unavailable")
    result["industry"] = str(info.get("industry") or "")
    result["info"] = {
        k: number(info.get(field), scale)
        for k, field, scale in [
            ("marketCap", "marketCap", 1),
            ("pe", "trailingPE", 1),
            ("pb", "priceToBook", 1),
            ("roe", "returnOnEquity", 100),
            ("margin", "operatingMargins", 100),
            ("de", "debtToEquity", 0.01),
            ("yield", "trailingAnnualDividendYield", 100),
            ("fcf", "freeCashflow", 1),
            ("cash", "totalCash", 1),
            ("debt", "totalDebt", 1),
            ("shares", "sharesOutstanding", 1),
        ]
    }
    if info.get("financialCurrency") not in (None, "INR"):
        for field in ("fcf", "cash", "debt"):
            result["info"][field] = None
        result["foreignStatements"] = True
        return result
    if depth == "full":
        result["book"], result["q"] = {}, {}
        for attr, spec, target in [
            ("financials", "income", "book"),
            ("quarterly_financials", "income", "q"),
            ("balance_sheet", "balance", "book"),
            ("cashflow", "cashflow", "book"),
        ]:
            try:
                merge_statement(result[target], getattr(ticker, attr), FIELDS[spec])
            except Exception:
                continue
    return result


BULL_WORDS = {
    "surge",
    "rally",
    "jump",
    "gain",
    "beat",
    "profit",
    "growth",
    "upgrade",
    "buy",
    "record",
    "strong",
    "dividend",
    "wins",
    "high",
}
BEAR_WORDS = {
    "fall",
    "drop",
    "slump",
    "loss",
    "miss",
    "downgrade",
    "sell",
    "weak",
    "decline",
    "probe",
    "penalty",
    "fine",
    "lawsuit",
    "cut",
    "risk",
}


def get_news(company: str) -> list[dict[str, str]]:
    articles: list[dict[str, str]] = []
    try:
        query = urllib.parse.quote(f'"{company}" stock NSE BSE')
        url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 EquityLens/2.0"})
        with urllib.request.urlopen(request, timeout=8) as response:
            root = ET.fromstring(response.read(1_000_000))
        for item in root.findall(".//item")[:12]:
            title = html.unescape((item.findtext("title") or "").strip())
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = (source_el.text or "News source") if source_el is not None else "News source"
            tokens = set(re.findall(r"[a-z]+", title.lower()))
            up, down = len(tokens & BULL_WORDS), len(tokens & BEAR_WORDS)
            tag = (
                "Positive keywords"
                if up > down
                else ("Negative keywords" if down > up else "Mixed / neutral")
            )
            try:
                parsed = (
                    parsedate_to_datetime(pub)
                    .astimezone(timezone.utc)
                    .strftime("%d %b %Y · %H:%M UTC")
                )
            except Exception:
                parsed = pub[:25]
            if title and link.startswith("https://"):
                articles.append(
                    {"title": title, "link": link, "source": source, "date": parsed, "tag": tag}
                )
    except Exception:
        return []
    return articles


class Feeds:
    """In-memory, bounded cache for public data. Private requests bypass it."""

    def __init__(self):
        self.cache = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=6)

    def one(self, s, depth, force):
        key = (s, depth)
        with self.lock:
            hit = self.cache.get(key)
            if not force and hit and hit[0] > time.monotonic():
                return hit[1]
        try:
            result = get_market(s, depth)
        except Exception:
            return {"s": s, "bars": []}
        if result["bars"]:
            with self.lock:
                if len(self.cache) >= 150:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = time.monotonic() + 300, result
        return result

    def query(self, payload):
        kind = payload.get("op")
        if kind == "news":
            return {"items": get_news(str(payload["name"])[:100])}
        if kind not in {"quote", "profile", "full"}:
            raise ValueError("Invalid request")
        symbols = list(dict.fromkeys(payload["symbols"]))
        if not 1 <= len(symbols) <= (8 if kind == "full" else 24):
            raise ValueError("Invalid batch")
        if any(
            s not in MACRO_SYMBOLS and not re.fullmatch(r"[A-Z0-9][A-Z0-9&_-]{0,24}\.(NS|BO)", s)
            for s in symbols
        ):
            raise ValueError("Invalid symbol")
        return {
            "items": list(
                self.pool.map(lambda s: self.one(s, kind, bool(payload.get("force"))), symbols)
            )
        }



import yfinance as yf
yf.set_tz_cache_location(tempfile.mkdtemp(prefix="equitylens-"))
feeds = Feeds()

class handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get("X-EquityLens") != "web" or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.reply(403, {"error":"Request refused"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                return self.reply(413, {"error":"Invalid request size"})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError
            data = feeds.query(payload)
        except (KeyError, ValueError, TypeError):
            return self.reply(400, {"error":"Invalid request"})
        except Exception:
            return self.reply(502, {"error":"Provider unavailable"})
        self.reply(200, data)
