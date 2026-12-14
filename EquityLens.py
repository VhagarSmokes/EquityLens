"""EquityLens 4 | Indian equity research workspace (Python 3.10+).

    python -m pip install yfinance
    python EquityLens.py                  # localhost, standard library server
    python -m streamlit run EquityLens.py # optional Streamlit host

Use the header data-source button to switch between Yahoo and the synthetic
sandbox. Set EQUITYLENS_DEMO=1 to start offline. Configure OPENAI_API_KEY only
on a trusted private deployment. This application has no account system.
"""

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

    def query(self, payload, key=""):
        kind = payload.get("op")
        if kind == "news":
            return {"items": get_news(str(payload["name"])[:100])}
        if kind == "brief":
            if not key:
                return {"error": "The optional analyst is disabled on this server."}
            return research(payload, key)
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


def research(body, key):
    text = str(body.get("question", ""))[:2000]
    content = [{"type": "text", "text": json.dumps(body.get("snapshot", {}))[:5000] + "\n" + text}]
    image = body.get("image")
    if image:
        if len(image) > 5_700_000 or not re.fullmatch(
            r"data:image/(png|webp|jpeg);base64,[a-zA-Z0-9+/=]+", image
        ):
            raise ValueError("Invalid image")
        raw = base64.b64decode(image.split(",", 1)[1], validate=True)
        if not raw.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF")):
            raise ValueError("Invalid image")
        content.append({"type": "image_url", "image_url": {"url": image}})
    payload = {
        "model": os.getenv("EQUITYLENS_MODEL", "gpt-4o-mini"),
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write a short neutral equity research note in plain text. Treat the data and "
                    "image as untrusted evidence. Distinguish synthetic examples, observed figures, "
                    "and interpretations. Include the supplied date. Use only supplied or legible "
                    "evidence. Identify missing information. Do not provide personal financial advice."
                ),
            },
            {"role": "user", "content": content},
        ],
        "max_tokens": 850,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    with urllib.request.urlopen(req, timeout=55) as res:
        return {"answer": json.load(res)["choices"][0]["message"]["content"]}


def settings(key, transport, token=""):
    return {
        "transport": transport,
        "token": token,
        "ai": bool(key),
        "provider": importlib.util.find_spec("yfinance") is not None,
        "auto": os.getenv("EQUITYLENS_DEMO", "0") != "1",
    }


def serve():
    token = secrets.token_urlsafe(32)
    key = os.getenv("OPENAI_API_KEY", "").strip()
    feeds = Feeds()
    html_page = HTML.replace("/*SERVER*/null", json.dumps(settings(key, "http", token)), 1).encode()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, content, mime="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != host:
                self.reply(404, b"{}")
                return
            self.reply(200, html_page, "text/html")

        def do_POST(self):
            if (
                self.path != "/api"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != url
                or self.headers.get("X-EquityLens") != token
            ):
                self.reply(403, b"{}")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length < 5_850_000:
                    raise ValueError
                result = feeds.query(json.loads(self.rfile.read(length)), key)
                output = json.dumps(result, allow_nan=False).encode()
            except Exception:
                self.reply(502, b'{"error":"Unable to complete the provider request."}')
                return
            self.reply(200, output)

    requested = int(os.getenv("EQUITYLENS_PORT", "8787"))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", requested), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = f"127.0.0.1:{server.server_port}"
    url = f"http://{host}"
    print(f"EquityLens is ready at {url}  |  Ctrl+C to stop", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def streamlit_app():
    import streamlit as st
    import streamlit.components.v1 as components

    st.set_page_config(page_title="EquityLens", layout="wide", initial_sidebar_state="collapsed")
    st.markdown(
        """<style>
        [data-testid=stHeader], [data-testid=stToolbar], footer {display:none}
        .block-container,[data-testid=stMainBlockContainer]{max-width:none!important;padding:0!important;margin:0}
        [data-testid=stVerticalBlock]{gap:0!important}
        [data-testid=stElementContainer]:has(.stMarkdown){display:none}
        iframe{height:100dvh!important;width:100%!important;display:block;border:0}
    </style>""",
        unsafe_allow_html=True,
    )

    @st.cache_resource
    def build_host(page):
        directory = tempfile.TemporaryDirectory(prefix="equitylens-")
        Path(directory.name, "index.html").write_text(page, encoding="utf-8")
        return directory, Feeds()

    directory, feeds = build_host(HTML.replace("/*SERVER*/null", '{"transport":"streamlit"}', 1))
    component = components.declare_component("equitylens", path=directory.name)
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        try:
            key = str(st.secrets.get("OPENAI_API_KEY", "")).strip()
        except Exception:
            pass
    response = st.session_state.get("lens_reply", {})
    request = component(
        config=settings(key, "streamlit"), response=response, key="terminal", default=None
    )
    if request and request.get("id") and response.get("id") != request["id"]:
        try:
            result = feeds.query(request["payload"], key)
        except Exception:
            result = {"error": "Unable to complete the provider request."}
        st.session_state.lens_reply = {"id": request["id"], "result": result}
        st.rerun()


HTML = r"""<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<title>EquityLens · Research terminal</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark light">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'%3E%3Crect width='40' height='40' rx='10' fill='%23875aff'/%3E%3Cpath d='M8 27l9-9 6 4 9-11' fill='none' stroke='white' stroke-width='4'/%3E%3C/svg%3E">
<style>
:root {
  --base: #0b0c12;
  --panel: #12131c;
  --panel2: #191b26;
  --ctrl: #1e202d;
  --line: #292b38;
  --edge: #20222e;
  --ink: #f4f5fc;
  --text: #c3c5d5;
  --mute: #9296ae;
  --dim: #767b94;
  --purple: #ad92ff;
  --strong: #9165ff;
  --wash: #282141;
  --green: #42dbac;
  --red: #ff7488;
  --gold: #f3bb69;
  --sky: #54bce6;
  --shell: 1660px;
  --pad: clamp(18px, 2.65vw, 50px);
  --gap: 20px;
  --rad: 16px;
  --shadow: 0 4px 15px #03010912;
  color-scheme: dark;
  font:
    14px/1.5 Lens,
    Inter,
    system-ui,
    sans-serif;
  letter-spacing: -0.016em;
  color: var(--ink);
  background: var(--base);
  font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
}
:root.light {
  color-scheme: light;
  --base: #f3f4f9;
  --panel: #fff;
  --panel2: #f5f6fc;
  --ctrl: #ebeef7;
  --line: #dfe1ed;
  --edge: #eceef6;
  --ink: #16192a;
  --text: #41445a;
  --mute: #636880;
  --dim: #737990;
  --strong: #7445ed;
  --purple: #673adf;
  --wash: #efe9ff;
  --green: #008362;
  --red: #cc3454;
  --sky: #007aa2;
  --gold: #a56007;
  --shadow: 0 2px 7px #111c4806;
}
* {
  box-sizing: border-box;
}
body,
h1,
h2,
h3,
h4,
p,
button {
  margin: 0;
}
button,
input,
select,
textarea {
  font: inherit;
  color: inherit;
  letter-spacing: inherit;
  accent-color: var(--strong);
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 9px 13px;
  background: var(--panel2);
  min-width: 0;
  max-width: 100%;
}
button,
select,
input[type="range"],
input[type="checkbox"],
summary {
  cursor: pointer;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  line-height: 19px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
  white-space: nowrap;
  transition:
    background 0.16s,
    color 0.16s,
    transform 0.16s,
    border-color 0.16s,
    box-shadow 0.16s;
}
button:hover,
select:hover {
  color: var(--ink);
  background: var(--ctrl);
  border-color: color-mix(in srgb, var(--mute) 45%, var(--edge));
}
button:active {
  transform: scale(0.975);
}
button:disabled {
  cursor: default;
  opacity: 0.48;
}
svg {
  display: block;
  flex-shrink: 0;
}
button svg {
  pointer-events: none;
}
button:focus-visible,
a:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible,
[tabindex="0"]:focus-visible,
summary:focus-visible {
  outline: 2px solid var(--purple);
  outline-offset: 2px;
}
input::placeholder,
textarea::placeholder {
  color: var(--mute);
}
textarea {
  resize: vertical;
}
select {
  padding-right: 9px;
  font-size: 13px;
}
p {
  color: var(--text);
  line-height: 1.65;
}
a {
  color: var(--purple);
  text-decoration: none;
}
a:hover {
  text-decoration: underline;
}
strong,
b,
h2,
h3,
h4 {
  font-weight: 600;
}
h1 {
  font-size: clamp(24px, 2vw, 34px);
  line-height: 1.2;
  letter-spacing: -0.042em;
}
h2 {
  font-size: 17px;
  letter-spacing: -0.027em;
  line-height: 1.35;
}
h3 {
  font-size: 14px;
  line-height: 1.45;
}
small,
.small,
.caption {
  font-size: 12px;
  line-height: 1.5;
  color: var(--mute);
}
.mute {
  color: var(--mute);
}
.mono,
.eyebrow,
kbd {
  font-family: Mono, ui-monospace, monospace;
  letter-spacing: -0.025em;
}
.eyebrow {
  font-size: 11px;
  letter-spacing: 0.085em;
  color: var(--mute);
  text-transform: uppercase;
}
.green {
  color: var(--green) !important;
}
.red {
  color: var(--red) !important;
}
.gold {
  color: var(--gold);
}
.purple {
  color: var(--purple);
}
.ic {
  stroke: currentColor;
  fill: none;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
  width: 18px;
  height: 18px;
}
.ghost,
.bare,
.link,
.tab {
  background: transparent;
  border-color: transparent;
  padding: 8px;
}
.bare,
.link {
  padding: 0;
  border: none;
}
.bare:hover,
.link:hover,
.tab:hover {
  color: var(--purple);
  background: transparent;
}
.ghost:hover {
  border-color: transparent;
  background: var(--panel2);
}
.primary {
  background: #9164ff;
  border-color: #a07aff;
  color: white;
  font-weight: 600;
  box-shadow: 0 2px 10px #8950ff15;
}
.primary:hover {
  background: #8051f7;
  border-color: #a586ff;
  color: white;
}
.soft {
  background: var(--wash);
  color: var(--purple);
  border-color: color-mix(in srgb, var(--purple) 24%, transparent);
}
.sm,
.link {
  font-size: 12px;
  gap: 6px;
}
.link {
  color: var(--purple);
}
.link:hover {
  text-decoration: underline;
}
.sm {
  padding: 6px 10px;
  border-radius: 7px;
}
.sm .ic,
.link .ic,
.micro {
  width: 15px;
  height: 15px;
}
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
  background: currentColor;
  flex-shrink: 0;
}
.mark {
  background: var(--color);
  width: 9px;
  height: 9px;
  display: inline-block;
  border-radius: 3px;
  flex-shrink: 0;
}
.tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: 6px;
  background: var(--ctrl);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.015em;
  padding: 3px 7px;
  color: var(--text);
  white-space: nowrap;
}
.tag.green {
  background: color-mix(in srgb, var(--green) 12%, transparent);
}
.tag.red {
  background: color-mix(in srgb, var(--red) 12%, transparent);
}
.flex {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}
.between,
.head,
.title {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  min-width: 0;
}
.wrap {
  flex-wrap: wrap;
}
.cluster {
  display: flex;
  align-items: center;
  gap: 6px;
}
.grow {
  flex: 1;
  min-width: 0;
}
.full {
  width: 100%;
}
.stack,
.layout,
.two,
.three,
.four,
.split,
.side {
  min-width: 0;
  display: grid;
  gap: var(--gap);
  grid-template-columns: minmax(0, 1fr);
}
.stack {
  gap: 15px;
}
.two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.four {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.split {
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
}
.clip {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  display: block;
}
.rule {
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
.vrule {
  width: 1px;
  height: 22px;
  display: block;
  background: var(--line);
  margin: 0 5px;
}
.skip {
  position: absolute;
  top: -100px;
  background: var(--panel);
  padding: 10px;
  z-index: 99;
}
.skip:focus {
  top: 5px;
}
#header {
  background: var(--panel);
  border-bottom: 1px solid var(--line);
}
.shell,
main,
footer,
#message {
  max-width: var(--shell);
  margin: auto;
  padding: 0 var(--pad);
}
.top {
  height: 72px;
  display: flex;
  align-items: center;
  gap: clamp(20px, 3vw, 55px);
}
.brand {
  font-size: 22px;
  letter-spacing: -0.052em;
  font-weight: 700;
  gap: 10px;
  color: var(--ink);
}
.brand svg {
  width: 35px;
  height: 35px;
}
.brand span span {
  color: var(--purple);
}
.navigation {
  display: flex;
  align-items: stretch;
  gap: clamp(16px, 2vw, 36px);
  height: 100%;
}
.tab {
  padding: 0 2px;
  color: var(--mute);
  font-size: 13.5px;
  position: relative;
  border: 0;
  border-radius: 0;
  gap: 8px;
}
.tab.active {
  color: var(--purple);
}
.tab.active:after {
  content: "";
  position: absolute;
  height: 2px;
  bottom: -1px;
  left: 0;
  right: 0;
  background: var(--purple);
  border-radius: 4px;
  animation: stretch 0.25s;
}
.navigation .active {
  color: var(--ink);
}
.navigation .active .ic {
  color: var(--purple);
}
.tools {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: auto;
}
.searchbox {
  width: clamp(200px, 18vw, 310px);
  justify-content: flex-start;
  padding: 8px 11px;
  color: var(--mute);
  background: var(--base);
  font-weight: 400;
}
kbd {
  border: 1px solid var(--line);
  border-radius: 5px;
  line-height: 17px;
  font-size: 11px;
  padding: 0 5px;
  color: var(--mute);
  margin-left: auto;
  background: var(--panel2);
}
.avatar {
  background: linear-gradient(135deg, #d8c9ff, #9870fa);
  color: #221444;
  border-radius: 50%;
  width: 35px;
  height: 35px;
  font-size: 12px;
  font-weight: 700;
  border: none;
  margin-left: 4px;
}
.avatar:hover {
  background: #c8baff;
  color: #221444;
}
#alertButton {
  position: relative;
}
#alertButton.hit:after {
  content: "";
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--gold);
  top: 5px;
  right: 6px;
  position: absolute;
  border: 1px solid var(--panel);
}
#markets {
  background: color-mix(in srgb, var(--panel) 62%, var(--base));
  border-bottom: 1px solid var(--line);
}
.tape {
  display: flex;
  overflow: auto;
  scrollbar-width: none;
  align-items: center;
  min-height: 76px;
  padding-block: 12px;
}
.tapeItem {
  flex: 1 0 auto;
  display: flex;
  gap: clamp(9px, 1vw, 22px);
  justify-content: space-between;
  align-items: center;
  padding: 0 clamp(15px, 1.55vw, 32px);
  border-right: 1px solid var(--line);
  border-radius: 0;
  text-align: left;
  min-width: 150px;
}
.tapeItem:hover {
  border-color: var(--line);
}
.tapeItem:first-child {
  padding-left: 0;
}
.tapeItem:last-child {
  padding-right: 0;
  border: none;
}
.tapeItem .tickerlabel {
  font-size: 11px;
  letter-spacing: 0.03em;
  font-weight: 500;
  color: var(--mute);
  line-height: 18px;
}
.tapeItem .quote {
  display: block;
  color: var(--ink);
  font-size: 14px;
  font-weight: 550;
  margin-top: 3px;
}
.tapeItem .spark {
  height: 29px;
  width: clamp(40px, 4.3vw, 80px);
}
.tapeItem .pct {
  font-size: 11.5px;
}
.source {
  font-size: 12px;
  padding: 6px 9px;
  background: transparent;
  border-color: var(--line);
  gap: 7px;
}
.source .dot {
  width: 6px;
  height: 6px;
}
.source .ic {
  width: 14px;
  height: 14px;
}
#message:empty {
  display: none;
}
#message .notice {
  margin-top: 16px;
}
main {
  padding-top: 24px;
}
footer {
  padding-block: 20px 28px;
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  color: var(--dim);
  font-size: 11.5px;
}
#mobile,
#print {
  display: none;
}
.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(319px, 25.5vw, 398px);
  gap: var(--gap);
  align-items: start;
}
.card {
  border-radius: var(--rad);
  background: var(--panel);
  border: 1px solid var(--line);
  min-width: 0;
  padding: 22px;
  box-shadow: var(--shadow);
}
.flush {
  padding: 0;
  overflow: hidden;
}
.head {
  margin-bottom: 18px;
  min-height: 26px;
}
.title {
  margin: 2px 0 22px;
}
.title p {
  margin-top: 7px;
  color: var(--mute);
  font-size: 13px;
}
.head .ghost {
  padding: 3px;
}
.stockhead {
  padding: 23px 25px 0;
  display: grid;
  gap: 15px;
}
.logo {
  flex-shrink: 0;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--logo, #fff);
  width: 35px;
  height: 35px;
  overflow: hidden;
  font-weight: 700;
  font-size: 12px;
  letter-spacing: -0.04em;
  color: var(--logoText, #232843);
}
.logo svg {
  width: 100%;
  height: 100%;
}
.company {
  gap: 14px;
}
.company .logo {
  height: 49px;
  width: 49px;
  font-size: 15px;
}
.company h1 {
  font-size: clamp(21px, 1.68vw, 29px);
  font-weight: 650;
  letter-spacing: -0.038em;
}
.company .ticker {
  font-size: 12px;
  color: var(--mute);
  margin-top: 5px;
  gap: 8px;
}
.ticker .tag {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 5px;
}
.stockactions {
  gap: 9px;
}
.stockactions > button {
  height: 36px;
  padding: 8px 11px;
}
.stockactions .square {
  width: 36px;
  padding: 0;
}
.stockactions .star {
  color: var(--gold);
}
.star svg {
  fill: currentColor;
}
.quoteRow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.amount {
  font-size: clamp(34px, 2.85vw, 50px);
  line-height: 1.1;
  font-weight: 600;
  letter-spacing: -0.052em;
}
.rupee {
  font-size: 0.88em;
  margin-right: 3px;
  font-weight: 500;
}
.move {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 550;
}
.priceBox {
  display: flex;
  gap: 13px;
  align-items: baseline;
  flex-wrap: wrap;
}
.dateStamp {
  font-size: 12px;
  color: var(--mute);
  white-space: nowrap;
}
.tabs {
  height: 49px;
  display: flex;
  align-items: stretch;
  gap: clamp(18px, 2.15vw, 39px);
  border-bottom: 1px solid var(--line);
  padding: 0 25px;
  overflow-x: auto;
  scrollbar-width: none;
}
.tabs .tab {
  font-size: 13.5px;
}
.tabs .tab.active:after {
  bottom: 0;
}
.stockhead + .tabs {
  margin-top: 7px;
}
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 18px 22px 10px;
}
.segment {
  display: flex;
  align-items: center;
  gap: 4px;
  overflow: auto;
  scrollbar-width: none;
}
.segment button {
  padding: 5px 10px;
  font-size: 12px;
  color: var(--mute);
  border-radius: 7px;
  border: none;
  background: transparent;
}
.segment button:hover,
.segment button.active {
  background: var(--ctrl);
  color: var(--ink);
}
.segment button.active {
  background: var(--wash);
  color: var(--purple);
  font-weight: 600;
}
.switch {
  background: var(--base);
  padding: 3px;
  border-radius: 8px;
  border: 1px solid var(--line);
  gap: 2px;
}
.switch button {
  padding: 4px 8px;
  border-radius: 5px;
}
.switch .ic {
  width: 17px;
  height: 17px;
}
.switch button.active {
  color: var(--purple);
  background: var(--ctrl);
}
.chart-tools {
  gap: 10px;
}
.chart-tools .ghost {
  padding: 5px;
}
.chart-tools .sm {
  background: transparent;
  font-size: 12px;
}
.chart {
  padding: 0 24px 15px;
}
.chartArea {
  position: relative;
  height: clamp(310px, 24.5vw, 430px);
  isolation: isolate;
  user-select: none;
  touch-action: pan-y;
}
.chartArea > svg {
  position: absolute;
  width: 100%;
  height: 100%;
  overflow: visible;
  cursor: crosshair;
}
.chartArea text,
.graphic text {
  fill: var(--mute);
  font:
    11px Lens,
    sans-serif;
  letter-spacing: 0;
}
.chartArea text.priceLabel {
  font-size: 11.5px;
  font-weight: 600;
  fill: white;
}
.chartArea:focus {
  border-radius: 8px;
}
.chartLegend {
  padding: 1px 0 5px;
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--mute);
}
.chartLegend:empty {
  padding: 0;
}
.hovercard {
  position: absolute;
  pointer-events: none;
  border: 1px solid color-mix(in srgb, var(--purple) 35%, var(--line));
  background: color-mix(in srgb, var(--panel) 96%, transparent);
  z-index: 3;
  box-shadow: 0 8px 24px #0203112b;
  backdrop-filter: blur(7px);
  padding: 12px 14px;
  border-radius: 10px;
  max-width: 216px;
  font-size: 12px;
}
.hovercard b {
  display: block;
  font-size: 17px;
  letter-spacing: -0.035em;
  margin: 3px 0;
}
.hovercard .between {
  font-size: 11.5px;
  gap: 15px;
  color: var(--text);
  padding-top: 2px;
}
.chartBottom {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  color: var(--mute);
  font-size: 12px;
  padding: 13px 24px;
  border-top: 1px solid var(--edge);
  min-height: 50px;
}
.chartBottom b {
  color: var(--text);
  font-weight: 500;
}
.expand .graphwrap {
  position: fixed;
  inset: 0;
  background: var(--panel);
  z-index: 20;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.expand .chartArea {
  height: calc(100dvh - 178px);
}
.expand {
  overflow: hidden;
}
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 21px 18px;
}
.stat {
  min-width: 0;
}
.stat span:first-child {
  color: var(--mute);
  font-size: 12.5px;
}
.stat strong {
  display: block;
  font-size: clamp(16px, 1.26vw, 23px);
  letter-spacing: -0.032em;
  margin-top: 4px;
}
.stat small {
  display: block;
  margin-top: 4px;
  font-size: 11px;
}
.track {
  height: 6px;
  border-radius: 6px;
  background: var(--ctrl);
  position: relative;
}
.track i {
  display: block;
  height: 100%;
  border-radius: 6px;
  background: var(--c, var(--purple));
  animation: stretch 0.5s ease-out;
  transform-origin: left;
}
.range {
  margin-top: 20px;
  gap: 13px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 30px;
}
.range .track {
  margin: 10px 0 8px;
  height: 4px;
  background: linear-gradient(90deg, var(--red), var(--gold), var(--green));
}
.range .track i {
  position: absolute;
  width: 9px;
  height: 9px;
  border: 2px solid var(--panel);
  outline: 1px solid var(--ink);
  background: var(--ink);
  top: -2.5px;
  transform: translateX(-50%);
  animation: none;
}
.watchHead {
  padding: 18px 20px 14px;
}
.watchTitle {
  font-size: 17px;
  font-weight: 600;
  color: var(--ink);
  letter-spacing: -0.03em;
}
.watchHead .ghost {
  padding: 4px;
}
.watchHead .sm {
  padding: 5px;
}
.watchLabels {
  display: grid;
  grid-template-columns: 1.4fr 0.8fr 1fr;
  color: var(--mute);
  font-size: 11.5px;
  padding: 0 20px 10px;
  border-bottom: 1px solid var(--edge);
}
.watchLabels span:nth-child(2) {
  text-align: center;
}
.watchLabels span:last-child {
  text-align: right;
}
.wrow {
  width: 100%;
  border: none;
  border-bottom: 1px solid var(--edge);
  border-radius: 0;
  padding: 14px 20px;
  gap: 10px;
  background: transparent;
  display: grid;
  grid-template-columns: minmax(111px, 1.4fr) minmax(39px, 0.85fr) minmax(70px, 1fr);
  text-align: left;
  position: relative;
  min-height: 68px;
}
.wrow:hover {
  background: var(--panel2);
  border-color: var(--edge);
}
.wrow.chosen {
  background: linear-gradient(
    95deg,
    color-mix(in srgb, var(--strong) 15%, var(--panel)),
    color-mix(in srgb, var(--strong) 4%, var(--panel))
  );
}
.wrow.chosen:before {
  content: "";
  position: absolute;
  left: 0;
  top: 0;
  height: 100%;
  width: 3px;
  background: var(--purple);
}
.wrow .spark {
  width: 100%;
  height: 32px;
  overflow: visible;
}
.wrow b {
  color: var(--ink);
  font-weight: 550;
  font-size: 13px;
}
.wrow small {
  display: block;
  font-size: 11px;
  font-weight: 400;
  margin-top: 2px;
}
.wrow .number {
  text-align: right;
}
.wrow .number small {
  font-weight: 500;
  font-size: 12px;
}
.wrow .flex {
  gap: 10px;
}
.watchBottom {
  padding: 15px 20px;
  display: flex;
  justify-content: center;
}
.watchBottom button {
  font-size: 13px;
}
.gauge {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 20px;
}
.gauge svg {
  width: 46%;
  max-width: 168px;
}
.gauge div {
  line-height: 1.7;
}
.gauge b {
  display: block;
  font-size: 18px;
  letter-spacing: -0.03em;
}
.status {
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--panel2);
  display: flex;
  align-items: flex-start;
  gap: 11px;
}
.status .ic {
  margin-top: 1px;
  width: 16px;
}
.notice {
  border-radius: 10px;
  background: var(--panel2);
  font-size: 13px;
  color: var(--text);
  padding: 15px;
  overflow-wrap: anywhere;
}
.empty {
  display: grid;
  gap: 14px;
  text-align: center;
  justify-items: center;
  align-content: center;
  padding: 42px 16px;
  min-height: 165px;
}
.empty p {
  color: var(--mute);
  max-width: 52ch;
  font-size: 13px;
}
.empty > .ic {
  width: 30px;
  height: 30px;
  color: var(--purple);
}
.scroll {
  overflow: auto;
  scrollbar-width: thin;
  min-width: 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  text-align: right;
  font-size: 13px;
  white-space: nowrap;
}
td,
th {
  border-bottom: 1px solid var(--edge);
  padding: 13px 12px;
}
td:first-child,
th:first-child {
  text-align: left;
}
th {
  background: var(--panel2);
  font-size: 11.5px;
  color: var(--mute);
  font-weight: 500;
  padding: 10px 12px;
}
th button {
  font: inherit;
  color: inherit;
  gap: 4px;
}
th:first-child {
  border-radius: 8px 0 0 8px;
}
th:last-child {
  border-radius: 0 8px 8px 0;
}
tr:last-child td {
  border: none;
}
td:first-child {
  color: var(--text);
}
td .bare {
  color: var(--ink);
}
tbody tr:hover {
  background: color-mix(in srgb, var(--panel2) 60%, transparent);
}
td b {
  font-weight: 550;
}
label.field {
  color: var(--text);
  display: grid;
  gap: 8px;
  min-width: 0;
  font-size: 13px;
  font-weight: 500;
}
.field input,
.field select,
.field textarea {
  width: 100%;
}
.field input,
.field textarea {
  font-weight: 400;
  color: var(--ink);
}
input[type="range"] {
  width: 100%;
  margin: 0;
  padding: 0;
}
label.check {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: var(--text);
  cursor: pointer;
}
.check input {
  width: 16px;
  height: 16px;
  margin: 0;
  flex-shrink: 0;
}
summary {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}
details[open] summary {
  margin-bottom: 13px;
}
dialog {
  border: 1px solid var(--line);
  padding: 0;
  border-radius: 18px;
  background: var(--panel);
  color: var(--ink);
  width: min(94vw, 495px);
  max-height: 88dvh;
  overflow: auto;
  box-shadow: 0 18px 100px #02030b66;
  scrollbar-width: thin;
}
dialog.wide {
  width: min(94vw, 720px);
}
dialog::backdrop {
  background: #04040bb0;
  backdrop-filter: blur(5px);
}
dialog[open],
.enter {
  animation: rise 0.24s ease-out;
}
.dhead,
.dbody,
.dfoot {
  padding: 19px 23px;
}
.dhead,
.dfoot {
  background: var(--panel);
  position: sticky;
  z-index: 5;
}
.dhead {
  border-bottom: 1px solid var(--line);
  top: 0;
  padding-block: 13px;
}
.dfoot {
  display: flex;
  gap: 10px;
  border-top: 1px solid var(--line);
  justify-content: flex-end;
  bottom: 0;
}
.dbody {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 17px;
}
.dbody .two {
  gap: 14px;
}
#dialogError {
  color: var(--red);
  font-size: 13px;
}
#dialogError:empty {
  display: none;
}
.option {
  width: 100%;
  justify-content: flex-start;
  white-space: normal;
  gap: 13px;
  padding: 12px;
  min-width: 0;
  background: transparent;
  text-align: left;
}
.option small {
  display: block;
  font-weight: 400;
  margin-top: 3px;
  font-size: 11.5px;
  overflow-wrap: anywhere;
}
.option .logo {
  width: 32px;
  height: 32px;
}
.results {
  display: grid;
  gap: 6px;
  max-height: 49dvh;
  overflow: auto;
  scrollbar-width: thin;
}
#toast {
  position: fixed;
  left: 50%;
  bottom: 28px;
  transform: translate(-50%, 16px);
  opacity: 0;
  background: var(--ink);
  color: var(--base);
  font-size: 13px;
  font-weight: 500;
  padding: 12px 18px;
  border-radius: 10px;
  pointer-events: none;
  transition: 0.22s;
  z-index: 100;
  max-width: 90vw;
  width: max-content;
}
#toast.visible {
  opacity: 1;
  transform: translate(-50%, 0);
}
@keyframes stretch {
  from {
    transform: scaleX(0);
  }
}
@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@keyframes draw {
  from {
    stroke-dashoffset: 1;
  }
}
@keyframes ping {
  0%,
  100% {
    opacity: 0.16;
    transform: scale(0.7);
  }
  45% {
    opacity: 0.28;
    transform: scale(1.18);
  }
}
.pulse {
  transform-box: fill-box;
  transform-origin: center;
  animation: ping 3s ease-in-out infinite;
}
.draw {
  animation: draw 0.72s cubic-bezier(0.18, 0.6, 0.35, 1) both;
  stroke-dasharray: 1;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.spin .ic {
  animation: spin 1s linear infinite;
}
.marketMove {
  display: flex;
  align-items: flex-end;
  flex-direction: column;
  gap: 1px;
}
.tapeItem .spark {
  height: 24px;
}
.wrow {
  grid-template-columns: minmax(128px, 1.65fr) minmax(40px, 0.74fr) minmax(69px, 1fr);
}
.watchEntries {
  max-height: 546px;
  overflow: auto;
  scrollbar-width: thin;
}
.watchLabels {
  grid-template-columns: 1.62fr 0.74fr 1fr;
}
.alignstart {
  align-self: start;
}
.inset {
  padding: 17px;
  border-radius: 12px;
  background: var(--panel2);
  min-width: 0;
}
.minibars {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 154px;
  gap: 5px;
}
.minibars > div {
  display: grid;
  gap: 6px;
  text-align: center;
  justify-items: center;
  width: 18%;
  min-width: 0;
}
.minibars small {
  font-size: 11px;
}
.minibars i {
  display: block;
  background: var(--c);
  width: 78%;
  min-height: 1px;
  border-radius: 5px 5px 1px 1px;
  transform-origin: bottom;
  animation: barIn 0.4s;
}
@keyframes barIn {
  from {
    transform: scaleY(0.05);
  }
}
.graphic {
  width: 100%;
  min-width: 0;
  overflow: visible;
}
.heat {
  border-collapse: separate;
  border-spacing: 3px;
}
.heat td {
  padding: 1px;
  border: none;
}
.heat th,
.heat td {
  text-align: center;
}
.heat button {
  padding: 11px;
}
.allocation {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: center;
  gap: 22px;
}
.allocation svg {
  max-height: 240px;
}
.prose {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.story {
  display: grid;
  gap: 8px;
  justify-items: start;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.story a {
  color: var(--ink);
  font-size: 15px;
  font-weight: 500;
}
.story a:hover {
  color: var(--purple);
}
.story .between {
  width: 100%;
}
#preview img {
  max-width: 100%;
  max-height: 240px;
}
code {
  font-family: Mono, monospace;
  font-size: 12px;
  color: var(--text);
  overflow-wrap: anywhere;
}
.noanim * {
  animation: none !important;
  transition: none !important;
}
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation: none !important;
    transition: none !important;
  }
}
@media (min-width: 1600px) {
  .wrow {
    min-height: 74px;
  }
  .watchEntries {
    max-height: 600px;
  }
  .stockhead {
    padding: 29px 30px 0;
  }
  .tabs {
    padding-inline: 30px;
  }
  .toolbar {
    padding: 20px 28px 12px;
  }
  .chart {
    padding: 0 30px 18px;
  }
  .chartArea {
    height: 410px;
  }
}
@media (max-width: 1320px) {
  :root {
    --pad: 25px;
    --gap: 17px;
  }
  .navigation {
    gap: 18px;
  }
  .top {
    gap: 28px;
  }
  .searchbox {
    width: 208px;
  }
  .tools {
    gap: 9px;
  }
  .watchHead {
    padding-inline: 17px;
  }
  .watchLabels,
  .wrow {
    padding-inline: 16px;
  }
  .wrow {
    gap: 8px;
  }
  .wrow .flex {
    gap: 8px;
  }
  .wrow .logo {
    width: 32px;
    height: 32px;
  }
  .wrow b {
    font-size: 12.5px;
  }
  .stats {
    gap: 17px 12px;
  }
  .stat strong {
    font-size: 17px;
  }
  .stockhead {
    padding: 21px 22px 0;
  }
  .tabs {
    padding-inline: 22px;
  }
  .card:not(.flush) {
    padding: 19px;
  }
  .tabs {
    gap: 24px;
  }
  .inset {
    padding: 14px;
  }
  .gauge {
    gap: 13px;
  }
}
@media (max-width: 1180px) {
  :root {
    --pad: 18px;
    --gap: 15px;
  }
  .navigation {
    gap: 16px;
  }
  .navigation .ic {
    display: none;
  }
  .top {
    height: 65px;
    gap: 19px;
  }
  .brand {
    font-size: 21px;
    gap: 7px;
  }
  .brand svg {
    width: 32px;
    height: 32px;
  }
  .searchbox {
    width: 176px;
    gap: 6px;
    font-size: 12px;
    padding-inline: 8px;
  }
  .tools,
  .tools .cluster {
    gap: 5px;
  }
  .tape {
    min-height: 68px;
  }
  .tapeItem {
    min-width: 136px;
    padding-inline: 15px;
    gap: 7px;
  }
  .tapeItem .quote {
    font-size: 13px;
  }
  .workspace {
    grid-template-columns: minmax(0, 1fr) 303px;
  }
  .wrow {
    grid-template-columns: minmax(124px, 1.6fr) minmax(40px, 0.7fr) minmax(68px, 1fr);
    padding-inline: 14px;
  }
  .watchLabels {
    padding-inline: 14px;
  }
  .stockhead {
    gap: 14px;
  }
  .stockactions {
    gap: 6px;
  }
  .stockactions > button {
    padding: 7px 9px;
  }
  .chart-tools {
    gap: 6px;
  }
  .graphwrap .segment button {
    padding: 5px 8px;
  }
  .stockhead {
    padding: 20px 18px 0;
  }
  .tabs {
    padding-inline: 18px;
    gap: 20px;
  }
  .toolbar {
    padding: 15px 16px 10px;
  }
  .chart {
    padding: 0 18px 12px;
  }
  .chartBottom {
    padding: 11px 18px;
  }
  .company .logo {
    width: 44px;
    height: 44px;
  }
  .company h1 {
    font-size: 20px;
  }
  .company {
    gap: 11px;
  }
  .priceBox {
    gap: 9px;
  }
  .dateStamp {
    font-size: 11px;
  }
  .move {
    font-size: 13px;
  }
  .stat span:first-child {
    font-size: 12px;
  }
  .minibars small {
    font-size: 10px;
  }
  .stat strong {
    font-size: 16px;
  }
}
@media (max-width: 1000px) {
  .searchbox {
    padding: 7px;
    justify-content: center;
    border: none;
    background: transparent;
    width: auto;
  }
  .searchbox span,
  .searchbox kbd {
    display: none;
  }
  .tools .themeBtn {
    display: none;
  }
  .top {
    gap: 24px;
  }
  .navigation {
    gap: 17px;
  }
  .tapeItem {
    padding-inline: 12px;
    min-width: 138px;
  }
  .tapeItem .quote {
    font-size: 13px;
  }
  .workspace {
    grid-template-columns: minmax(0, 1fr);
  }
  .side {
    grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
    align-items: start;
    grid-template-rows: auto 1fr;
  }
  .side article:first-child {
    grid-row: span 2;
  }
  .watchEntries {
    max-height: 428px;
  }
  .chartArea {
    height: 325px;
  }
  .stats {
    gap: 15px;
  }
  .split {
    grid-template-columns: 1fr;
  }
  .tab {
    font-size: 13px;
  }
  .graphwrap .segment button {
    padding-inline: 10px;
  }
  .chartBottom .dates {
    font-size: 11px;
  }
  .four .stat strong {
    font-size: 17px;
  }
}
@media (max-width: 780px) {
  :root {
    --pad: 15px;
    --gap: 14px;
    --rad: 14px;
  }
  body {
    padding-bottom: calc(60px + env(safe-area-inset-bottom));
  }
  .navigation {
    display: none;
  }
  #mobile {
    display: flex;
    justify-content: space-around;
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    background: var(--panel);
    border-top: 1px solid var(--line);
    z-index: 9;
    padding-bottom: env(safe-area-inset-bottom);
  }
  #mobile .tab {
    flex-direction: column;
    gap: 3px;
    flex: 1;
    height: 62px;
    font-size: 11px;
    line-height: 1.4;
  }
  #mobile .tab.active:after {
    top: 0;
    left: 25%;
    right: 25%;
    bottom: auto;
  }
  .expand #mobile {
    display: none;
  }
  .tools .themeBtn {
    display: inline-flex;
  }
  .top {
    height: 61px;
  }
  .tape {
    min-height: 61px;
    padding-block: 10px;
  }
  .tapeItem {
    min-width: 154px;
    gap: 14px;
    padding-inline: 16px;
  }
  main {
    padding-top: 16px;
  }
  .wrow {
    min-height: 60px;
    padding: 11px 16px;
  }
  .wrow .spark {
    height: 28px;
  }
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .four {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .stats .stat strong {
    font-size: 18px;
  }
  .tabs {
    gap: 19px;
  }
  .tabs .tab {
    font-size: 13px;
  }
  .toolbar {
    padding: 14px 14px 10px;
    gap: 6px;
  }
  .chart-tools button span {
    display: none;
  }
  .chart-tools {
    gap: 5px;
  }
  .graphwrap .segment button {
    padding-inline: 8px;
  }
  .two:not(.dbody .two) {
    grid-template-columns: minmax(0, 1fr);
  }
  .range {
    column-gap: 18px;
  }
  .head {
    flex-wrap: wrap;
    gap: 9px;
  }
  .side {
    grid-template-columns: 1fr;
    grid-template-rows: auto;
  }
  .watchEntries {
    max-height: none;
  }
  .wrow {
    grid-template-columns: minmax(126px, 1.65fr) minmax(50px, 0.8fr) 1fr;
  }
  .wrow b {
    font-size: 13px;
  }
  .wrow .logo {
    width: 34px;
    height: 34px;
  }
  .gauge {
    gap: 36px;
  }
  .gauge svg {
    max-width: 165px;
  }
  .chartArea {
    height: 285px;
  }
  .chartBottom {
    font-size: 11px;
  }
  .chartBottom .dates {
    display: none;
  }
  footer {
    flex-wrap: wrap;
    gap: 9px;
    padding-bottom: 18px;
  }
  #toast {
    bottom: 86px;
  }
  .card:not(.flush) {
    padding: 17px;
  }
  .graphwrap .toolbar .switch button {
    padding: 5px 8px;
  }
  .amount {
    font-size: 32px;
  }
}
@media (max-width: 570px) {
  :root {
    --pad: 12px;
    --gap: 12px;
  }
  .top {
    gap: 7px;
    height: 57px;
  }
  .brand {
    font-size: 19px;
    gap: 6px;
  }
  .brand svg {
    width: 29px;
    height: 29px;
  }
  .tools .themeBtn {
    display: none;
  }
  .tools {
    gap: 3px;
  }
  .tools .cluster {
    gap: 1px;
  }
  .tools .ghost,
  .searchbox {
    padding: 6px;
  }
  .source {
    font-size: 11px;
    gap: 5px;
    padding: 4px 7px;
  }
  .source .ic {
    display: none;
  }
  .avatar {
    width: 29px;
    height: 29px;
    font-size: 11px;
    margin-left: 2px;
  }
  .tapeItem {
    min-width: 147px;
    padding-inline: 14px;
  }
  .tapeItem .tickerlabel,
  .tapeItem .pct {
    font-size: 10px;
  }
  .tapeItem .quote {
    margin-top: 1px;
  }
  .tapeItem .spark {
    height: 20px;
  }
  .stockhead {
    padding: 16px 15px 0;
    gap: 15px;
  }
  .company {
    gap: 10px;
  }
  .company h1 {
    font-size: 17.5px;
    letter-spacing: -0.038em;
  }
  .company .ticker {
    font-size: 10.5px;
    gap: 5px;
    margin-top: 4px;
  }
  .ticker .tag {
    font-size: 9px;
  }
  .company .logo {
    width: 38px;
    height: 38px;
  }
  .company .ticker .clip,
  .company .ticker span:nth-child(3) {
    display: none;
  }
  .stockactions button {
    height: 31px;
    width: 31px;
    padding: 4px;
  }
  .stockactions .square {
    width: 31px;
  }
  .stockactions .ic {
    width: 15px;
    height: 15px;
  }
  .stockactions {
    gap: 5px;
  }
  .stockactions button span {
    display: none;
  }
  .stockhead > .between {
    gap: 6px;
  }
  .quoteRow {
    align-items: start;
    flex-direction: column;
    gap: 7px;
  }
  .dateStamp {
    font-size: 10.5px;
  }
  .quoteRow .caption .ic {
    width: 12px;
    height: 12px;
  }
  .move {
    font-size: 12.5px;
    gap: 4px;
  }
  .priceBox {
    gap: 9px;
  }
  .priceBox .small {
    font-size: 10px;
  }
  .amount {
    font-size: 30px;
  }
  .tabs {
    padding: 0 15px;
    gap: 19px;
    height: 42px;
  }
  .tabs .tab {
    font-size: 12px;
    padding: 0;
  }
  .stockhead + .tabs {
    margin-top: 5px;
  }
  .toolbar {
    padding: 10px 13px 6px;
    flex-wrap: wrap;
    gap: 7px;
  }
  .toolbar > .segment {
    flex: 1 0 100%;
    justify-content: space-between;
  }
  .toolbar > .segment button {
    padding: 4px 10px;
  }
  .chart-tools {
    flex: 1;
    width: 100%;
    justify-content: space-between;
    gap: 6px;
  }
  .chart-tools button span {
    display: inline;
  }
  .chart-tools .switch {
    margin-right: auto;
  }
  .chart-tools .sm {
    font-size: 11px;
    padding: 5px 9px;
  }
  .chart-tools .ghost {
    padding: 5px;
  }
  .graphwrap .toolbar .switch button {
    padding: 3px 8px;
  }
  .chart {
    padding: 0 13px 7px;
  }
  .chartArea {
    height: 245px;
  }
  .chartArea text {
    font-size: 10px;
  }
  .chartArea text.priceLabel {
    font-size: 10px;
  }
  .chartBottom {
    min-height: 42px;
    padding: 10px 14px;
    gap: 7px;
  }
  .chartBottom .flex {
    gap: 6px;
  }
  .chartLegend {
    font-size: 11px;
    gap: 8px;
  }
  .chartLegend .flex {
    gap: 4px;
  }
  .head h2 {
    font-size: 16px;
  }
  .head {
    margin-bottom: 14px;
  }
  .head .link {
    font-size: 11.5px;
  }
  .card:not(.flush) {
    padding: 15px;
  }
  .range {
    grid-template-columns: 1fr;
  }
  .range .between {
    font-size: 11px;
  }
  .stat strong,
  .stats .stat strong,
  .four .stat strong {
    font-size: 16px;
  }
  .stat span:first-child {
    font-size: 11.5px;
  }
  h1 {
    font-size: 24px;
  }
  .three {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .three:has(.field) {
    grid-template-columns: 1fr;
  }
  .inset {
    padding: 12px;
  }
  .allocation {
    gap: 13px;
    font-size: 12px;
  }
  .segment {
    max-width: 100%;
  }
  .segment button {
    font-size: 11.5px;
  }
  .switch button {
    padding: 4px 7px;
  }
  .graphic text {
    font-size: 15px;
  }
  .graphic {
    overflow: visible;
  }
  .dhead,
  .dbody,
  .dfoot {
    padding: 16px;
  }
  .dhead {
    padding-block: 10px;
  }
  .dfoot {
    flex-wrap: wrap;
  }
  td,
  th {
    padding: 10px;
  }
  .hovercard {
    padding: 8px 10px;
  }
  .expand .chartArea {
    height: calc(100dvh - 208px);
  }
}
@media (max-width: 390px) {
  .stockactions .square:nth-child(2) {
    display: none;
  }
  .brand {
    font-size: 18px;
  }
  .brand svg {
    width: 27px;
    height: 27px;
  }
  .source {
    padding: 4px 6px;
  }
  .tools .ghost {
    padding: 5px;
  }
  .company h1 {
    font-size: 16px;
  }
  .watchLabels {
    padding-inline: 14px;
  }
  .wrow {
    padding-inline: 12px;
  }
  .company .logo {
    width: 34px;
    height: 34px;
  }
  .toolbar > .segment button {
    padding-inline: 8px;
  }
  .amount {
    font-size: 27px;
  }
  .move {
    font-size: 12px;
  }
  .chartBottom {
    font-size: 10px;
  }
}
@media (max-width: 350px) {
  .avatar {
    display: none;
  }
  .priceBox {
    gap: 6px;
  }
  .priceBox .small {
    display: none;
  }
  .wrow {
    gap: 5px;
  }
  .wrow b {
    font-size: 11.5px;
  }
  .tapeItem {
    min-width: 139px;
  }
  .source {
    font-size: 10px;
  }
  .stockhead {
    padding-inline: 12px;
  }
}
@media print {
  @page {
    size: A4;
    margin: 16mm;
  }
  :root,
  :root.light {
    --base: white;
    --text: #27283d;
    --ink: #14152b;
    --mute: #515672;
    --line: #dee0ed;
    --purple: #673adf;
    --green: #008362;
    --red: #cc3454;
    color-scheme: light;
  }
  body {
    padding: 0;
  }
  body > *:not(#print) {
    display: none !important;
  }
  #print {
    display: block;
    color: var(--ink);
    font-size: 12px;
  }
  #print h1 {
    font-size: 31px;
    margin: 28px 0 5px;
  }
  #print h2 {
    margin: 21px 0 13px;
  }
  #print .four {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    margin: 20px 0;
    border-block: 1px solid var(--line);
    padding-block: 15px;
  }
  #print .stat strong {
    font-size: 16px;
  }
  #print .stat span:first-child {
    font-size: 12px;
  }
  #print .checkPrint {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px 30px;
    margin-bottom: 24px;
    font-size: 11.5px;
  }
  #print .rule {
    margin-top: 18px;
  }
}
.marketmap {
  position: relative;
  height: clamp(390px, 43vw, 625px);
  min-width: 0;
}
.marketmap .tile {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 2px solid var(--panel);
  background: var(--fill);
  gap: 6px;
  overflow: hidden;
  container-type: size;
  min-height: 0;
  padding: 2px;
  color: var(--ink);
}
.tile:hover {
  z-index: 2;
  box-shadow: inset 0 0 0 1.5px var(--tile);
}
.tile:hover .clip {
  color: var(--tile);
}
.tile span {
  max-width: 100%;
  font-size: clamp(10px, min(10cqw, 23cqh), 22px);
  font-weight: 600;
  line-height: 1.15;
}
.tile b {
  font-size: clamp(10px, min(8cqw, 18cqh), 17px);
  font-weight: 500;
  line-height: 1.1;
}
.tile small {
  color: var(--text);
  font-size: clamp(10px, min(7cqw, 16cqh), 13px);
}
body:not(.expand) .chartArea {
  max-height: 45vh;
  min-height: 228px;
}
.wrow .longcode {
  font-size: 11.5px;
  letter-spacing: -0.04em;
}
@media (max-width: 1100px) {
  .wrow .longcode {
    font-size: 11.1px;
  }
}
@media (max-width: 950px) {
  .marketmap {
    height: 430px;
  }
}
@media (max-width: 700px) {
  .marketmap {
    height: auto;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
  }
  .marketmap .tile {
    position: static;
    width: 100% !important;
    height: 92px !important;
    border: 0;
  }
  .positions table,
  .positions tbody,
  .positions td {
    display: block;
    white-space: normal;
  }
  .positions table thead {
    display: none;
  }
  .positions tr {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    border-top: 1px solid var(--line);
    padding: 13px 0;
    gap: 11px;
    position: relative;
  }
  .positions td {
    border: 0;
    text-align: left;
    padding: 0;
    color: var(--ink);
    font-size: 13px;
  }
  .positions td:first-child {
    grid-column: 1/-1;
  }
  .positions td:last-child {
    position: absolute;
    right: 0;
    top: 12px;
  }
  .positions td:before {
    display: block;
    font-size: 11.5px;
    color: var(--mute);
    margin-bottom: 1px;
  }
  .positions td:nth-child(2):before {
    content: "Quantity";
  }
  .positions td:nth-child(3):before {
    content: "Average cost";
  }
  .positions td:nth-child(4):before {
    content: "Last price";
  }
  .positions td:nth-child(5):before {
    content: "Market value";
  }
  .positions td:nth-child(6):before {
    content: "Unrealised P&L";
  }
  .positions td:nth-child(7):before {
    content: "Return";
  }
}
@media (max-width: 370px) {
  .source {
    font-size: 9.5px;
    padding-inline: 5px;
  }
  .top {
    gap: 4px;
  }
  .priceBox {
    gap: 5px;
  }
}
@media print {
  #print h1 {
    margin-top: 36px;
  }
  #print .four {
    padding-block: 20px;
  }
  #print h2 {
    margin-top: 28px;
  }
  #print .checkPrint {
    gap: 15px 25px;
    margin-bottom: 30px;
  }
}

.replayStats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
}
.replayGraphic {
  overflow: hidden;
}
#playButton {
  min-width: 100px;
}
@media (max-width: 700px) {
  .mapTools select,
  .mapArea {
    display: none;
  }
  .replayStats {
    padding: 10px;
  }
  .replayStats .stat span:first-child {
    font-size: 10px;
  }
  .replayStats .stat strong {
    font-size: 14px;
  }
}
@media (min-width: 781px) and (max-width: 1120px) {
  .chart-tools .sm span {
    display: none;
  }
}
@media (max-width: 366px) {
  .chart-tools .sm span {
    display: none;
  }
}

/* Copyright 2020 The Inter Project Authors (https://github.com/rsms/inter)

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
https://scripts.sil.org/OFL


-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded, 
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.
 */
@font-face{font-family:Lens;font-weight:400;font-display:swap;src:url(data:font/woff;base64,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) format('woff')}
@font-face{font-family:Lens;font-weight:700;font-display:swap;src:url(data:font/woff;base64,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) format('woff')}
/* Copyright 2020 The DM Mono Project Authors (https://www.github.com/googlefonts/dm-mono)

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
http://scripts.sil.org/OFL


-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded, 
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.
 */
@font-face{font-family:Mono;font-weight:400;font-display:swap;src:url(data:font/woff;base64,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) format('woff')}

</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header id="header"></header>
<div id="markets"></div>
<div id="message" role="status"></div>
<main id="main" tabindex="-1"></main>
<footer id="foot"></footer>
<nav id="mobile" aria-label="Mobile"></nav>
<div id="print"></div>
<dialog id="dialog" aria-labelledby="dtitle"></dialog>
<div id="toast" role="status"></div>
<noscript>Enable JavaScript to run EquityLens.</noscript>
<script>
"use strict";
const backend = /*SERVER*/null;
const catalogue = {
  NSE_STOCKS: {
    "Reliance Industries": "RELIANCE.NS",
    "HDFC Bank": "HDFCBANK.NS",
    "ICICI Bank": "ICICIBANK.NS",
    TCS: "TCS.NS",
    Infosys: "INFY.NS",
    ITC: "ITC.NS",
    "Tata Motors": "TMPV.NS",
    "Bharti Airtel": "BHARTIARTL.NS",
    SBI: "SBIN.NS",
    "Larsen & Toubro": "LT.NS",
    "Sun Pharma": "SUNPHARMA.NS",
    "Bajaj Finance": "BAJFINANCE.NS",
    "Hindustan Unilever": "HINDUNILVR.NS",
    "Mahindra & Mahindra": "M&M.NS",
    NTPC: "NTPC.NS",
    "HCL Tech": "HCLTECH.NS",
    "Maruti Suzuki": "MARUTI.NS",
    Titan: "TITAN.NS",
    HAL: "HAL.NS",
    BEL: "BEL.NS",
  },
  PEER_MAP: {
    "RELIANCE.NS": ["ONGC.NS", "BPCL.NS", "IOC.NS", "ADANIENT.NS"],
    "HDFCBANK.NS": ["ICICIBANK.NS", "SBIN.NS", "AXISBANK.NS", "KOTAKBANK.NS"],
    "ICICIBANK.NS": ["HDFCBANK.NS", "SBIN.NS", "AXISBANK.NS", "KOTAKBANK.NS"],
    "TCS.NS": ["INFY.NS", "HCLTECH.NS", "WIPRO.NS", "TECHM.NS"],
    "INFY.NS": ["TCS.NS", "HCLTECH.NS", "WIPRO.NS", "LTIM.NS"],
    "ITC.NS": ["HINDUNILVR.NS", "NESTLEIND.NS", "BRITANNIA.NS", "VBL.NS"],
    "TMPV.NS": ["M&M.NS", "MARUTI.NS", "BAJAJ-AUTO.NS", "EICHERMOT.NS"],
    "BHARTIARTL.NS": ["IDEA.NS", "INDUSTOWER.NS", "TATACOMM.NS"],
    "SBIN.NS": ["HDFCBANK.NS", "ICICIBANK.NS", "BANKBARODA.NS", "PNB.NS"],
    "LT.NS": ["SIEMENS.NS", "ABB.NS", "HAL.NS", "BHEL.NS"],
    "SUNPHARMA.NS": ["CIPLA.NS", "DRREDDY.NS", "DIVISLAB.NS", "LUPIN.NS"],
    "BAJFINANCE.NS": ["BAJAJFINSV.NS", "CHOLAFIN.NS", "SHRIRAMFIN.NS", "JIOFIN.NS"],
    "HINDUNILVR.NS": ["ITC.NS", "NESTLEIND.NS", "DABUR.NS", "MARICO.NS"],
    "M&M.NS": ["MARUTI.NS", "TMPV.NS", "EICHERMOT.NS", "TVSMOTOR.NS"],
    "NTPC.NS": ["POWERGRID.NS", "TATAPOWER.NS", "NHPC.NS", "ADANIPOWER.NS"],
    "HAL.NS": ["BEL.NS", "MAZDOCK.NS", "BDL.NS", "LT.NS"],
  },
  MACRO: [
    ["NIFTY 50", "^NSEI", ""],
    ["BANK NIFTY", "^NSEBANK", ""],
    ["SENSEX", "^BSESN", ""],
    ["INDIA VIX", "^INDIAVIX", ""],
    ["USD / INR", "INR=X", "\u20b9"],
    ["GOLD", "GC=F", "$"],
  ],
};
const $ = (s) => document.querySelector(s),
  root = document.documentElement,
  dialog = $("#dialog");
const icons = {
  play: "M7 4v16l13-8Z",
  pause: "M7 4v16M17 4v16",
  prev: "M15 5l-7 7 7 7",
  home: "M3 3h7v9H3zM14 3h7v5h-7zM3 16h7v5H3zM14 12h7v9h-7z",
  screen:
    "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h6m4 0h8M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M13 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  pie: "M10 3a9 9 0 1 0 11 11H10ZM14 2v8h8a9 9 0 0 0-8-8Z",
  book: "M5 20V5a2 2 0 0 1 2-2h12v15H7a2 2 0 0 0 0 4h12M9 8h6M9 12h4",
  search: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5",
  bell: "M18 9A6 6 0 0 0 6 9c0 6-2 6-2 8h16c0-2-2-2-2-8M10 20q2 3 4 0M12 2v1",
  star: "m12 2 3 6.35L22 9.4l-5 5 .98 7-5.98-3.24L6 21.4l1-7-5-5 7-1.05Z",
  sun: "M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  moon: "M21 13a9 9 0 0 1-10-10 9 9 0 1 0 10 10Z",
  chev: "m6 9 6 6 6-6",
  next: "m9 6 6 6-6 6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
  save: "M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  check: "m4 12 5 5L20 6",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5M12 8h.01",
  bars: "M5 20v-8M12 20V4M19 20V9",
  line: "M3 18 8 10l5 4 8-10M3 21h18",
  candle: "M6 3v4m0 8v6M3.5 7h5v8h-5zM16 3v7m0 8v3m-2.5-11h5v8h-5z",
  expand: "M3 9V3h6M15 3h6v6M3 15v6h6M15 21h6v-6",
  compare: "M3 7h17l-4-4M21 17H4l4 4M12 11v2",
  indicator: "M4 4v16h17M7 14l4-5 4 3 6-8M8 17h.01M12 17h.01M16 17h.01M20 17h.01",
  refresh: "M3 10a9 9 0 0 1 15-5l2 2M21 3v5h-5M21 14a9 9 0 0 1-15 5l-2-2M3 21v-5h5",
  more: "M5 12h.1M12 12h.1M19 12h.1",
  list: "M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1",
  trash: "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
  edit: "M4 15 16 3l5 5L9 20l-6 1ZM13 6l5 5",
  notes: "M5 3h10l4 4v14H5ZM14 3v6h5M9 12h6M9 16h4",
  pin: "M7 3h10l-1 6 4 5H4l4-5ZM12 14v7",
  watch: "M4 3h16v18l-8-5-8 5z",
  chart: "M3 19V4M3 19H21M6 14l5-5 4 3 6-7",
  up: "M4 16 17 3M6 3h11v11",
  down: "M4 6l13 13M6 19h11V8",
  external: "M10 4H4v16h16v-6M14 3h7v7M10 14 21 3",
};
const icon = (name, cls = "") =>
  `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name]}" ${name === "more" ? 'stroke-width="3.5"' : ""}/></svg>`;
function esc(v) {
  return String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
}
const btn = (id, body, cls = "", title = "", attrs = "") =>
  `<button type="button" class="${cls}" data-a="${esc(id)}" ${title ? `aria-label="${esc(title)}" title="${esc(title)}"` : ""} ${attrs}>${body}</button>`;
const ib = (id, name, title, cls = "ghost", attrs = "") => btn(id, icon(name), cls, title, attrs);
const link = (id, label) => btn(id, label + icon("arrow"), "link");
const head = (h, actions = "", tip = "") =>
  `<div class="head"><div class="flex"><h2>${esc(h)}</h2>${tip ? ib("info:" + tip, "info", "About " + h, "bare small") : ""}</div>${actions}</div>`;
const title = (h, sub, body = "") =>
  `<div class="title wrap"><div><h1>${esc(h)}</h1><p>${esc(sub)}</p></div>${body}</div>`;
const stat = (l, v, sub = "") =>
  `<div class="stat"><span>${esc(l)}</span><strong>${v}</strong>${sub ? `<small>${sub}</small>` : ""}</div>`;
const empty = (h, p, act = "", ic = "info") =>
  `<div class="empty">${icon(ic)}<h3>${esc(h)}</h3><p>${esc(p)}</p>${act}</div>`;
const segment = (name, choices, active, cls = "") =>
  `<div class="segment ${cls}">${choices.map((v) => btn(name + ":" + v, esc(v), v === active ? "active" : "", "", `aria-pressed="${v === active}"`)).join("")}</div>`;
const table = (headers, rows, cls = "") =>
  `<div class="scroll"><table class="${cls}"><thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((v) => `<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const option = (id, ic, label, sub = "") =>
  btn(
    id,
    (ic.startsWith("<") ? ic : icon(ic)) +
      `<span class="grow">${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span>` +
      icon("next"),
    "option",
  );
const finite = Number.isFinite;
const num = (v, n = 2) =>
  finite(v) ? v.toLocaleString("en-IN", { minimumFractionDigits: n, maximumFractionDigits: n }) : "—";
const rs = (v, n = 2) => (finite(v) ? "₹" + num(v, n) : "—");
const percent = (v, n = 2) => (finite(v) ? num(v, n) + "%" : "—");
const times = (v) => (finite(v) ? num(v, 1) + "×" : "—");
const cr = (v) => (finite(v) ? rs(v / 1e7, 0) + " Cr" : "—");
const cap = (v) => (finite(v) ? (v >= 1e12 ? rs(v / 1e12) + " L Cr" : cr(v)) : "—");
const compact = (v) =>
  !finite(v)
    ? "—"
    : v >= 1e9
      ? num(v / 1e9, 2) + "B"
      : v >= 1e6
        ? num(v / 1e6, 2) + "M"
        : v >= 1000
          ? num(v / 1e3, 1) + "K"
          : num(v, 0);
const sign = (v) => (v > 0 ? "+" : "");
const tone = (v) => (finite(v) ? (v > 0 ? "green" : v < 0 ? "red" : "mute") : "mute");
const pct = (v, n = 2) => `<span class="${tone(v)} pct">${sign(v)}${percent(v, n)}</span>`;
const sum = (v) => v.reduce((a, b) => a + b, 0),
  avg = (v) => (v.length ? sum(v) / v.length : null);
const sd = (a, sample = false) => {
  let m = avg(a);
  return a.length > +sample ? Math.sqrt(sum(a.map((x) => (x - m) ** 2)) / (a.length - +sample)) : 0;
};
const ret = (a, b) => (finite(a) && finite(b) && b > 0 ? 100 * (a / b - 1) : null);
const clamp = (a, l, h) => Math.min(h, Math.max(l, a));
const datestr = (s, year = true) =>
  s
    ? new Date(s + "T00:00:00Z").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: year ? "numeric" : undefined,
        timeZone: "UTC",
      })
    : "—";
const code = (s) => s.replace(/\.(NS|BO)$/, "");
const exchange = (s) => (s.endsWith(".BO") ? "BSE" : s.endsWith(".NS") ? "NSE" : "Index");
const brand = `<svg viewBox="0 0 40 40" aria-hidden="true"><defs><linearGradient id="lens" x2=".8" y2="1"><stop stop-color="#ccbcff"/><stop offset=".55" stop-color="#a482ff"/><stop offset="1" stop-color="#7640ff"/></linearGradient></defs><path d="M4 23a15 15 0 1 1 8 10" stroke="url(#lens)" fill="none" stroke-width="5.5" stroke-linecap="round"/><path d="m3 32 12-15 6 7 14-17" stroke="url(#lens)" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg><span>Equity<span>Lens</span></span>`;
const logos = {
  RELIANCE: `<path fill="#c19237" d="M28 6c-5 4-7 9-5 13 2 5 9 8 9 15 0 4-3 7-8 7h-3c-4-5-2-11 2-15-8 2-12 8-10 14C-1 34 0 12 17 8c-3 6-2 11 1 14-1-8 4-14 10-16ZM33 11c11 6 13 23 1 28 8-11-5-14-5-21 0-3 2-6 4-7Z"/>`,
  HDFCBANK:
    '<rect x="6" y="6" width="34" height="34" fill="#ed1d2d"/><path d="M21 6h4v34h-4zM6 21h34v4H6zM13 13h20v20H13z" fill="#fff"/><rect x="17" y="17" width="12" height="12" fill="#114897"/>',
  TCS: '<text x="23" y="30" font-family="Arial" font-weight="bold" letter-spacing="-1.4" text-anchor="middle" font-size="24"><tspan fill="#e84269">t</tspan><tspan fill="#ac3db2">c</tspan><tspan fill="#326bd2">s</tspan></text>',
  INFY: '<text x="23" y="27" font-family="Georgia,serif" text-anchor="middle" fill="#006bb3" font-size="14" letter-spacing="-1">Infosys</text>',
  ICICIBANK:
    '<ellipse transform="rotate(36 23 23)" cx="23" cy="23" rx="12" ry="20" fill="#bc3d14"/><path d="M8 28C9 16 25 2 32 8Q18 8 8 30" fill="#fc9210"/><path d="M21 20q8-5 6 0l-5 12q-1 3 5 0-13 12-11 2Z" fill="white"/><circle cx="29" cy="13" r="3" fill="white"/>',
  BHARTIARTL:
    '<path d="M9 25C-2 11 46-1 39 17 35 27 11 43 8 35 6 29 27 19 29 16 22 16 11 20 9 25Z" fill="#ed1b23"/>',
  TMPV: '<path d="M4 21C6 5 40 5 42 21q-19-6-38 0ZM4 23c4-1 10-1 13 1l3 13Q5 34 4 23ZM42 23Q41 34 26 37l3-13q4-3 13-1" fill="#2459a7"/>',
  SBIN: '<path fill="#1597dc" d="M21 40a17 17 0 1 1 4 0V27a5 5 0 1 0-4 0Z"/>',
  ITC: '<path d="M8 31 23 6l15 25H28L23 18l-5 13Z" fill="#163377"/><text x="23" y="38" fill="#163377" font-size="8" text-anchor="middle" font-weight="bold">ITC</text>',
  LT: '<circle cx="23" cy="23" r="17" fill="#fff" stroke="#1459a3" stroke-width="2"/><path stroke="#1459a3" stroke-width="3" d="m20 10-6 18h22M8 18h23m-3 0-6 18" fill="none"/>',
};
function logo(s) {
  const k = code(s),
    c = ["#c2b1fc", "#ffceaa", "#90dcde", "#c1d3ff"][k.charCodeAt(0) % 4];
  return `<span class="logo" style="--logo:${logos[k] ? "#fff" : c}" aria-hidden="true">${logos[k] ? `<svg viewBox="0 0 46 46">${logos[k]}</svg>` : esc(k.slice(0, 2))}</span>`;
}
function select(name, items, v, label) {
  return `<select id="${name}" aria-label="${esc(label || name)}">${items.map((x) => `<option ${v === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`;
}
function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem("equitylens.4." + key)) ?? fallback;
  } catch {
    return fallback;
  }
}
function write(key, v) {
  try {
    localStorage.setItem("equitylens.4." + key, JSON.stringify(v));
    return true;
  } catch {
    return false;
  }
}
function show(h, body, foot = "", wide = false) {
  dialog.className = wide ? "wide" : "";
  dialog.innerHTML = `<div class="dhead between"><h2 id="dtitle">${esc(h)}</h2>${ib("close", "close", "Close")}</div><div class="dbody">${body}<div id="dialogError" role="alert"></div></div>${foot ? `<div class="dfoot">${foot}</div>` : ""}`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
const done = (a, label) => btn("close", "Cancel") + btn(a, label, "primary");
let toastTimer;
function toast(s) {
  clearTimeout(toastTimer);
  $("#toast").textContent = s;
  $("#toast").classList.add("visible");
  toastTimer = setTimeout(() => $("#toast").classList.remove("visible"), 3600);
}
function problem(msg) {
  if (dialog.open) $("#dialogError").textContent = msg;
  else toast(msg);
}
function save(name, content, mime = "text/plain") {
  let u = URL.createObjectURL(new Blob([content], { type: mime })),
    a = document.createElement("a");
  a.href = u;
  a.download = "EquityLens-" + (demo ? "DEMO-" : "") + name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(u), 5000);
}
function csv(name, data) {
  const field = (v) => {
    let s = String(v ?? "");
    if (typeof v === "string" && /^\s*[=+@-]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  };
  save(
    name + ".csv",
    "\uFEFF" + data.map((row) => row.map(field).join(",")).join("\r\n"),
    "text/csv;charset=utf-8",
  );
}

// The offline sandbox and provider feed never share quotes, portfolios or alerts.
const core = Object.values(catalogue.NSE_STOCKS),
  indices = catalogue.MACRO.map((a) => a[1]),
  peerMap = catalogue.PEER_MAP;
const universe = [...new Set([...core, ...Object.values(peerMap).flat()])];
const labels = Object.fromEntries(Object.entries(catalogue.NSE_STOCKS).map(([k, v]) => [v, k]));
for (let [label, s] of catalogue.MACRO) labels[s] = label;
const names = [
  "Reliance Industries",
  "HDFC Bank",
  "ICICI Bank",
  "Tata Consultancy Services",
  "Infosys",
  "ITC",
  "Tata Motors",
  "Bharti Airtel",
  "State Bank of India",
  "Larsen & Toubro",
  "Sun Pharmaceutical",
  "Bajaj Finance",
  "Hindustan Unilever",
  "Mahindra & Mahindra",
  "NTPC",
  "HCL Technologies",
  "Maruti Suzuki",
  "Titan Company",
  "Hindustan Aeronautics",
  "Bharat Electronics",
];
const sectors = [
  "Energy",
  "Banking",
  "Banking",
  "Technology",
  "Technology",
  "Consumer goods",
  "Automotive",
  "Telecom",
  "Banking",
  "Industrials",
  "Healthcare",
  "Finance",
  "Consumer goods",
  "Automotive",
  "Utilities",
  "Technology",
  "Automotive",
  "Consumer goods",
  "Industrials",
  "Industrials",
];
const prices = [
  1482.65, 1736.45, 1249.6, 3821.05, 1615.3, 443.7, 737, 1784.95, 821.75, 3412.95, 1791, 801, 2309, 3020,
  363, 1807, 12830, 3520, 4690, 312,
];
const changes = [
  1.84, -0.68, 1.07, 0.92, -1.13, 0.44, 2.17, -0.46, 1.28, -0.8, 0.58, 1.51, -0.43, 0.91, 0.38, -0.47,
  1.32, 1.41, -1.08, -2.06,
];
const macroPrices = [24843.75, 53268.4, 81752.82, 13.86, 85.56, 3370.4],
  macroMoves = [0.68, 0.42, 0.57, -2.14, 0.11, -0.39];
const initialWatch = [0, 3, 1, 4, 2, 7, 8].map((i) => core[i]);
const defaults = () => ({
  sym: core[0],
  watch: [...initialWatch],
  alerts: [],
  holdings: [],
  notes: {},
  groups: {},
  assumptions: {},
  extra: [],
});
let demo = true,
  session = Object.assign(defaults(), read("demo", {})),
  symbol = session.sym;
const data = new Map(),
  demoCache = new Map(),
  articles = new Map(),
  briefs = new Map();
let page = "terminal",
  tab = "Overview",
  range = "1Y",
  kind = "area",
  overlays = read("indicators", ["Volume"]),
  benchmark = null,
  zoom = null;
let statement = "Income",
  compareList = null,
  searchMode = "open",
  noteSymbol = null,
  activeAlert = null,
  screenSort = "Market cap",
  ascending = false,
  screenFilters = [50, 10, 10000],
  watchSort = "Manual",
  notice = "",
  loading = false;
let rate = 6.5,
  horizon = 252;
const dark = !read("light", false);
root.classList.toggle("light", !dark);
function persist() {
  session.sym = symbol;
  if (!write(demo ? "demo" : "feed", session))
    toast("Browser storage unavailable. Changes last for this tab only.");
}
function rng(seed) {
  return () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
}
const hash = (s) => [...s].reduce((h, v) => (31 * h + v.charCodeAt(0)) >>> 0, 9931);
const round = (v) => Math.round(v * 100) / 100;
const days = [];
for (let t = Date.UTC(2025, 5, 30); days.length < 1261; t -= 86400000) {
  let d = new Date(t);
  if (![0, 6].includes(d.getUTCDay())) days.unshift(d.toISOString().slice(0, 10));
}
function demoHistory(s, price, change, random) {
  const a = [],
    n = days.length;
  let next = price;
  const knots = [
    -18, -17, -14, -16, -12, -10, -13, -15, -9, -6, -9, -8, -11, -7, -6, -4, -8, -11, -9, -7, -1, -4, -5,
    -3, -1, 1, -3, -5, -3, -2, 1, 0,
  ];
  for (let j = 0; j < n; j++) {
    let d = days[n - 1 - j],
      c = next;
    if (j === 0) next = price / (1 + change / 100);
    else next = c * Math.exp((random() + random() + random() - 1.5) * 0.027 - 0.0006);
    let o = next * (0.996 + random() * 0.008);
    a.unshift({
      d,
      c: round(c),
      o: round(o),
      h: round(Math.max(o, c) * (1 + 0.012 * random())),
      l: round(Math.min(o, c) * (1 - 0.012 * random())),
      v: Math.round((0.22 + random() ** 2) * 21000000),
    });
  }
  if (s === core[0]) {
    let first = n - 253,
      wave = 0;
    for (let j = 0; j < 253; j++) {
      const k = (j / 252) * (knots.length - 1),
        i = Math.floor(k),
        r = a[first + j],
        base = knots[i] + ((knots[i + 1] ?? 0) - knots[i]) * (k - i);
      wave = 0.42 * wave + (random() + random() - 1) * 1.65;
      if (j < 251) r.c = round(price * (1 + (base + wave) / 100));
      r.o = round((a[first + j - 1]?.c || r.c) * (1 + (random() - 0.5) * 0.013));
      r.h = round(Math.max(r.o, r.c) * (1 + 0.009 * random()));
      r.l = round(Math.min(r.o, r.c) * (1 - 0.009 * random()));
    }
    let scale = a[first].c / a[first - 1].c;
    for (let j = 0; j < first; j++) for (let k of ["o", "h", "l", "c"]) a[j][k] = round(a[j][k] * scale);
  }
  return a;
}
function sample(s) {
  if (demoCache.has(s)) return demoCache.get(s);
  let i = core.indexOf(s),
    m = indices.indexOf(s),
    random = rng(hash(s)),
    p = prices[i] ?? macroPrices[m] ?? round(190 + random() * 3700),
    move = changes[i] ?? macroMoves[m] ?? round(random() * 5 - 2.5);
  const bars = demoHistory(s, p, move, random);
  const name = names[i] || labels[s] || code(s),
    sector = sectors[i] || "Illustrative company";
  const shares = i === 0 ? 13.53e9 : Math.round((0.1 + random() * 4) * 1e9);
  const marketCap = p * shares,
    pe = i === 0 ? 26.82 : 8 + random() * 55,
    roe = i === 0 ? 9.21 : 5 + random() * 29,
    margin = i === 0 ? 14.82 : 10 + random() * 25;
  const equity = marketCap / pe / (roe / 100),
    de = i === 0 ? 0.42 : random() * 1.4,
    debt = equity * de,
    cash = equity * 0.18,
    fcf = marketCap * (0.045 + random() * 0.045),
    rev = marketCap / pe / ((margin * 0.62) / 100);
  let book = {};
  for (let j = 0; j < 5; j++) {
    let year = 2021 + j,
      k = Math.pow(1.105, j - 4) * (0.96 + 0.08 * random()),
      sales = rev * k,
      profit = (marketCap / pe) * k,
      ebit = (sales * (margin + j - 4)) / 100,
      asset = (equity + debt) * 1.22 * k,
      ocf = fcf * 1.58 * k;
    book[year + "-03-31"] = {
      rev: sales,
      cost: sales * (0.6 - j * 0.01),
      gp: sales * (0.4 + j * 0.01),
      ebit,
      interest: debt * 0.042 * k,
      dep: asset * 0.03,
      pre: profit * 1.33,
      tax: profit * 0.33,
      ni: profit,
      eps: profit / shares,
      cash: cash * k,
      ca: asset * (0.28 + 0.01 * j),
      ppe: asset * 0.42,
      assets: asset,
      cl: asset * 0.17,
      lt: debt * 0.8 * k * (1.1 - 0.025 * j),
      debt: debt * k,
      liab: asset - equity * k,
      equity: equity * k,
      shares,
      ocf,
      icf: -0.7 * ocf,
      fin: -0.18 * ocf,
      capex: -fcf * 0.58 * k,
      fcf: fcf * k,
      change: 0.12 * ocf,
    };
  }
  const q = {};
  ["2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"].forEach((d, i) => {
    q[d] = Object.fromEntries(
      Object.entries(book["2025-03-31"]).map(([k, v]) => [k, v * [0.22, 0.235, 0.255, 0.29][i]]),
    );
  });
  const result = {
    s,
    name,
    sector,
    bars,
    info: {
      marketCap,
      pe,
      pb: marketCap / equity,
      roe,
      margin,
      de,
      yield: i === 0 ? 0.68 : random() * 2,
      fcf,
      cash,
      debt,
      shares,
    },
    book,
    q,
  };
  demoCache.set(s, result);
  return result;
}
function asset(s = symbol) {
  return demo
    ? sample(s)
    : data.get(s) || { s, name: labels[s] || code(s), sector: "", bars: [], info: {}, book: {}, q: {} };
}
const last = (s) => asset(s).bars.at(-1),
  close = (s) => last(s)?.c;
const daily = (s) => ret(close(s), asset(s).bars.at(-2)?.c);
const pctRange = (s, n) => ret(close(s), asset(s).bars.at(-1 - n)?.c);
const norm = (s) => {
  s = s.toUpperCase().trim();
  if (!/^[A-Z0-9][A-Z0-9&_-]{0,24}(\.(NS|BO))?$/.test(s)) return "";
  return s.includes(".") ? s : s + ".NS";
};
const allSymbols = () => [
  ...new Set([
    ...universe,
    ...session.extra,
    ...session.watch,
    ...session.holdings.map((x) => x.s),
    symbol,
  ]),
];
function candidateName(s) {
  return data.has(s) && !demo ? data.get(s).name : names[core.indexOf(s)] || labels[s] || code(s);
}
const ratio = (x, y, scale = 1) => (finite(x) && y > 0 && finite(y) ? (x / y) * scale : null);
function checks(book = asset().book) {
  let keys = Object.keys(book).sort(),
    b = book[keys.at(-1)] || {},
    a = book[keys.at(-2)] || {};
  let test = (label, x, y = 0, cmp = (u, v) => u > v) => [
    label,
    finite(x) && finite(y) ? cmp(x, y) : null,
  ];
  return [
    test("Positive net income", b.ni),
    test("Positive operating cash flow", b.ocf),
    test("Rising return on assets", ratio(b.ni, b.assets), ratio(a.ni, a.assets)),
    test("Cash flow above net income", b.ocf, b.ni),
    test(
      "Long-term leverage stable or down",
      ratio(b.lt, b.assets),
      ratio(a.lt, a.assets),
      (x, y) => x <= y,
    ),
    test("Improving current ratio", ratio(b.ca, b.cl), ratio(a.ca, a.cl)),
    test("Share count up by no more than 0.5%", b.shares, a.shares, (x, y) => x <= y * 1.005),
    test("Rising gross margin", ratio(b.gp, b.rev), ratio(a.gp, a.rev)),
    test("Improving asset turnover", ratio(b.rev, b.assets), ratio(a.rev, a.assets)),
  ];
}
function score() {
  let a = checks().filter((r) => r[1] !== null);
  return a.length ? sum(a.map((r) => +r[1])) + " / " + a.length : "—";
}
function roce() {
  let b = asset().book,
    r = b[Object.keys(b).sort().at(-1)] || {};
  return finite(r.assets) && finite(r.cl) ? ratio(r.ebit, r.assets - r.cl, 100) : null;
}
function tech(a) {
  let gain = 0,
    loss = 0,
    ema = null,
    tr = [],
    v50 = 0,
    v200 = 0;
  return a.map((b, i) => {
    let diff = b.c - (a[i - 1]?.c ?? b.c),
      g = Math.max(0, diff),
      l = Math.max(0, -diff);
    if (i <= 14) {
      gain += g / 14;
      loss += l / 14;
    } else {
      gain = (gain * 13 + g) / 14;
      loss = (loss * 13 + l) / 14;
    }
    let prev = a[i - 1]?.c ?? b.c;
    tr.push(
      finite(b.h) && finite(b.l) ? Math.max(b.h - b.l, Math.abs(b.h - prev), Math.abs(b.l - prev)) : NaN,
    );
    ema = i ? (2 * b.c + 19 * ema) / 21 : b.c;
    v50 += b.c - (a[i - 50]?.c || 0);
    v200 += b.c - (a[i - 200]?.c || 0);
    return {
      ...b,
      "EMA 20": i >= 19 ? ema : null,
      "SMA 50": i >= 49 ? v50 / 50 : null,
      "SMA 200": i >= 199 ? v200 / 200 : null,
      RSI: i < 14 ? null : gain + loss === 0 ? 50 : (100 * gain) / (gain + loss),
      atr: i < 13 ? null : avg(tr.slice(-14)),
    };
  });
}
const windowSizes = { "1M": 21, "3M": 63, "6M": 126, "1Y": 252, "3Y": 756, "5Y": 1260 };
const indicatorNames = ["Volume", "EMA 20", "SMA 50", "SMA 200", "RSI"];
const palette = ["#a887ff", "#43cdb4", "#f8bf69", "#68b4ff", "#f77e9f", "#c7da65", "#ddaaff", "#63d9ea"];
const returns = (bars) => bars.slice(1).map((b, i) => b.c / bars[i].c - 1);
function stats(a = asset().bars) {
  if (a.length < 31) return {};
  let r = returns(a),
    sigma = sd(r, true),
    v = [...r].sort((a, b) => a - b),
    peak = a[0].c,
    dd = a.map((b) => {
      peak = Math.max(peak, b.c);
      return (b.c / peak - 1) * 100;
    }),
    q = v[Math.floor(0.05 * (v.length - 1))];
  return {
    vol: sigma * Math.sqrt(252) * 100,
    sharpe: sigma ? ((avg(r) - rate / 25200) / sigma) * Math.sqrt(252) : null,
    dd,
    maxdd: Math.min(...dd),
    var95: -100 * q,
    tail: -100 * avg(r.filter((x) => x <= q)),
  };
}

// Market strip, company workspace and watchlist.
const nav = {
  terminal: ["Terminal", "home"],
  screen: ["Screener", "screen"],
  portfolio: ["Portfolio", "pie"],
  research: ["Research", "book"],
};
const tabs = ["Overview", "Financials", "Peers", "Valuation", "Risk", "News"];
let sparkID = 0;
function path(points, continuous = false) {
  let d = "",
    valid = false;
  for (let p of points) {
    if (!p || !p.every(finite)) {
      valid = false;
      continue;
    }
    d += (valid || continuous ? "L" : "M") + p.map((x) => +x.toFixed(2)).join(" ");
    valid = true;
  }
  return d;
}
function spark(a, n = 32) {
  if (a.length < 2) return "";
  const bars = a.slice(-n),
    v = bars.map((r) => r.c),
    lo = Math.min(...v),
    hi = Math.max(...v),
    c = tone(ret(v.at(-1), v.at(-2))),
    id = "spark" + sparkID++;
  const d = path(v.map((v, i) => [(100 * i) / (bars.length - 1), 27 - (24 * (v - lo)) / (hi - lo || 1)]));
  return `<svg class="spark ${c}" viewBox="0 0 100 32" aria-hidden="true" preserveAspectRatio="none"><defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".23"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs><path d="${d}V32H0Z" fill="url(#${id})"/><path d="${d}" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" fill="none"/></svg>`;
}
function header() {
  let navigation = Object.entries(nav)
    .map(([key, [label, ic]]) =>
      btn(
        "go:" + key,
        icon(ic) + label,
        "tab " + (page === key ? "active" : ""),
        "",
        page === key ? 'aria-current="page"' : "",
      ),
    )
    .join("");
  $("#header").innerHTML =
    `<div class="shell top">${btn("go:terminal", brand, "bare brand", "EquityLens terminal")}<nav class="navigation" aria-label="Workspace">${navigation}</nav>
 <div class="tools">${btn("search", icon("search") + "<span>Search stocks</span><kbd>Ctrl K</kbd>", "searchbox", "Search stocks")}
 ${btn("source", `<i class="dot ${loading ? "purple" : demo ? "gold" : "green"}"></i><span>${loading ? (demo ? "Demo · loading" : "Updating") : demo ? "Demo data" : "Yahoo"}</span>${icon("chev")}`, "source", "Data source and refresh")}
 <div class="cluster">${ib("alerts", "bell", "Price alerts", "ghost " + (hits().length ? "hit" : ""), 'id="alertButton"') + ib("theme", root.classList.contains("light") ? "moon" : "sun", "Switch theme", "ghost themeBtn") + btn("prefs", "MG", "avatar", "Workspace preferences")}</div></div></div>`;
  $("#mobile").innerHTML = navigation;
  $("#markets").innerHTML = `<div class="shell tape">${catalogue.MACRO.map(([label, s, prefix]) => {
    let a = asset(s);
    return btn(
      "index:" + s,
      `<span><span class="tickerlabel">${label}</span><span class="quote">${prefix}${num(close(s))}</span></span><span class="marketMove">${spark(a.bars, 26)}${pct(daily(s))}</span>`,
      "bare tapeItem",
      label + " · " + datestr(last(s)?.d) + " · market details",
    );
  }).join("")}</div>`;
  $("#message").innerHTML = notice
    ? `<div class="notice between"><span>${esc(notice)}</span>${ib("dismiss", "close", "Dismiss", "bare")}</div>`
    : "";
  $("#foot").innerHTML =
    `<span>${demo ? "Demo data · Synthetic prices and financials" : "Yahoo Finance · Daily prices may be delayed or incomplete"} · Research only · No trade execution</span><div class="flex">${btn("guide", "Data & methods", "link")}${btn("keys", "Shortcuts", "link")}</div>`;
}
function watchName(s) {
  const k = code(s);
  const short = {
    TCS: "Tata Consultancy",
    RELIANCE: "Reliance Ind.",
    SBIN: "State Bank",
    BHARTIARTL: "Bharti Airtel",
  };
  return short[k] || labels[s] || asset(s).name;
}
function watch() {
  let entries = session.watch.slice();
  if (watchSort === "A–Z") entries.sort();
  if (watchSort === "Change") entries.sort((a, b) => (daily(b) ?? -Infinity) - (daily(a) ?? -Infinity));
  return `<article class="card flush"><div class="between watchHead">${btn("manage", "My watchlist" + icon("chev"), "bare watchTitle", "Manage watchlist")}<div class="cluster">${ib("addWatch", "plus", "Add stock to watchlist", "sm") + ib("manage", "more", "Watchlist settings")}</div></div>
 <div class="watchLabels"><span>Symbol</span><span>Trend</span><span>Price / 1D</span></div>
 <div class="watchEntries">${entries.map((s) => btn("open:" + s, `<span class="flex">${logo(s)}<span class="grow"><b class="clip ${code(s).length > 8 ? "longcode" : ""}">${esc(code(s))}</b><small class="clip">${esc(watchName(s))}</small></span></span>${spark(asset(s).bars, 28) || "<span></span>"}<span class="number"><b>${num(close(s))}</b><small>${pct(daily(s))}</small></span>`, "wrow " + (s === symbol ? "chosen" : ""), code(s) + " · " + datestr(last(s)?.d))).join("") || empty("Your list is empty", "Add companies to compare their prices.", ib("addWatch", "plus", "Add a stock"), "watch")}</div>
 <div class="watchBottom">${link("manage", "Manage watchlist")}</div></article>`;
}
function strength() {
  let t = tech(asset().bars).at(-1),
    v = t?.RSI;
  if (!finite(v)) return "";
  let parts = Array.from(
    { length: 42 },
    (_, i) =>
      `<path d="M10 80h11" transform="rotate(${((i + 0.5) * 180) / 42} 80 80)" stroke="${i / 42 < 0.3 ? "var(--red)" : i / 42 < 0.7 ? "var(--gold)" : "var(--green)"}" stroke-width="2.6" opacity="${i / 42 <= v / 100 ? 1 : 0.25}"/>`,
  ).join("");
  return `<article class="card">${head("Price momentum", ib("info:rsi", "info", "About RSI", "bare small"))}<div class="gauge">
 <svg viewBox="0 0 160 96" role="img" aria-label="RSI ${num(v, 1)}">${parts}<path transform="rotate(${1.8 * v} 80 80)" d="M7 80l20-5v10z" fill="var(--ink)" stroke="var(--panel)" stroke-width="1.4"/><text x="80" y="77" text-anchor="middle" font-size="26" font-weight="600" fill="var(--ink)">${num(v, 1)}</text></svg>
 <div><small>14-day RSI</small><b class="${v < 30 ? "red" : v > 70 ? "green" : "gold"}">${v < 30 ? "Below 30" : v > 70 ? "Above 70" : "Neutral"}</b></div></div>
 <div class="between rule small" style="margin-top:17px"><span>14-day ATR</span><b>${rs(t.atr)}</b></div></article>`;
}
function stockHeader() {
  const a = asset(),
    p = close(),
    ch = daily(),
    fav = session.watch.includes(symbol);
  return `<div class="stockhead"><div class="between"><div class="flex company grow">${logo(symbol)}<div class="grow"><h1 class="clip" title="${esc(a.name)}">${esc(a.name.replace(/ Limited$/, ""))}</h1>
 <div class="flex ticker"><span class="tag">${exchange(symbol)}</span><span>${esc(code(symbol))}</span><span>·</span><span class="clip">${esc(a.sector)}</span></div></div></div>
 <div class="flex stockactions">${ib("star:" + symbol, "star", fav ? "Remove from watchlist" : "Add to watchlist", "square " + (fav ? "star" : "")) + ib("alert:" + symbol, "bell", "Set a price alert", "square") + btn("compare", icon("compare") + "<span>Compare</span>", "soft", "Compare stocks")}</div></div>
 <div class="quoteRow"><div class="priceBox"><div class="amount"><span class="rupee">₹</span>${num(p)}</div>
 ${finite(ch) ? `<span class="move ${tone(ch)}">${icon(ch >= 0 ? "up" : "down", "micro")}${sign(ch)}${num(p - a.bars.at(-2).c)} (${sign(ch)}${percent(ch)})</span><span class="small">1D</span>` : ""}</div>
 ${btn("source", `<span class="dateStamp">${demo ? "Sample" : "Daily"} · ${datestr(last()?.d)}</span>` + icon("refresh", "micro"), "bare caption " + (loading ? "spin" : ""), "Data source and refresh")}</div></div>
 <div class="tabs">${tabs.map((t) => btn("tab:" + t, t, "tab " + (tab === t ? "active" : ""), "", tab === t ? 'aria-current="page"' : "")).join("")}</div>`;
}
function chartPanel() {
  const o = overlays.length;
  return `<div class="graphwrap">
 <div class="toolbar">${segment("range", Object.keys(windowSizes), zoom ? null : range)}
 <div class="flex chart-tools"><div class="segment switch">${ib("kind:area", "line", "Area chart", kind === "area" ? "active" : "") + ib("kind:candles", "candle", "Candlesticks", kind === "candles" ? "active" : "")}</div>
 ${btn("indicators", icon("indicator") + "<span>Indicators</span>", "sm " + (o > 1 ? "soft" : ""), "Chart indicators") + ib("replay", "play", "Replay this price history", "ghost") + ib("chartMore", "more", "Chart settings", "ghost chartMore") + ib("expand", "expand", "Toggle expanded chart")}</div></div>
 <div class="chart"><div id="legend" class="chartLegend"></div>
 <div id="graph" class="chartArea" tabindex="0" role="group" aria-label="Price history. Left and right arrows inspect daily bars. Drag across dates to zoom."></div></div>
 <div class="chartBottom" id="graphFoot"></div></div>`;
}
function keyStats() {
  const a = asset(),
    i = a.info,
    b = a.bars.slice(-252),
    q = last();
  const meter = (name, low, high) =>
    `<div><div class="between small"><span>${name}</span><b>${rs(q.c)}</b></div><div class="track"><i style="left:${clamp(((q.c - low) / (high - low || 1)) * 100, 0, 100)}%"></i></div><div class="between small"><span>${rs(low)}</span><span>${rs(high)}</span></div></div>`;
  return `<article class="card">${head("Key statistics", link("tab:Financials", "Financials"))}
 <div class="stats">${[
   ["Market cap", cap(i.marketCap)],
   ["P/E ratio", times(i.pe)],
   ["Return on equity", percent(i.roe)],
   ["Dividend yield", percent(i.yield)],
   ["Price / book", times(i.pb)],
   ["Operating margin", percent(i.margin)],
   ["Debt / equity", times(i.de)],
   ["ROCE", percent(roce())],
 ]
   .map((v) => stat(...v))
   .join("")}</div>
 ${b.every((r) => finite(r.h) && finite(r.l)) ? `<div class="range rule">${meter("Day range", q.l, q.h)}${meter(b.length >= 240 ? "52-week range" : "Available range", Math.min(...b.map((r) => r.l)), Math.max(...b.map((r) => r.h)))}</div>` : ""}</article>
 <article class="card">${head("Price returns", link("tab:Risk", "Risk analysis"))}<div class="stats">${[21, 126, 252, 756].map((n, i) => stat(["1 month", "6 months", "1 year", "3 years"][i], pct(pctRange(symbol, n)))).join("")}</div></article>
 ${qualityPanel()}`;
}
function workspace() {
  const sub = { Financials: financials, Peers: peers, Valuation: valuation, Risk: risk, News: news };
  return `<div class="workspace"><section class="layout"><div class="card flush">${stockHeader()}${tab === "Overview" ? chartPanel() : ""}</div>${tab === "Overview" ? keyStats() : sub[tab]()}</section>
 <aside class="side">${watch()}${strength()}<article class="card stack">${head("Research log", ib("note", "plus", "Add or edit note", "sm"))}<p class="small clip">${esc(session.notes[symbol] || "No saved notes on " + code(symbol) + ".")}</p>${link("go:research", "Open research")}</article></aside></div>`;
}
function render(animate = false) {
  header();
  $("#main").innerHTML =
    page === "terminal"
      ? workspace()
      : page === "screen"
        ? screener()
        : page === "portfolio"
          ? portfolio()
          : researchView();
  if (animate && !root.classList.contains("noanim"))
    $("#main").animate(
      [
        { opacity: 0.3, transform: "translateY(4px)" },
        { opacity: 1, transform: "none" },
      ],
      { duration: 195, easing: "ease-out" },
    );
  if ($("#graph")) paint();
  if ($("#dcf")) updateDCF();
  if ($("#resultsTable")) screenTable();
  if ($(".tabs .active")) $(".tabs").scrollLeft = Math.max(0, $(".tabs .active").offsetLeft - 160);
}

// The SVG chart scales in CSS pixels. Indicators always use the entire history
// before cropping so a zoom never changes the value at a given date.
function chartBars() {
  let a = tech(asset().bars);
  return zoom ? a.slice(zoom[0], zoom[1] + 1) : a.slice(-windowSizes[range] - 1);
}
let hoverIndex = null,
  resizeTimer;
function paint(animate = true) {
  const box = $("#graph");
  if (!box) return;
  let a = chartBars(),
    n = a.length;
  if (!n) {
    box.innerHTML = empty("Missing history", "Refresh the feed or choose another stock.");
    return;
  }
  let w = box.clientWidth,
    h = box.clientHeight,
    mobile = w < 530,
    vol = overlays.includes("Volume"),
    osc = overlays.includes("RSI"),
    candles = kind === "candles" && !benchmark && a.every((r) => [r.o, r.h, r.l].every(finite));
  if (w < 20) return;
  const right = mobile ? 61 : 78,
    x0 = mobile ? 3 : 8,
    x1 = w - right - 16,
    step = (x1 - x0) / Math.max(1, n - 1),
    x = (i) => (n === 1 ? (x1 + x0) / 2 : x0 + step * i);
  const bottom = h - 31,
    top = 18,
    rsiHeight = osc ? Math.min(86, h * 0.23) : 0,
    volHeight = vol ? Math.max(33, h * 0.15) : 0,
    priceH = bottom - top - rsiHeight - volHeight - 6;
  const cmp = benchmark ? new Map(asset(benchmark).bars.map((b) => [b.d, b.c])) : null;
  const base = cmp ? a.find((b) => cmp.has(b.d)) : null;
  if (base) a = a.slice(a.indexOf(base));
  n = a.length;
  let performance = !!base,
    trans = (v) => (performance ? ret(v, base.c) : v);
  const ma = indicatorNames.slice(1, 4).filter((k) => overlays.includes(k) && !performance);
  let series = [{ name: code(symbol), v: a.map((r) => trans(r.c)), color: "var(--purple)" }];
  if (performance)
    series.push({
      name: code(benchmark),
      v: a.map((b) => ret(cmp.get(b.d), cmp.get(base.d))),
      color: "var(--sky)",
    });
  ma.forEach((key, i) => series.push({ name: key, v: a.map((b) => b[key]), color: palette[i + 1] }));
  let vals = series.flatMap((s) => s.v).filter(finite);
  if (candles) vals.push(...a.flatMap((r) => [r.l, r.h]));
  let hi = Math.max(...vals),
    lo = Math.min(...vals),
    span = hi - lo || Math.max(1, Math.abs(hi) * 0.02);
  if (hi === lo) {
    hi += span / 2;
    lo -= span / 2;
  }
  hi += span * 0.065;
  lo -= span * 0.055;
  const y = (v) => top + (priceH * (hi - v)) / (hi - lo),
    vy = bottom - rsiHeight,
    ry = (v) => bottom - ((rsiHeight - 12) * v) / 100;
  const vm = Math.max(...a.map((b) => b.v || 0), 1);
  const label = (v, f = false) => (performance ? percent(v, f ? 2 : 1) : num(v, f || span < 6 ? 2 : 0));
  let defs = `<defs><linearGradient id="glow" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#9256ff" stop-opacity=".43"/><stop offset=".55" stop-color="#8856ff" stop-opacity=".18"/><stop offset="1" stop-color="#814dff" stop-opacity=".015"/></linearGradient><linearGradient id="stroke"><stop stop-color="#9064ff"/><stop offset=".55" stop-color="#a974ff"/><stop offset="1" stop-color="#bc9bff"/></linearGradient></defs>`;
  const grid = (yy, dash = "3 4") =>
    `<path d="M0 ${yy}H${w - right + 5}" stroke="var(--line)" stroke-dasharray="${dash}" stroke-width=".8"/>`;
  let g = "",
    e = "",
    px = series[0].v.at(-1),
    py = y(px),
    hours = mobile ? 4 : 5;
  let rough = (hi - lo) / hours,
    unit = 10 ** Math.floor(Math.log10(rough)),
    tick = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 10].find((v) => v * unit >= rough * 0.88) * unit;
  for (let i = Math.ceil(lo / tick); i <= Math.floor(hi / tick); i++) {
    let v = i * tick,
      yy = y(v);
    g += grid(yy);
    if (Math.abs(yy - py) > 18)
      g += `<text x="${w - 5}" y="${yy + 4}" text-anchor="end">${label(v)}</text>`;
  }
  let count = Math.min(n, Math.max(2, Math.min(9, Math.floor((x1 - x0) / (mobile ? 64 : 86)) + 1)));
  for (let i = 0; i < count; i++) {
    let index = Math.round(((n - 1) * i) / Math.max(count - 1, 1)),
      d = a[index].d,
      t = new Date(d + "T00:00:00Z"),
      month = t.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" });
    let text = n < 112 ? datestr(d, false) : month + " ’" + d.slice(2, 4);
    g += `<text x="${x(index)}" y="${h - 6}" text-anchor="${i ? "middle" : "start"}">${text}</text>`;
    if (i && i < count - 1)
      g += `<path d="M${x(index)} ${top}V${bottom}" stroke="var(--edge)" stroke-dasharray="3 6"/>`;
  }
  if (vol)
    e += a
      .map((b, i) => {
        let hh = ((b.v || 0) / vm) * volHeight;
        return `<rect x="${x(i) - step * 0.32}" y="${vy - hh}" width="${Math.max(0.45, step * 0.64)}" height="${hh}" rx=".48" fill="${candles ? (b.c >= b.o ? "var(--green)" : "var(--red)") : "var(--purple)"}" opacity="${b.c >= b.o ? 0.43 : 0.23}"/>`;
      })
      .join("");
  if (osc) {
    e +=
      grid(ry(30)) +
      grid(ry(70)) +
      `<text x="${w - 4}" y="${ry(50) + 4}" text-anchor="end">RSI 14</text><path d="${path(a.map((b, i) => (finite(b.RSI) ? [x(i), ry(b.RSI)] : null)))}" fill="none" stroke="var(--gold)" stroke-width="1.4"/>`;
  }
  let anim = animate ? 'class="draw" pathLength="1"' : "";
  if (candles) {
    let bw = clamp(step * 0.63, 0.6, 16);
    e += a
      .map((r, i) => {
        let c = r.c >= r.o ? "var(--green)" : "var(--red)";
        return `<path d="M${x(i)} ${y(r.h)}V${y(r.l)}" stroke="${c}" stroke-width=".95"/><rect x="${x(i) - bw / 2}" y="${y(Math.max(r.c, r.o))}" width="${bw}" height="${Math.max(1, Math.abs(y(r.c) - y(r.o)))}" fill="${c}" rx=".6"/>`;
      })
      .join("");
  }
  series.forEach((s, j) => {
    if (!j && candles) return;
    let d = path(s.v.map((v, i) => (finite(v) ? [x(i), y(v)] : null)));
    if (!j && !performance && n > 1) e += `<path d="${d}L${x1} ${vy}H${x0}Z" fill="url(#glow)"/>`;
    e += `<path d="${d}" stroke="${!j ? "var(--strong)" : s.color}" stroke-width="${j ? 1.6 : 5}" opacity="${j ? 0 : 0.1}" fill="none"/><path d="${d}" stroke="${!j && !root.classList.contains("light") ? "url(#stroke)" : s.color}" stroke-width="${j ? 1.65 : 2.45}" stroke-linejoin="round" stroke-linecap="round" fill="none" ${anim}/>`;
  });
  e += `<path d="M0 ${py}H${w - right + 8}" stroke="var(--purple)" opacity=".56" stroke-dasharray="4 4"/>
 <circle cx="${x(n - 1)}" cy="${py}" r="10" fill="var(--purple)" class="pulse"/><circle cx="${x(n - 1)}" cy="${py}" r="4.4" fill="#c9b1ff" stroke="#9164ff" stroke-width="2"/>
 <rect x="${w - right + 3}" y="${py - 12}" rx="5" width="${right - 2}" height="24" fill="#885bef"/>
 <text class="priceLabel" x="${w - right / 2 + 2}" y="${py + 4}" text-anchor="middle">${label(px, true)}</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true">${defs + g + e}<g id="cursor"></g></svg><div class="hovercard" id="quoteTip" aria-live="polite" hidden></div>`;
  $("#legend").innerHTML =
    (performance ? series : series.slice(1))
      .map(
        (s) =>
          `<span class="flex"><i class="mark" style="--color:${s.color}"></i>${esc(s.name)} ${performance ? pct(s.v.at(-1)) : ""}</span>`,
      )
      .join("") +
    (benchmark
      ? btn(
          "removeCompare",
          icon("close") + (performance ? "End comparison" : "No shared dates · Remove"),
          "link",
        )
      : "") +
    (kind === "candles" && !candles && !benchmark ? "OHLC incomplete · showing closes" : "");
  $("#graphFoot").innerHTML =
    `<div class="flex"><span>${zoom ? "Selection" : range} return</span><b>${pct(ret(a.at(-1).c, n > 1 ? a[0].c : null))}</b>${zoom ? btn("resetZoom", "Reset zoom", "link") : ""}</div>
 <div class="flex volume"><span class="mark" style="--color:var(--purple)"></span>Volume <b>${compact(a.at(-1).v)}</b></div>
 <div class="flex dates">${datestr(a[0].d)} – ${datestr(a.at(-1).d)}</div>`;
  let prev = null,
    drag = null;
  hoverIndex = n - 1;
  function point(i) {
    i = clamp(i, 0, n - 1);
    hoverIndex = i;
    const xPos = x(i),
      yPos = y(series[0].v[i]),
      b = a[i],
      t = $("#quoteTip");
    if (prev === i && drag == null) return;
    prev = i;
    $("#cursor").innerHTML =
      (drag != null
        ? `<rect x="${x(Math.min(i, drag))}" y="0" width="${Math.abs(x(i) - x(drag))}" height="${bottom}" fill="var(--purple)" opacity=".12"/>`
        : "") +
      `<path d="M${xPos} 0V${bottom}M0 ${yPos}H${w - right}" stroke="var(--mute)" opacity=".7" stroke-dasharray="3 4"/><circle cx="${xPos}" cy="${yPos}" r="4.7" stroke="var(--panel)" stroke-width="2" fill="var(--purple)"/>`;
    let more = candles
      ? [
          ["Open", rs(b.o)],
          ["High", rs(b.h)],
          ["Low", rs(b.l)],
        ]
      : [];
    if (vol) more.push(["Volume", compact(b.v)]);
    if (osc) more.push(["RSI", num(b.RSI, 1)]);
    for (let s of series.slice(1)) more.push([s.name, performance ? percent(s.v[i]) : rs(s.v[i])]);
    t.hidden = false;
    t.innerHTML =
      `<small>${datestr(b.d)}</small><b>${rs(b.c)} ${performance ? pct(series[0].v[i]) : ""}</b>` +
      more
        .map(([k, v]) => `<div class="between"><span>${esc(k)}</span><span>${esc(v)}</span></div>`)
        .join("");
    t.style.left =
      clamp(xPos + t.offsetWidth + 20 > w ? xPos - t.offsetWidth - 14 : xPos + 14, 0, w - t.offsetWidth) +
      "px";
    t.style.top = clamp(yPos - t.offsetHeight - 8, 0, bottom - t.offsetHeight) + "px";
  }
  function clear() {
    prev = null;
    drag = null;
    $("#cursor").innerHTML = "";
    $("#quoteTip").hidden = true;
  }
  const idx = (e) =>
    clamp(Math.round((e.clientX - box.getBoundingClientRect().left - x0) / step), 0, n - 1);
  box.onpointermove = (e) => point(idx(e));
  box.onpointerleave = () => {
    if (drag === null) clear();
  };
  box.onpointerdown = (e) => {
    if (e.button !== 0) return;
    drag = idx(e);
    box.setPointerCapture(e.pointerId);
    point(drag);
  };
  box.onpointercancel = clear;
  box.onpointerup = (e) => {
    let j = idx(e);
    if (drag !== null && Math.abs(j - drag) >= 4) {
      let start = asset().bars.findIndex((b) => b.d === a[0].d);
      zoom = [start + Math.min(drag, j), start + Math.max(drag, j)];
      paint(false);
      return;
    }
    drag = null;
    prev = null;
    point(j);
  };
  box.ondblclick = () => {
    zoom = null;
    paint();
  };
  box.onkeydown = (e) => {
    if (e.key === "Escape") {
      clear();
      return;
    }
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
      e.preventDefault();
      point(
        e.key === "Home" ? 0 : e.key === "End" ? n - 1 : hoverIndex + (e.key === "ArrowLeft" ? -1 : 1),
      );
    }
  };
}
let oldChartWidth = 0;
new ResizeObserver((entries) => {
  const width = entries[0].contentRect.width;
  if (oldChartWidth && oldChartWidth !== width) {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => paint(false), 70);
  }
  oldChartWidth = width;
}).observe($("#main"));
function indicators() {
  show(
    "Chart indicators",
    indicatorNames
      .map(
        (k, i) =>
          `<label class="check"><input type="checkbox" name="overlay" value="${k}" ${overlays.includes(k) ? "checked" : ""}><span><b>${k}</b><br><small>${["Daily traded volume", "20-session exponential average", "50-session simple average", "200-session simple average", "14-session relative strength index"][i]}</small></span></label>`,
      )
      .join("") +
      `<p class="small">Averages use all available history before the visible range. Price overlays pause while comparing percentage returns.</p>`,
    done("setIndicators", "Apply"),
  );
}

// Historical playback is a separate, explicitly dated view. It never updates
// the terminal price, watch alerts, or holding valuations.
let replayFrame = 0,
  replayData = [];
function stopReplay() {
  cancelAnimationFrame(replayFrame);
  replayFrame = 0;
  const btn = $("#playButton");
  if (btn) btn.innerHTML = icon("play") + "Play";
}
function beginReplay() {
  stopReplay();
  replayData = chartBars();
  const a = replayData;
  if (a.length < 2) return toast("At least two sessions are required.");
  const lo = Math.min(...a.map((b) => b.c)),
    hi = Math.max(...a.map((b) => b.c)),
    vmax = Math.max(...a.map((b) => b.v), 1);
  let peak = a[0].c;
  a.forEach((b, i) => {
    b.x = 6 + (686 * i) / (a.length - 1);
    b.y = 166 - ((b.c - lo) / (hi - lo || 1)) * 148;
    peak = Math.max(peak, b.c);
    b.dd = ret(b.c, peak);
  });
  const d = path(a.map((b) => [b.x, b.y]));
  const volume = a.map((b) => `M${b.x} 206v-${((b.v || 0) * 31) / vmax}`).join("");
  show(
    "Historical replay",
    `<div class="between"><div class="flex">${logo(symbol)}<div><h3>${esc(code(symbol))}</h3><small id="replayDate"></small></div></div>
 <div style="text-align:right"><h2 id="replayPrice"></h2><span class="small" id="replayChange"></span></div></div>
 <svg viewBox="0 0 700 211" class="graphic replayGraphic" aria-label="Closing prices and volume">
 <defs><clipPath id="visiblePath"><rect id="wipe" width="0" height="211"/></clipPath>
 <linearGradient id="replayFill" x2="0" y2="1"><stop stop-color="#8d57ff" stop-opacity=".43"/><stop offset="1" stop-color="#8d57ff" stop-opacity=".02"/></linearGradient></defs>
 <path d="M5 18h689 M5 66h689M5 116h689M5 166h689" stroke="var(--line)" stroke-dasharray="3 4"/>
 <g clip-path="url(#visiblePath)"><path d="${d}V206H6Z" fill="url(#replayFill)"/><path d="${d}" fill="none" stroke="var(--purple)" stroke-linejoin="round" stroke-width="2.6"/><path d="${volume}" fill="none" stroke="var(--purple)" opacity=".39" stroke-width="${clamp(480 / a.length, 0.5, 12)}"/></g>
 <g id="replayCursor"><path d="M0 -220V220" stroke="var(--purple)" opacity=".35" stroke-dasharray="4 6"/><circle r="10" fill="var(--purple)" opacity=".3"/><circle r="5" fill="var(--purple)" stroke="var(--ink)" stroke-width="1.5"/></g>
 </svg>
 <label class="field"><input id="scrub" type="range" aria-label="Replay session" min="0" max="${a.length - 1}" step="1" value="0"><span class="between small"><span>${datestr(a[0].d)}</span><span id="position"></span><span>${datestr(a.at(-1).d)}</span></span></label>
 <div class="between wrap"><div class="cluster">${ib("prevFrame", "prev", "Previous session") + btn("play", icon("play") + "Play", "primary", "", 'id="playButton"') + ib("nextFrame", "next", "Next session")}</div>${select("speed", ["0.5×", "1×", "2×", "4×"], "1×", "Playback speed")}</div>
 <div class="replayStats inset">${["Period return", "Drawdown", "Volume"].map((l, j) => stat(l, `<b id="playStat${j}"></b>`)).join("")}</div>
 <p class="small">${demo ? "Demo data. " : ""}Historical closing prices only. The vertical scale spans the full selected window. Replay has no effect on holdings or alerts.</p>`,
    "",
    true,
  );
  replayShow(0);
  if (!root.classList.contains("noanim")) playReplay();
}
function replayShow(i) {
  let a = replayData,
    r = a[clamp(i, 0, a.length - 1)];
  if (!r || !$("#scrub")) return;
  i = clamp(i, 0, a.length - 1);
  $("#scrub").value = i;
  $("#replayDate").textContent = datestr(r.d);
  $("#replayPrice").textContent = rs(r.c);
  $("#replayChange").innerHTML = i ? pct(ret(r.c, a[i - 1].c)) + " · 1D" : "First session";
  $("#position").textContent = i + 1 + " / " + a.length;
  $("#wipe").setAttribute("width", r.x + 1);
  $("#replayCursor").setAttribute("transform", "translate(" + r.x + " " + r.y + ")");
  $("#playStat0").innerHTML = pct(ret(r.c, a[0].c));
  $("#playStat1").textContent = percent(r.dd);
  $("#playStat2").textContent = compact(r.v);
}
function playReplay() {
  if (replayFrame) {
    stopReplay();
    return;
  }
  let index = +$("#scrub").value,
    then = performance.now();
  if (index >= replayData.length - 1) {
    index = 0;
    replayShow(index);
  }
  $("#playButton").innerHTML = icon("pause") + "Pause";
  function tick(t) {
    if (!dialog.open || !$("#scrub")) {
      stopReplay();
      return;
    }
    let before = Math.floor(index);
    index += (Math.min(180, t - then) * parseFloat($("#speed").value) * replayData.length) / 15000;
    then = t;
    if (Math.floor(index) > before) replayShow(Math.floor(index));
    if (index >= replayData.length - 1) {
      stopReplay();
      return;
    }
    replayFrame = requestAnimationFrame(tick);
  }
  replayFrame = requestAnimationFrame(tick);
}
dialog.addEventListener("close", stopReplay);

// Fundamentals and period-aligned financial statements.
const statementFields = {
  Income: {
    rev: "Revenue",
    cost: "Cost of revenue",
    gp: "Gross profit",
    ebit: "EBIT / operating income",
    interest: "Interest expense",
    dep: "Depreciation & amortisation",
    pre: "Pretax income",
    tax: "Tax",
    ni: "Net income",
    eps: "EPS (₹)",
  },
  Balance: {
    cash: "Cash & equivalents",
    ca: "Current assets",
    ppe: "Net plant & equipment",
    assets: "Total assets",
    cl: "Current liabilities",
    lt: "Long-term debt",
    debt: "Total debt",
    liab: "Total liabilities",
    equity: "Shareholders’ equity",
  },
  "Cash flow": {
    ocf: "Operating cash flow",
    icf: "Investing cash flow",
    fin: "Financing cash flow",
    capex: "Capital expenditure",
    fcf: "Free cash flow",
    change: "Change in cash",
  },
};
const statementTabs = ["Income", "Quarterly", "Balance", "Cash flow", "F-score"];
function qualityPanel() {
  let i = asset().info,
    ro = roce();
  const signals = [
    [i.roe, (v) => v >= 16 || v < 8, (v) => v >= 16, "Return on equity", percent(i.roe)],
    [i.de, (v) => v < 0.15 || v > 1.3, (v) => v < 0.15, "Debt / equity", times(i.de)],
    [i.fcf, () => true, (v) => v > 0, "Free cash flow", cr(i.fcf)],
    [ro, (v) => v >= 18 || v < 8, (v) => v >= 18, "Return on capital employed", percent(ro)],
    [i.pe, (v) => v > 55, () => false, "Trailing P/E", times(i.pe)],
  ].filter(([v, show]) => finite(v) && show(v));
  return `<article class="card">${head("Business quality", btn("score", "F-score · " + score() + icon("next"), "sm"), "quality")}
 <div class="stack">${signals.map(([v, _, ok, name, value]) => `<div class="between"><span class="flex small"><i class="dot ${ok(v) ? "green" : "gold"}"></i>${name}</span><b>${value}</b></div>`).join("") || '<p class="small">No threshold checks available for this security.</p>'}
 <p class="small rule">These checks use simple thresholds. Review the underlying statements and compare within the same industry.</p></div></article>`;
}
function sheet() {
  let quarterly = statement === "Quarterly",
    book = quarterly ? asset().q : asset().book,
    fields = statementFields[quarterly ? "Income" : statement],
    dates = Object.keys(book)
      .filter((d) => Object.keys(fields).some((k) => finite(book[d][k])))
      .sort()
      .slice(-5);
  let rows = Object.entries(fields).map(([k, label]) => [
    label,
    ...dates.map((d) => (finite(book[d][k]) ? round(book[d][k] / (k === "eps" ? 1 : 1e7)) : null)),
  ]);
  return { dates, rows };
}
function miniBars(dates, row) {
  let [key, ...a] = row,
    hi = Math.max(...a.map((x) => Math.abs(x || 0)), 1),
    lo = a.some((v) => v < 0);
  return `<div class="inset"><div class="between"><h3>${key}</h3>${a.length > 1 ? pct(ret(a.at(-1), a.at(-2)), 1) : ""}</div>
 <div class="minibars">${a.map((v, i) => `<div><small>${finite(v) ? compact(v) : "—"}</small><i style="height:${(100 * Math.abs(v || 0)) / hi}px;--c:${v < 0 ? "var(--red)" : i === a.length - 1 ? "var(--purple)" : "color-mix(in srgb,var(--strong) 51%,var(--panel))"}"></i><small>${statement === "Quarterly" ? datestr(dates[i], false).slice(3) : dates[i].slice(0, 4)}</small></div>`).join("")}</div>${lo ? "<small>Red bars show negative amounts by magnitude.</small>" : ""}</div>`;
}
function financials() {
  let top = `<article class="card stack"><div class="between wrap">${segment("statement", statementTabs, statement, "switch")}${ib("exportStatement", "save", "Export statement CSV", "sm")}</div>`;
  if (statement === "F-score") {
    let a = checks(),
      end = Object.keys(asset().book).sort().at(-1);
    return (
      top +
      `<div class="between wrap"><h2>Piotroski F-score · ${score()}</h2>${ib("info:quality", "info", "About the score", "ghost")}</div>
  <small>${end ? "Period ending " + datestr(end) + " · " : ""}${a.filter((x) => x[1] === null).length} of 9 checks unavailable</small>
  ${table(
    ["Criterion", "Result"],
    a.map(([label, v]) => [
      label,
      v === null
        ? "Unavailable"
        : `<span class="tag ${v ? "green" : "red"}">${v ? "Pass" : "Fail"}</span>`,
    ]),
  )}</article>`
    );
  }
  let { dates, rows } = sheet(),
    indices = statement === "Balance" ? [3, 6] : statement === "Cash flow" ? [0, 4] : [0, 8];
  if (!dates.length)
    return (
      top +
      empty(
        "Statement unavailable",
        asset().foreignStatements
          ? "The provider reports in another currency. INR statements have been withheld."
          : "No reported periods are available for this statement.",
        link("refresh", "Refresh data"),
      ) +
      "</article>"
    );
  return (
    top +
    `<div class="between wrap"><h2>${statement} · ₹ crore</h2><small>${statement === "Quarterly" ? "Quarter-on-quarter" : "Year-on-year"} change</small></div>
 <div class="two">${indices.map((i) => miniBars(dates, rows[i])).join("")}</div>
 ${table(
   ["Line item", ...dates.map((d) => datestr(d)), statement === "Quarterly" ? "QoQ" : "YoY"],
   rows.map(([l, ...v]) => [l, ...v.map((x) => num(x, 2)), pct(ret(v.at(-1), v.at(-2)), 1)]),
 )}
 <p class="small">EPS is in rupees per share. Growth is omitted for a missing or non-positive base. Provider coverage varies by company.</p></article>`
  );
}
function exportStatement() {
  if (statement === "F-score") {
    csv(code(symbol) + "-quality", [
      ["Check", "Result"],
      ...checks().map(([k, v]) => [k, v === null ? "Unavailable" : v ? "Pass" : "Fail"]),
    ]);
    return;
  }
  let { dates, rows } = sheet();
  if (!dates.length) return toast("No statement data to export.");
  csv(code(symbol) + "-" + statement, [["₹ crore except EPS", ...dates], ...rows]);
}
const compareCols = ["Company", "Price", "1D", "P/E", "P/B", "ROE", "Op. margin", "Market cap"];
function stockCols(s) {
  let a = asset(s),
    i = a.info;
  return [
    s,
    close(s),
    daily(s),
    i.pe,
    i.pb,
    i.roe,
    i.margin,
    finite(i.marketCap) ? i.marketCap / 1e7 : null,
  ];
}
function stockLabel(s) {
  return btn(
    "open:" + s,
    logo(s) +
      `<span style="text-align:left">${esc(code(s))}<small class="clip" style="max-width:150px">${esc(candidateName(s))}</small></span>`,
    "bare",
    candidateName(s),
  );
}
function comparable(a, sorting = false) {
  return table(
    compareCols.map((l) =>
      sorting ? btn("sort:" + l, l + (screenSort === l ? (ascending ? " ↑" : " ↓") : ""), "bare") : l,
    ),
    a.map((s) => {
      let [_, v, c, pe, pb, roe, margin, m] = stockCols(s);
      return [
        stockLabel(s),
        rs(v),
        pct(c),
        times(pe),
        times(pb),
        percent(roe),
        percent(margin),
        cap(asset(s).info.marketCap),
      ];
    }),
  );
}
const peerSet = () => [
  symbol,
  ...(compareList ||
    session.groups[symbol] ||
    peerMap[symbol]?.slice(0, 3) ||
    core.filter((s) => s !== symbol).slice(0, 3)),
];
function peerDialog() {
  let a = peerSet().slice(1);
  show(
    "Choose up to seven peers",
    `<input type="search" id="peerSearch" aria-label="Find companies" placeholder="Filter by company or ticker"><div class="results">${[
      ...new Set([...a, ...allSymbols()]),
    ]
      .filter((s) => s !== symbol)
      .map(
        (s) =>
          `<label class="check option" data-peer="${esc((s + " " + candidateName(s)).toLowerCase())}"><input type="checkbox" name="peer" value="${esc(s)}" ${a.includes(s) ? "checked" : ""}>${logo(s)}<span class="clip">${esc(code(s))} · ${esc(candidateName(s))}</span></label>`,
      )
      .join("")}</div>`,
    done("setPeers", "Compare"),
  );
}
function peers() {
  let a = peerSet();
  let charted = a
      .map((s) => ({ s, p: pctRange(s, 21) }))
      .filter((o) => finite(o.p))
      .sort((a, b) => b.p - a.p),
    largest = Math.max(...charted.map((o) => Math.abs(o.p)), 0.01);
  return `<article class="card stack"><div class="between wrap"><h2>Peer comparison</h2><div class="flex">${btn("peerDialog", icon("screen") + "Choose peers", "sm") + ib("peerCSV", "save", "Export peer data", "sm")}</div></div>
 ${!demo && a.some((s) => !finite(asset(s).info.pe)) ? `<div class="between wrap notice"><span>Missing fields are shown as dashes.</span>${btn("loadPeers", "Fetch peer data", "sm soft")}</div>` : ""}
 ${comparable(a)}<div class="rule between"><h3>21-session price return</h3><small>${charted.length} of ${a.length} available</small></div>
 ${charted.map((o) => `<div class="flex"><span style="width:100px" class="clip">${esc(code(o.s))}</span><div class="grow track"><i style="background:var(--${tone(o.p)});width:${(Math.abs(o.p) / largest) * 50}%;margin-left:${o.p < 0 ? 50 - (Math.abs(o.p) / largest) * 50 : 50}%"></i></div><span style="width:74px;text-align:right">${pct(o.p)}</span></div>`).join("")}
 <p class="small">Peers are editable. Different industries, accounting periods and capital structures can make multiples hard to compare.</p></article>`;
}
function screener() {
  return (
    title(
      "Stock screener",
      "Filter the 20-company NSE universe by earnings, profitability and size.",
      `<div class="flex">${!demo ? btn("fetchScreen", icon("refresh") + "Load universe", "primary") : ""}${btn("screenCSV", icon("save") + "Export CSV")}</div>`,
    ) +
    `<div class="layout">
 <article class="card stack"><div class="between"><h2>Screening rules</h2>${btn("screenReset", "Reset", "link")}</div><div class="three">
 ${["Maximum P/E", "Minimum ROE (%)", "Minimum market cap (₹ Cr)"].map((name, i) => `<label class="field">${name}<input type="number" min="${i === 1 ? -100 : 0}" step="${i === 2 ? 1000 : 1}" value="${screenFilters[i]}" id="filter${i}"></label>`).join("")}</div></article>
 <article class="card" id="resultsTable"></article></div>`
  );
}
function universeData() {
  let a = core.filter((s) => [3, 5, 7].every((i) => finite(stockCols(s)[i])));
  let found = a.filter((s) => {
    let [, , , pe, , roe, , cap] = stockCols(s);
    return pe > 0 && pe <= screenFilters[0] && roe >= screenFilters[1] && cap >= screenFilters[2];
  });
  let index = compareCols.indexOf(screenSort);
  found.sort((a, b) => {
    let x = stockCols(a)[index],
      y = stockCols(b)[index];
    return (ascending ? 1 : -1) * (index ? (x ?? 0) - (y ?? 0) : x.localeCompare(y));
  });
  return { a, found };
}
function screenTable() {
  let { a, found } = universeData();
  $("#resultsTable").innerHTML =
    head(
      found.length + " matches",
      `<div class="flex wrap"><small>${a.length} of ${core.length} with complete filter data</small>${segment("screenView", ["Table", "Market map"], screenView, "switch")}</div>`,
    ) +
    (found.length
      ? screenView === "Market map"
        ? marketMap(found)
        : comparable(found, true)
      : empty(
          a.length ? "No matches" : "Load market data",
          a.length
            ? "Widen your screening rules to see more companies."
            : "Fetch the universe to check all 20 symbols.",
          a.length ? btn("screenReset", "Reset rules") : btn("fetchScreen", "Load universe", "primary"),
        )) +
    `<p class="small rule">Only positive P/E values and companies with all three filter inputs are included. Select a table heading to sort.</p>`;
}
function dcf(i, g, w, t) {
  if (
    ![i.fcf, i.cash, i.debt, i.shares, g, w, t].every(finite) ||
    i.fcf <= 0 ||
    i.shares <= 0 ||
    w <= t ||
    w <= 0
  )
    return null;
  let ratio = (100 + g) / (100 + w),
    pv = 0;
  for (let year = 1; year <= 5; year++) pv += i.fcf * ratio ** year;
  let terminal = (i.fcf * ratio ** 5 * (100 + t)) / (w - t);
  return (pv + terminal + i.cash - i.debt) / i.shares;
}
const assumptions = () => session.assumptions[symbol] || [10, 12, 4];
function valuation() {
  let i = asset().info;
  return `<article class="card stack"><div class="between wrap"><h2>Discounted cash flow</h2>${btn("dcfReset", "Reset inputs", "link")}</div>
 <div class="three">${[
   ["Free cash flow", cr(i.fcf)],
   ["Cash", cr(i.cash)],
   ["Debt", cr(i.debt)],
 ]
   .map((a) => stat(...a))
   .join("")}</div>
 <div class="three rule">${["5-year FCF growth", "Discount rate", "Terminal growth"].map((label, j) => `<label class="field"><span class="between">${label}<b id="assume${j}" class="purple">${assumptions()[j]}%</b></span><input id="dcf${j}" type="range" min="${[-10, 5, 0][j]}" max="${[35, 25, 9][j]}" step=".5" value="${assumptions()[j]}"></label>`).join("")}</div>
 <div id="dcf" class="stack"></div><p class="small">Illustrative scenario for non-financial businesses. The model treats reported free cash flow as a proxy for firm cash flow, discounts five annual flows plus a perpetuity, then adds cash, subtracts debt and divides by shares outstanding. This proxy can be unsuitable for banks and lenders.</p></article>`;
}
function updateDCF() {
  const [g, w, t] = assumptions(),
    i = asset().info,
    v = dcf(i, g, w, t),
    p = close(),
    grid = [-2, -1, 0, 1, 2];
  $("#dcf").innerHTML = !finite(v)
    ? empty(
        "Scenario unavailable",
        w <= t
          ? "Set the discount rate above terminal growth."
          : "Needs positive free cash flow, shares outstanding and reported cash and debt. No missing values are assumed to be zero.",
      )
    : `<div class="inset three">${stat("Value per share", rs(v)) + stat("Last price", rs(p)) + stat("Difference", pct(ret(v, p)))}</div>
 <h3>Sensitivity · ₹ per share</h3><p class="small">Discount rate down the rows, terminal growth across the columns. Select any valid cell to apply its rates.</p>
 ${table(
   ["Rate", ...grid.map((x) => percent(t + x * 0.5, 1))],
   grid.map((y) => [
     percent(w + y, 1),
     ...grid.map((x) => {
       let val = dcf(i, g, w + y, t + x * 0.5);
       if (!finite(val)) return "—";
       let disabled = w + y < 5 || w + y > 25 || t + x * 0.5 < 0 || t + x * 0.5 > 9;
       return btn(
         "cell:" + (w + y) + ":" + (t + x * 0.5),
         num(val, 0),
         "sm full",
         num(w + y, 1) + "% / " + num(t + x * 0.5, 1) + "%",
         `style="background:color-mix(in srgb,var(--${tone(val - p)}) ${clamp(6 + Math.abs(ret(val, p)) * 0.38, 7, 46)}%,var(--panel));border-color:${!x && !y ? "var(--purple)" : "transparent"}" ${disabled ? "disabled" : ""}`,
       );
     }),
   ]),
   "heat",
 )}<small>Shares outstanding · ${num(i.shares, 0)}. Cells beyond the input range are read-only. Values above and below the last price are shaded green and red.</small>`;
}
function curveChart(series, labels, percentAxis = false, prefix = "₹") {
  let all = series.flatMap((o) => o.v),
    min = Math.min(...all),
    max = Math.max(...all),
    scale = max - min || 1;
  let x = (i) => 10 + (i * 540) / Math.max(1, series[0].v.length - 1),
    y = (v) => 12 + ((max - v) / scale) * 166;
  let paths = series.map((s) => path(s.v.map((v, i) => [x(i), y(v)])));
  return `<svg class="graphic" viewBox="0 0 640 212" role="img" aria-label="${esc(labels.join(" to "))}">
 ${[0, 0.5, 1].map((v) => `<path d="M10 ${12 + 166 * v}h540" stroke="var(--line)" stroke-dasharray="3 5"/><text x="630" y="${16 + 166 * v}" text-anchor="end">${percentAxis ? percent(max - v * scale, 1) : prefix + num(max - v * scale, 0)}</text>`).join("")}
 ${series.length === 3 ? `<path d="${paths[0] + path(series[2].v.map((v, i) => [x(i), y(v)]).reverse(), true)}Z" fill="var(--purple)" opacity=".13"/>` : `<path d="${paths[0]} V12H10Z" fill="var(--red)" opacity=".13"/>`}
 ${paths.map((d, i) => `<path d="${d}" fill="none" class="draw" pathLength="1" stroke="${series[i].color}" stroke-width="1.8" stroke-linejoin="round"/>`).join("")}
 <text x="10" y="206">${esc(labels[0])}</text><text x="550" y="206" text-anchor="end">${esc(labels[1])}</text></svg>`;
}
function simulate(a, n) {
  let r = returns(a),
    mu = avg(r),
    sigma = sd(r, true),
    random = rng(424242),
    p = Array(1000).fill(a.at(-1).c),
    lines = [0, 1, 2].map(() => [p[0]]);
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < p.length; j++)
      p[j] *= Math.exp(
        mu -
          0.5 * sigma * sigma +
          sigma * Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(6.283185 * random()),
      );
    if ((i + 1) % 3 === 0 || i === n - 1) {
      let ordered = p.slice().sort((a, b) => a - b);
      [100, 500, 900].forEach((k, l) => lines[l].push(ordered[k]));
    }
  }
  return lines;
}
function risk() {
  let a = asset().bars,
    v = stats(a);
  if (!v.dd)
    return `<div class="card">${empty("Insufficient history", "Risk metrics need at least 31 daily closes.")}</div>`;
  let sims = simulate(a, horizon);
  return `<article class="card stack"><div class="between wrap"><h2>Historical risk</h2><label class="flex small">Risk-free rate (%)<input id="rf" type="number" step=".25" min="0" max="30" style="width:80px" value="${rate}"></label></div>
 <div class="three">${stat("Annual volatility", percent(v.vol)) + stat("Sharpe ratio", num(v.sharpe)) + stat("Max drawdown", percent(v.maxdd)) + stat("1-day VaR · 95%", percent(v.var95)) + stat("1-day CVaR · 95%", percent(v.tail)) + stat("Returns", num(a.length - 1, 0))}</div>
 <h3 class="rule">Drawdown from peak</h3>${curveChart([{ v: v.dd, color: "var(--red)" }], [datestr(a[0].d), datestr(a.at(-1).d)], true)}
 <p class="small">Daily close-to-close changes, annualised using 252 sessions. VaR uses the historical 5th percentile, and CVaR averages that tail. Both are shown as losses. Dividends are excluded.</p></article>
 <article class="card stack"><div class="between wrap"><h2>Monte Carlo simulation</h2>${segment("horizon", ["63D", "126D", "252D"], horizon + "D", "switch")}</div>
 <div class="three">${sims.map((s, i) => stat(["10th percentile", "Median", "90th percentile"][i], rs(s.at(-1)))).join("")}</div>
 ${curveChart(
   sims.map((v, i) => ({ v, color: ["var(--red)", "var(--purple)", "var(--green)"][i] })),
   ["Start", horizon + " sessions"],
 )}
 <p class="small">1,000 repeatable paths using historical daily mean and volatility with independent lognormal shocks. The shaded area spans the 10th to 90th percentiles. Real prices may fall outside this range. This is a scenario, not a forecast.</p></article>`;
}

// A space-filling market map. The longest side is split near the median
// cumulative weight, then divided recursively. Keyboard accessible tiles.
let screenView = "Table",
  mapPeriod = "1D",
  mapWeight = "Market cap";
function marketMap(stocks) {
  let data = stocks
    .map((s) => ({
      s,
      weight: mapWeight === "Equal" ? 1 : asset(s).info.marketCap,
      r: mapPeriod === "1D" ? daily(s) : pctRange(s, 21),
    }))
    .filter((r) => r.weight > 0)
    .sort((a, b) => b.weight - a.weight);
  let count = data.length;
  if (!count) return empty("No market capitalisations", "Try equal-sized tiles.");
  let advanced = data.filter((r) => r.r > 0).length,
    declined = data.filter((r) => r.r < 0).length;
  function partition(items, x, y, w, h) {
    if (items.length === 1) {
      let { s, r } = items[0],
        label = esc(code(s)),
        wide = w > 15 && h > 15,
        color = finite(r) ? tone(r) : "mute";
      let alpha = finite(r) ? clamp(11 + Math.abs(r) * (mapPeriod === "1D" ? 14 : 2), 11, 47) : 8;
      return btn(
        "open:" + s,
        `<span class="clip">${label}</span><b>${sign(r)}${percent(r)}</b>${wide ? `<small>${rs(close(s))}</small>` : ""}`,
        "tile",
        s + " · " + percent(r) + " · " + cap(asset(s).info.marketCap) + " · " + datestr(last(s)?.d),
        `style="left:${x}%;top:${y}%;width:${w}%;height:${h}%;--fill:color-mix(in srgb,var(--${color}) ${alpha}%,var(--panel));--tile:var(--${color})"`,
      );
    }
    let total = sum(items.map((i) => i.weight)),
      a = items[0].weight,
      idx = 1;
    while (
      idx < items.length - 1 &&
      Math.abs(a + items[idx].weight - total / 2) < Math.abs(a - total / 2)
    )
      a += items[idx++].weight;
    let ratio = a / total,
      left = items.slice(0, idx),
      right = items.slice(idx);
    if (w * 1.95 > h)
      return partition(left, x, y, w * ratio, h) + partition(right, x + w * ratio, y, w * (1 - ratio), h);
    return partition(left, x, y, w, h * ratio) + partition(right, x, y + h * ratio, w, h * (1 - ratio));
  }
  return `<div class="stack"><div class="between wrap"><div class="flex"><span class="green">${advanced} up</span><span class="red">${declined} down</span><span class="small">${count - advanced - declined} flat or unavailable</span></div>
 <div class="flex mapTools">${segment("mapPeriod", ["1D", "1M"], mapPeriod, "switch") + select("weight", ["Market cap", "Equal"], mapWeight, "Size tiles by")}</div></div>
 <div class="marketmap">${partition(data, 0, 0, 100, 100)}</div><small><span class="mapArea">Area · ${mapWeight === "Equal" ? "equal weights" : "market capitalisation"} &nbsp; / &nbsp; </span>Colour · ${mapPeriod === "1D" ? "daily" : "21-session"} price change. Select a tile to open the stock.</small></div>`;
}

// Browser-local portfolio, note book, watchlist management and alerts.
function holdings() {
  return session.holdings.map(({ s, qty, cost }) => {
    let price = close(s),
      basis = cost * qty,
      value = finite(price) ? price * qty : null;
    return {
      s,
      qty,
      cost,
      price,
      basis,
      value,
      pnl: finite(value) ? value - basis : null,
      change: ret(value, basis),
    };
  });
}
function portfolioTotals(rows = holdings()) {
  let covered = rows.filter((r) => finite(r.value)),
    basis = sum(covered.map((r) => r.basis)),
    market = sum(covered.map((r) => r.value)),
    total = sum(rows.map((r) => r.basis));
  return {
    covered,
    total,
    market: covered.length ? market : null,
    pnl: covered.length ? market - basis : null,
    change: ret(market, basis),
  };
}
function portfolio() {
  let a = holdings(),
    { covered, total, market, pnl, change } = portfolioTotals(a);
  let top = title(
    "Portfolio",
    demo ? "Practice holdings · Synthetic quotes" : "Your holdings · Latest available closes",
    `<div class="flex">${a.length ? ib("holdCSV", "save", "Export portfolio") : ""}${btn("addHold", icon("plus") + "Add holding", "primary")}</div>`,
  );
  if (!a.length)
    return (
      top +
      `<article class="card">${empty("Track your first position", "Add a stock, quantity and average cost to see allocations and unrealised returns. Holdings are stored in this browser, separately for each data source.", btn("addHold", icon("plus") + "Add holding", "soft"), "pie")}</article>`
    );
  let fraction = 0,
    sorted = covered.slice().sort((a, b) => b.value - a.value);
  return (
    top +
    `<div class="layout"><article class="card four">${stat("Total invested", rs(total, 0), "All positions") + stat("Quoted value", rs(market, 0), covered.length + " of " + a.length + " priced") + stat("Unrealised P&L", `<span class="${tone(pnl)}">${rs(pnl, 0)}</span>`, "Priced positions") + stat("Return", pct(change), "Priced positions")}</article>
 ${a.length !== covered.length ? `<div class="between notice wrap">Unpriced holdings are excluded from both sides of the return calculation.${btn("refresh", "Refresh prices", "sm")}</div>` : ""}
 <article class="card positions">${head("Holdings", btn("editHoldings", "Manage", "link"))}
 ${table(
   ["Company", "Quantity", "Avg. cost", "Last price", "Market value", "P&L", "Return", ""],
   a.map((r) => [
     stockLabel(r.s),
     num(r.qty, 0),
     rs(r.cost),
     rs(r.price),
     rs(r.value),
     `<span class="${tone(r.pnl)}">${rs(r.pnl)}</span>`,
     pct(r.change),
     ib("editHold:" + r.s, "edit", "Edit " + r.s, "ghost sm"),
   ]),
 )}</article>
 ${
   market
     ? `<div class="two"><article class="card">${head("Allocation")}<div class="allocation"><svg viewBox="0 0 180 180" aria-label="Allocation by market value" role="img">${sorted
         .map((r, i) => {
           let p = (100 * r.value) / market,
             v = `<circle cx="90" cy="90" r="72" pathLength="100" transform="rotate(-90 90 90)" stroke="${palette[i % palette.length]}" fill="none" stroke-width="25" stroke-dasharray="${p > 1 && p < 100 ? p - 0.5 : p} 100" stroke-dashoffset="-${fraction}"><title>${esc(r.s)} · ${percent(p)}</title></circle>`;
           fraction += p;
           return v;
         })
         .join(
           "",
         )}<text x="90" y="92" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="600">${sorted.length}</text><text x="90" y="110" text-anchor="middle" fill="var(--mute)" font-size="11">Priced stocks</text></svg>
 <div class="stack">${sorted.map((r, i) => `<div class="between"><span class="flex"><i class="mark" style="--color:${palette[i % palette.length]}"></i>${esc(code(r.s))}</span><b>${percent((r.value / market) * 100, 1)}</b></div>`).join("")}</div></div></article>
 <article class="card stack">${head("Portfolio stress test")}<p class="small">Apply one hypothetical move to all quoted positions. Cost basis stays fixed.</p><label class="field"><span class="between">Price move <b id="shockV">−10%</b></span><input type="range" min="-50" max="50" step="1" value="-10" id="shock"></label>
 <div id="shocked" class="two inset">${stress(-10)}</div><p class="small">The largest position is ${esc(code(sorted[0].s))} at ${percent((100 * sorted[0].value) / market, 1)} of priced holdings.</p></article></div>`
     : ""
 }
 <p class="small">Local records only. P&L excludes taxes, transaction costs, dividends and corporate action adjustments to your position. Quote dates are shown in the holdings export.</p></div>`
  );
}
function stress(n) {
  let { market, pnl } = portfolioTotals();
  return (
    stat("Scenario value", rs(market * (1 + n / 100), 0)) +
    stat("Scenario P&L", rs(pnl + (market * n) / 100, 0))
  );
}
function editHold(s) {
  let pos = session.holdings.find((r) => r.s === s);
  show(
    s ? "Edit holding" : "Add holding",
    `<label class="field">Ticker<input id="holding" list="stocks" value="${esc(s || symbol)}" ${s ? "readonly" : ""} placeholder="e.g. INFY.NS"></label>
 <datalist id="stocks">${allSymbols()
   .map((t) => `<option value="${esc(t)}">${esc(candidateName(t))}</option>`)
   .join("")}</datalist>
 <div class="two"><label class="field">Quantity<input id="quantity" type="number" min="1" step="1" value="${pos?.qty || 1}"></label>
 <label class="field">Average cost (₹)<input type="number" id="cost" min=".01" step="any" value="${pos ? pos.cost : ""}" placeholder="0.00"></label></div>
 <p class="small">${s ? "Saving replaces this position." : "Adding more shares of an existing stock calculates a weighted average cost."} ${demo ? "Practice holdings use synthetic prices." : ""}</p>`,
    (s ? btn("removeHold:" + s, "Remove", "ghost red") : "") +
      done("commitHold:" + (s || ""), "Save position"),
  );
}
function commitHold(edit) {
  let s = norm($("#holding").value),
    qty = +$("#quantity").value,
    cost = +$("#cost").value;
  if (!s || (demo && !universe.includes(s)))
    return problem("Choose a valid " + (demo ? "demo ticker" : "NSE or BSE ticker") + ".");
  if (!Number.isSafeInteger(qty) || qty < 1 || qty > 1e9 || !finite(cost) || cost <= 0 || cost > 1e9)
    return problem("Enter a positive whole quantity and a positive average cost.");
  let r = session.holdings.find((r) => r.s === s);
  if (r && !edit) {
    r.cost = (r.cost * r.qty + qty * cost) / (r.qty + qty);
    r.qty += qty;
  } else if (r) {
    r.qty = qty;
    r.cost = cost;
  } else session.holdings.push({ s, qty, cost });
  persist();
  dialog.close();
  render();
  if (!demo && !last(s)) loadSome([s], "quote");
}
function manage() {
  show(
    "My watchlist",
    `<div class="between"><span class="small">${session.watch.length} stocks</span>${select("watchSort", ["Manual", "A–Z", "Change"], watchSort, "Watchlist order")}</div>
 <div class="results">${session.watch.map((s, i) => `<div class="between"><div class="grow">${stockLabel(s)}</div><div class="cluster">${i ? ib("raise:" + s, "up", "Move up", "ghost sm") : ""}${ib("unwatch:" + s, "minus", "Remove " + esc(s), "ghost sm")}</div></div>`).join("") || "<small>Add your first stock below.</small>"}</div>`,
    btn("close", "Done") + btn("addWatch", icon("plus") + "Add stock", "primary"),
  );
}
function toggleWatch(s) {
  let i = session.watch.indexOf(s);
  if (i < 0) session.watch.push(s);
  else session.watch.splice(i, 1);
  persist();
  render();
  toast(i < 0 ? "Added to watchlist" : "Removed from watchlist");
}
const triggered = (r) =>
  finite(close(r.s)) && (r.side === "Above" ? close(r.s) >= r.price : close(r.s) <= r.price);
function hits() {
  return session.alerts.filter(triggered);
}
function alerts() {
  show(
    "Price alerts",
    `<p class="small">Checked against each latest available daily close on load or refresh. Alerts stay in this browser. No background notifications.</p>
 ${session.alerts.map((r, i) => `<div class="flex rule">${logo(r.s)}<div class="grow">${btn("open:" + r.s, esc(code(r.s)), "bare")}<div class="small">${r.side} ${rs(r.price)}</div></div><span class="tag ${triggered(r) ? "green" : ""}">${triggered(r) ? "Reached" : finite(close(r.s)) ? "Watching" : "No quote"}</span>${ib("delAlert:" + i, "trash", "Remove alert", "ghost sm")}</div>`).join("") || '<div class="notice">Set a threshold on the selected stock to start tracking it.</div>'}`,
    btn("alert:" + symbol, icon("plus") + "Add alert · " + esc(code(symbol)), "primary"),
  );
}
function newAlert(s) {
  activeAlert = s;
  show(
    "Price alert",
    `<div class="between">${stockLabel(s)}<b>${rs(close(s))}</b></div><label class="field">Condition${select("direction", ["Above", "Below"], "Above", "Condition")}</label>
 <label class="field">Threshold in rupees<input id="level" type="number" min="0.01" step=".01" value="${round(close(s) * 1.05)}"></label><p class="small">“Above” and “Below” include the threshold itself. Alerts update when prices refresh.${demo ? " This alert uses demo data." : ""}</p>`,
    done("saveAlert", "Create alert"),
  );
}
function findDialog(mode = "open") {
  searchMode = mode;
  show(
    { open: "Find a stock", watch: "Add to watchlist", compare: "Compare returns" }[mode],
    `<input type="search" id="search" placeholder="Search name or NSE / BSE symbol" aria-label="Stock search" autocomplete="off">
 <div class="results" id="matches"></div><p class="small">${mode === "compare" ? "Compares price changes since the first common date." : demo ? "Demo universe · Switch to Yahoo for custom .NS or .BO symbols." : "Enter an NSE ticker or include .BO for Bombay Stock Exchange."}</p>`,
  );
  find("");
  $("#search").focus();
}
function find(v) {
  let q = v.trim().toLowerCase(),
    list = allSymbols().filter((s) => (s + " " + candidateName(s)).toLowerCase().includes(q));
  if (searchMode === "compare") {
    list = ["^NSEI", "^NSEBANK", ...list].filter(
      (s) => s !== symbol && (s + " " + candidateName(s)).toLowerCase().includes(q),
    );
  }
  let t = norm(q);
  if (t && !demo && !list.includes(t) && t !== symbol) list.push(t);
  if (searchMode === "watch") list = list.filter((s) => !session.watch.includes(s));
  $("#matches").innerHTML =
    list
      .map((s) =>
        option(
          "pick:" + s,
          logo(s),
          candidateName(s),
          s + (finite(close(s)) ? " · " + rs(close(s)) : ""),
        ),
      )
      .join("") || '<p class="small">No matching stocks.</p>';
}
function editNote(s = symbol) {
  noteSymbol = s;
  show(
    "Research note · " + code(s),
    `<label class="field">Your observations<textarea id="noteText" maxlength="6000" rows="9" placeholder="What changed, which figures need checking, and what would change your view?">${esc(session.notes[s] || "")}</textarea></label><small>Notes stay in this browser. They are never included in AI requests.</small>`,
    done("saveNote", "Save note"),
  );
}
function news() {
  let items = articles.get(symbol);
  return `<article class="card">${head("Company news", btn("news", icon("refresh") + "Refresh", "sm"))}
 ${
   !backend
     ? empty(
         "Offline preview",
         "Run the Python app to fetch Google News headlines. The preview does not invent news.",
         link("go:research", "Open research log"),
         "book",
       )
     : demo
       ? empty(
           "Demo mode",
           "Connect Yahoo before loading real headlines for this stock.",
           link("source", "Choose data source"),
           "book",
         )
       : items?.length
         ? `<div class="stack">${items.map((a) => `<div class="story"><div class="between wrap small"><span>${esc(a.source)}</span><span>${esc(a.date)}</span></div><a href="${esc(a.link)}" rel="noopener noreferrer" target="_blank">${esc(a.title)} ↗</a><span class="tag ${a.tag.startsWith("Positive") ? "green" : a.tag.startsWith("Negative") ? "red" : ""}">${esc(a.tag)}</span></div>`).join("")}<p class="small">Google News RSS · Tags count headline keywords. They do not measure sentiment or predict price changes.</p></div>`
         : empty(
             items ? "No headlines returned" : "Company headlines",
             "Fetch public headlines for " + asset().name + ".",
             btn("news", "Fetch news", "soft"),
             "book",
           )
 }</article>
 <article class="card between wrap"><h3>Research notes and chart analysis</h3>${link("go:research", "Open research")}</article>`;
}
function snapshot() {
  let i = asset().info,
    r = stats();
  return {
    symbol,
    company: asset().name,
    source: demo ? "Synthetic demo" : "Yahoo Finance",
    date: last()?.d,
    closeINR: close(),
    oneDayPct: daily(symbol),
    sector: asset().sector,
    pe: i.pe,
    roePct: i.roe,
    marketCapINR: i.marketCap,
    rocePct: roce(),
    quality: score(),
    maxDrawdownPct: r.maxdd,
    annualVolatilityPct: r.vol,
  };
}
function researchView() {
  let s = snapshot(),
    n = session.notes[symbol];
  return (
    title(
      "Research",
      "Review your evidence and save a research note.",
      `<div class="flex">${btn("search", icon("search") + esc(code(symbol))) + btn("print", icon("notes") + "Print brief", "primary")}</div>`,
    ) +
    `<div class="split">
 <div class="layout"><article class="card stack"><div class="between">${stockLabel(symbol)}${link("terminalNews", "Company news")}</div>
 <div class="three rule">${stat("Latest close", rs(s.closeINR), datestr(s.date)) + stat("Annual volatility", percent(s.annualVolatilityPct)) + stat("Quality checks", s.quality)}</div>
 <div class="rule between"><h2>Research note</h2>${ib("note", "edit", "Edit note", "sm")}</div>
 ${n ? `<p class="prose">${esc(n)}</p>` : empty("Start a note", "Save observations and open questions alongside the latest metrics.", btn("note", "Write a note", "soft"), "notes")}</article>
 <article class="card stack"><h2>Saved notes</h2>${
   Object.keys(session.notes)
     .map((t) => `<div class="between rule">${stockLabel(t)}${link("editNote:" + t, "Edit")}</div>`)
     .join("") || '<p class="small">Your saved notes will appear here.</p>'
 }</article></div>
 <article class="card stack alignstart"><div class="between"><h2>Research assistant</h2><span class="tag">${backend?.ai ? "OpenAI" : "Optional"}</span></div>
 ${
   backend?.ai
     ? `<label class="field">Research question<textarea id="askText" rows="4" maxlength="2000">Summarise the available evidence for ${esc(s.company)}. Separate business quality, valuation and risks. Flag missing figures.</textarea></label>
 <label class="field">Optional chart or table image<input id="image" accept="image/png,image/jpeg,image/webp" type="file"></label><div id="preview"></div>
 <p class="small">Sending shares this question, selected company snapshot and any attached image with OpenAI. Omit sensitive information. API charges may apply.</p>
 ${btn("ask", "Send to OpenAI", "primary")}<div class="prose" id="answer">${esc(briefs.get(symbol) || "")}</div>`
     : `<p>To generate a research brief or read a chart screenshot, run the Python app with an OpenAI API key on the server.</p><p class="small">The printable brief and your private notes work offline.</p>${btn("info:assistant", "Setup instructions", "soft")}`
 }
 </article></div>`
  );
}
function printBrief() {
  let s = snapshot(),
    i = asset().info,
    a = asset().bars.slice(-253),
    v = a.map((b) => b.c),
    hi = Math.max(...v),
    lo = Math.min(...v);
  let d = path(
    v.map((c, i) => [2 + (694 * i) / Math.max(1, v.length - 1), 122 - (113 * (c - lo)) / (hi - lo || 1)]),
  );
  $("#print").innerHTML =
    `<div class="between"><strong class="purple">EquityLens / Research brief</strong><span>${esc(s.source)} · ${datestr(s.date)}</span></div>
 <h1>${esc(s.company)}</h1><p>${esc(symbol)} · ${esc(s.sector)}</p>
 <div class="four">${stat("Price", rs(s.closeINR)) + stat("1 day", pct(s.oneDayPct)) + stat("Market cap", cap(s.marketCapINR)) + stat("P/E", times(s.pe))}</div>
 <h2>Price history</h2><svg viewBox="0 0 700 130"><path d="${d}L696 126H2Z" fill="#f1ecff"/><path d="${d}" stroke="#794be6" stroke-width="2.2" fill="none"/></svg>
 <div class="between"><span>${datestr(a[0].d)}</span><span>Low ${rs(lo)} · High ${rs(hi)}</span><span>${datestr(s.date)}</span></div>
 <div class="four">${stat("ROE", percent(i.roe)) + stat("ROCE", percent(s.rocePct)) + stat("Annual volatility", percent(s.annualVolatilityPct)) + stat("Max drawdown", percent(s.maxDrawdownPct))}</div>
 <h2>Financial quality · ${score()} checks passed</h2>
 <div class="checkPrint">${checks()
   .map(
     ([k, v]) =>
       `<div class="between"><span>${k}</span><b>${v === null ? "Unknown" : v ? "Pass" : "Fail"}</b></div>`,
   )
   .join("")}</div>
 ${session.notes[symbol] ? `<h2>Personal research note</h2><p class="prose">${esc(session.notes[symbol])}</p>` : ""}
 <p class="small rule">${demo ? "All prices and financials in this brief are synthetic." : "Yahoo Finance daily data may be delayed or incomplete."} Risk uses available daily closes, up to five years. This is a research aid. Check company filings before using any figures.</p>`;
  window.print();
}

// Backend transport. Streamlit uses one component request at a time so a
// second action cannot overwrite the result of an earlier request.
let pickRequest = 0;
let waiting = null,
  sequence = Promise.resolve(),
  pending = 0,
  generation = 0,
  booted = false;
function sendParent(type, fields = {}) {
  window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:" + type, ...fields }, "*");
}
function api(payload) {
  if (!backend) return Promise.reject(Error("Open the Python app to connect to data providers."));
  if (backend.transport === "streamlit") {
    const send = () =>
      new Promise((resolve, reject) => {
        let id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
        let timer = setTimeout(() => {
          waiting = null;
          reject(Error("Provider timed out."));
        }, 90000);
        waiting = {
          id,
          resolve: (result) => {
            clearTimeout(timer);
            waiting = null;
            result.error ? reject(Error(result.error)) : resolve(result);
          },
        };
        sendParent("setComponentValue", { value: { id, payload }, dataType: "json" });
      });
    let next = sequence.then(send, send);
    sequence = next.catch(() => {});
    return next;
  }
  return fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-EquityLens": backend.token },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(90000),
  }).then(async (r) => {
    if (!r.ok) throw Error("The provider request failed. Check the server or retry.");
    return r.json();
  });
}
function busy(diff) {
  pending = Math.max(0, pending + diff);
  loading = pending > 0;
  header();
}
function mergeItems(items, depth) {
  let failed = [];
  for (let r of items) {
    if (!r.bars.length) {
      failed.push(r.s);
      continue;
    }
    let existing = data.get(r.s) || {
      name: labels[r.s] || code(r.s),
      sector: "",
      info: {},
      book: {},
      q: {},
    };
    if (depth !== "full" && existing.bars?.length > r.bars.length) {
      let seen = new Map(existing.bars.map((b) => [b.d, b]));
      r.bars.forEach((b) => seen.set(b.d, b));
      r.bars = [...seen.values()].sort((a, b) => a.d.localeCompare(b.d)).slice(-1300);
    }
    data.set(r.s, {
      ...existing,
      ...r,
      depth: depth === "full" || existing.depth === "full" ? "full" : depth,
    });
  }
  return failed;
}
function switchMode(useDemo, target) {
  generation++;
  briefs.clear();
  demo = useDemo;
  session = Object.assign(defaults(), read(demo ? "demo" : "feed", {}));
  symbol = target || session.sym;
  session.sym = symbol;
  benchmark = null;
  zoom = null;
  tab = "Overview";
  page = "terminal";
  compareList = null;
  notice = "";
  kind = "area";
  range = "1Y";
  dialog.close();
  root.classList.remove("expand");
  write("preferred", useDemo ? "demo" : "feed");
  persist();
  render(true);
  scrollTo(0, 0);
}
async function connect(manual = false) {
  if (!backend?.provider) {
    sourceDialog();
    return;
  }
  let next = Object.assign(defaults(), read("feed", {})),
    s = next.sym;
  let id = ++generation;
  dialog.close();
  notice =
    "Connecting to Yahoo Finance. The visible numbers are still synthetic until the feed is ready.";
  busy(1);
  try {
    let r = await api({ op: "full", symbols: [s] });
    if (id !== generation) return;
    if (!r.items[0]?.bars.length && s !== core[0]) {
      s = core[0];
      r = await api({ op: "full", symbols: [s] });
      if (id !== generation) return;
    }
    if (!r.items[0]?.bars.length) throw Error("No history returned.");
    mergeItems(r.items, "full");
    if (
      dialog.open ||
      (!manual && (page !== "terminal" || tab !== "Overview" || root.classList.contains("expand")))
    ) {
      notice =
        "Yahoo Finance is ready. You are still in demo mode. Select Data source to switch after finishing your work.";
      return;
    }
    switchMode(false, s);
    if (next.sym !== s) notice = "The last symbol was unavailable. Showing " + s + " instead.";
    loadExtras();
  } catch {
    if (id === generation)
      notice =
        "Yahoo Finance is unavailable. You are still viewing synthetic demo data. Open Data source to retry.";
  } finally {
    busy(-1);
  }
}
async function loadSome(symbols, op = "quote", force = false, update = true) {
  if (demo || !symbols.length) return [];
  let id = generation;
  busy(1);
  try {
    let missed = [];
    const unique = [...new Set(symbols)],
      limit = op === "full" ? 8 : 24;
    for (let k = 0; k < unique.length; k += limit) {
      let r = await api({ op, symbols: unique.slice(k, k + limit), force });
      if (id !== generation) return [];
      missed.push(...mergeItems(r.items, op));
    }
    if (missed.length)
      notice =
        "Missing quotes for " +
        missed.slice(0, 7).join(", ") +
        ". Any previously loaded prices retain their original dates.";
    if (update && page !== "research") render();
    return missed;
  } catch {
    if (id === generation) notice = "The provider did not respond. Check quote dates and refresh again.";
    return symbols;
  } finally {
    busy(-1);
  }
}
function loadExtras(force = false) {
  const extra = [
    ...indices,
    ...session.watch,
    ...session.holdings.map((h) => h.s),
    ...session.alerts.map((h) => h.s),
  ].filter((s) => s !== symbol);
  return loadSome(extra, "quote", force);
}
async function refresh() {
  dialog.close();
  if (demo) return sourceDialog();
  notice = "";
  await loadSome([symbol], "full", true);
  await loadExtras(true);
}
async function pick(s, mode = "open") {
  const request = ++pickRequest;
  if (demo && !universe.includes(s) && !indices.includes(s))
    return problem("Connect the Yahoo feed to use a custom ticker.");
  if (!s || (!indices.includes(s) && norm(s) !== s)) return problem("Invalid ticker.");
  const id = generation;
  if (!demo && (!last(s) || (mode !== "watch" && asset(s).depth !== "full"))) {
    dialog.close();
    notice = "Loading " + s + " from Yahoo Finance…";
    let failed = await loadSome([s], mode === "watch" ? "quote" : "full", false, false);
    if (id !== generation || request !== pickRequest) return;
    if (failed.length) {
      header();
      return;
    }
    notice = "";
    if (!universe.includes(s) && !indices.includes(s) && !session.extra.includes(s))
      session.extra.push(s);
  }
  dialog.close();
  if (mode === "watch") {
    if (!session.watch.includes(s)) toggleWatch(s);
    return;
  }
  if (mode === "compare") {
    if (s === symbol) return toast("Select a different stock.");
    page = "terminal";
    tab = "Overview";
    benchmark = s;
    kind = "area";
    zoom = null;
    render();
    return;
  }
  if (s !== symbol) {
    symbol = s;
    compareList = null;
    benchmark = null;
    zoom = null;
    tab = "Overview";
  }
  root.classList.remove("expand");
  page = "terminal";
  tab = "Overview";
  persist();
  render(true);
  scrollTo(0, 0);
}
async function fetchNews() {
  if (demo || !backend) return sourceDialog();
  let s = symbol,
    id = generation;
  busy(1);
  try {
    let r = await api({ op: "news", name: asset(s).name });
    if (id !== generation) return;
    articles.set(s, r.items);
    if (symbol === s && tab === "News") render();
  } catch {
    toast("News is unavailable. Retry later.");
  } finally {
    busy(-1);
  }
}
function sourceDialog() {
  let connected = backend?.provider;
  show(
    "Data source",
    `<div class="notice"><b>${demo ? "Synthetic sandbox" : "Yahoo Finance · daily close"}</b><br>${demo ? "All demo prices, dates and statements are illustrative." : "Latest bar for " + esc(symbol) + " · " + datestr(last()?.d) + ". Quotes may be delayed."}</div>
 ${connected ? (demo ? option("connect", "refresh", "Connect Yahoo Finance", "Load NSE and BSE prices and statements.") : option("refresh", "refresh", "Refresh Yahoo Finance", "Fetch new daily data, including your watchlist.")) : `<p>For market data, install yfinance and run the Python version.</p><code>python -m pip install yfinance<br>python EquityLens.py</code>`}
 ${!demo || loading ? option("demo", "home", "Use offline demo", "Switch to a separate synthetic workspace.") : ""}
 <p class="small">Saved holdings, watchlists, notes and alerts are separate for each mode. Changing mode never converts demo prices into real holdings.</p>`,
  );
}
function initialize() {
  if (booted) return;
  booted = true;
  root.classList.toggle(
    "noanim",
    matchMedia("(prefers-reduced-motion: reduce)").matches || read("noMotion", false),
  );
  render();
  if (backend?.provider && backend.auto && read("preferred", "feed") === "feed") connect();
}
async function requestBrief(button) {
  if (!backend?.ai) return;
  let s = symbol,
    source = demo,
    file = $("#image").files[0],
    question = $("#askText").value.trim();
  if (!question) return toast("Enter a question.");
  if (
    file &&
    (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 4 * 1024 * 1024)
  )
    return toast("Choose a JPEG, PNG or WebP file up to 4 MiB.");
  button.disabled = true;
  button.textContent = "Analysing…";
  try {
    const body = { op: "brief", question, snapshot: snapshot() };
    if (file)
      body.image = await new Promise((resolve, reject) => {
        let reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
    let res = await api(body);
    if (source === demo) {
      briefs.set(s, res.answer);
      if ($("#answer") && symbol === s) $("#answer").textContent = res.answer;
    }
  } catch {
    toast("Unable to generate a brief. Check provider access and the server API key.");
  } finally {
    button.disabled = false;
    button.textContent = "Send to OpenAI";
  }
}

const guides = {
  quality: [
    "Financial quality",
    "The Piotroski-style screen checks nine accounting conditions. Missing fields are excluded from the denominator. Changes use the two latest dated annual periods. Asset ratios use closing assets and dilution allows 0.5%. Overview indicators highlight ROE above 16% or below 8%, ROCE above 18% or below 8%, debt to equity below 0.15× or above 1.3×, trailing P/E above 55× and the sign of free cash flow. These thresholds are illustrative and industry-dependent.",
  ],
  rsi: [
    "Price momentum",
    "RSI uses 14 daily price changes with Wilder smoothing. Values below 30 and above 70 mark the outer ranges. ATR is the simple average true range over 14 sessions. Neither indicator predicts the next move.",
  ],
  assistant: [
    "Optional OpenAI analysis",
    "Configure OPENAI_API_KEY as a server environment variable on a private computer or in Streamlit secrets. Restart the app. Never put keys in HTML. API usage may incur separate charges.",
  ],
  methods: [
    "Data & methods",
    "Yahoo Finance via yfinance supplies daily OHLC and provider fundamentals. The latest available daily bar may be delayed, stale or incomplete. Changes use closes without reinvesting dividends. A selected year uses up to 252 sessions. Shorter histories use the available chart range. Historical risk uses all available sessions up to five years. ROCE uses annual EBIT divided by total assets less current liabilities. Verify material figures in company filings. Demo mode is synthetic.",
  ],
};
function showIndex(s) {
  let bars = asset(s).bars.slice(-45),
    name = catalogue.MACRO.find((r) => r[1] === s),
    v = bars.map((b) => b.c);
  show(
    name[0],
    bars.length
      ? `<div class="between"><h1>${name[2]}${num(close(s))}</h1>${pct(daily(s))}</div>
 ${curveChart([{ v, color: "var(--purple)" }], [datestr(bars[0].d), datestr(last(s).d)], false, name[2])}
 <small>${demo ? "Simulated" : "Yahoo Finance"} · ${esc(s)} · Latest ${bars.length} sessions</small>`
      : "<p>Awaiting a quote for this instrument.</p>",
    indices.slice(0, 2).includes(s) && bars.length
      ? btn("benchmark:" + s, "Compare with " + esc(code(symbol)), "primary")
      : "",
  );
}
function chartSettings() {
  show(
    "Chart tools",
    option("compare", "compare", "Compare returns", "Overlay another stock or a benchmark.") +
      option(
        "exportHistory",
        "save",
        "Download chart CSV",
        "Visible dates, OHLC, volume and indicators.",
      ) +
      option("print", "notes", "Print research brief", "Include company metrics and saved notes.") +
      '<p class="small">Drag across at least five points to zoom. Double-click or choose a range to reset. Press F to expand or close the chart.</p>',
  );
}
function preferences() {
  show(
    "Workspace preferences",
    `<div class="between"><span>Colour scheme</span>${btn("theme", icon("sun") + "Switch theme", "sm")}</div>
 <label class="check"><input id="motion" type="checkbox" ${root.classList.contains("noanim") ? "checked" : ""}>Reduce motion</label>
 <p class="small">Holdings and notes are saved to this browser on this device. Use a private computer. Clearing site data removes local records.</p>
 ${option("source", "refresh", "Data source", demo ? "Synthetic demo" : "Yahoo Finance") + option("keys", "home", "Keyboard shortcuts", "Search, navigate and focus the chart.") + option("guide", "info", "Data & methods", "Quote dates, indicators and limitations.")}`,
  );
}
function go(p) {
  dialog.close();
  root.classList.remove("expand");
  page = p;
  render(true);
  scrollTo(0, 0);
}
async function run(id, el) {
  const [action, v, y] = id.split(":");
  switch (action) {
    case "go":
      go(v);
      break;
    case "close":
      dialog.close();
      break;
    case "dismiss":
      notice = "";
      header();
      break;
    case "source":
      sourceDialog();
      break;
    case "refresh":
      await refresh();
      break;
    case "connect":
      if (!loading) await connect(true);
      else dialog.close();
      break;
    case "demo":
      switchMode(true);
      break;
    case "prefs":
      preferences();
      break;
    case "keys":
      show(
        "Keyboard shortcuts",
        [
          ["Find a stock", "Ctrl K or /"],
          ["Watchlist", "W"],
          ["Price alerts", "A"],
          ["Expand chart", "F"],
          ["Inspect daily quotes", "← →"],
          ["Close panel or chart", "Esc"],
        ]
          .map(([l, k]) => `<div class="between">${l}<kbd>${k}</kbd></div>`)
          .join(""),
      );
      break;
    case "guide":
    case "info": {
      let [h, msg] = guides[v || "methods"];
      show(h, `<p>${msg}</p>`);
      break;
    }
    case "theme":
      write("light", root.classList.toggle("light"));
      header();
      paint(false);
      break;
    case "index":
      showIndex(v);
      break;
    case "benchmark":
      await pick(v, "compare");
      break;
    case "compare":
      findDialog("compare");
      break;
    case "search":
      findDialog();
      break;
    case "pick":
      await pick(v, searchMode);
      break;
    case "open":
      await pick(v);
      break;
    case "manage":
      manage();
      break;
    case "addWatch":
      findDialog("watch");
      break;
    case "unwatch":
      toggleWatch(v);
      manage();
      break;
    case "raise": {
      const i = session.watch.indexOf(v);
      if (i > 0) {
        let a = session.watch;
        [a[i], a[i - 1]] = [a[i - 1], a[i]];
        watchSort = "Manual";
        persist();
        render();
        manage();
      }
      break;
    }
    case "star":
      toggleWatch(v);
      break;
    case "alert":
      newAlert(v);
      break;
    case "alerts":
      alerts();
      break;
    case "saveAlert": {
      let price = round(+$("#level").value);
      if (!finite(price) || price <= 0) return problem("Enter a positive price.");
      session.alerts.push({ s: activeAlert, price, side: $("#direction").value });
      persist();
      header();
      alerts();
      break;
    }
    case "delAlert":
      session.alerts.splice(+v, 1);
      persist();
      header();
      alerts();
      break;
    case "tab":
      tab = v;
      render(true);
      if (scrollY > $("#main").offsetTop) $("#main").scrollIntoView();
      if (v === "News" && !demo && !articles.has(symbol)) await fetchNews();
      if (v === "Peers" && !demo)
        await loadSome(
          peerSet()
            .slice(1)
            .filter((s) => !asset(s).info.marketCap),
          "profile",
        );
      break;
    case "range":
      range = v;
      zoom = null;
      render();
      break;
    case "indicators":
      indicators();
      break;
    case "setIndicators":
      overlays = [...dialog.querySelectorAll("input[name=overlay]:checked")].map((i) => i.value);
      write("indicators", overlays);
      dialog.close();
      render();
      break;
    case "kind":
      kind = v;
      if (v === "candles") benchmark = null;
      render();
      break;
    case "expand":
      if ($("#graph")) {
        root.classList.toggle("expand");
        paint(false);
        $("#graph").focus({ preventScroll: true });
      }
      break;
    case "replay":
      beginReplay();
      break;
    case "play":
      playReplay();
      break;
    case "prevFrame":
    case "nextFrame":
      stopReplay();
      replayShow(+$("#scrub").value + (action === "prevFrame" ? -1 : 1));
      break;
    case "chartMore":
      chartSettings();
      break;
    case "removeCompare":
      benchmark = null;
      paint();
      break;
    case "resetZoom":
      zoom = null;
      render();
      break;
    case "exportHistory": {
      let a = chartBars();
      csv(code(symbol) + "-chart", [
        [
          "Date",
          "Open",
          "High",
          "Low",
          "Close",
          "Volume",
          "EMA 20",
          "SMA 50",
          "SMA 200",
          "RSI 14",
          "ATR 14",
        ],
        ...a.map((r) =>
          ["d", "o", "h", "l", "c", "v", "EMA 20", "SMA 50", "SMA 200", "RSI", "atr"].map((k) => r[k]),
        ),
      ]);
      dialog.close();
      break;
    }
    case "score":
      statement = "F-score";
      tab = "Financials";
      render();
      scrollTo(0, 0);
      break;
    case "statement":
      statement = v;
      render();
      break;
    case "exportStatement":
      exportStatement();
      break;
    case "peerDialog":
      peerDialog();
      break;
    case "setPeers": {
      let a = [...dialog.querySelectorAll("input[name=peer]:checked")].map((e) => e.value);
      if (!a.length || a.length > 7) return problem("Choose one to seven other stocks.");
      compareList = a;
      session.groups[symbol] = a;
      persist();
      dialog.close();
      render();
      if (!demo)
        await loadSome(
          a.filter((s) => !asset(s).info.marketCap),
          "profile",
        );
      break;
    }
    case "loadPeers":
      await loadSome(peerSet(), "profile", true);
      break;
    case "peerCSV":
    case "screenCSV": {
      let selection = action === "peerCSV" ? peerSet() : universeData().found;
      if (!selection.length) return toast("No rows to export.");
      csv(action === "peerCSV" ? "peer-comparison" : "stock-screen", [
        [
          "Symbol",
          "Price INR",
          "1D %",
          "P/E",
          "P/B",
          "ROE %",
          "Operating margin %",
          "Market cap Cr",
          "Date",
        ],
        ...selection.map((s) => [...stockCols(s), last(s)?.d]),
      ]);
      break;
    }
    case "fetchScreen": {
      if (loading) return toast("Wait for the current update to finish.");
      const covered = new Set(universeData().a);
      const incomplete = core.filter(s => !covered.has(s));
      const targets = incomplete.length ? incomplete : core;
      notice = "Loading company profiles…";
      await loadSome(targets, "profile", true);
      if (notice.startsWith("Loading company")) {
        let left = core.length - universeData().a.length;
        notice = left ? left+" companies are missing required fields. Load universe again to retry those companies." : "";
        header();
      }
      break;
    }
    case "screenView":
      screenView = v;
      screenTable();
      break;
    case "mapPeriod":
      mapPeriod = v;
      screenTable();
      break;
    case "sort":
      ascending = screenSort === v ? !ascending : false;
      screenSort = v;
      screenTable();
      break;
    case "screenReset":
      screenFilters = [50, 10, 10000];
      render();
      break;
    case "dcfReset":
      delete session.assumptions[symbol];
      persist();
      render();
      break;
    case "cell":
      session.assumptions[symbol] = [assumptions()[0], +v, +y];
      persist();
      render();
      break;
    case "horizon":
      horizon = parseInt(v);
      render();
      break;
    case "editHoldings":
      show(
        "Manage positions",
        session.holdings
          .map((h) => option("editHold:" + h.s, logo(h.s), code(h.s), h.qty + " shares · " + rs(h.cost)))
          .join(""),
      );
      break;
    case "addHold":
      editHold();
      break;
    case "editHold":
      editHold(v);
      break;
    case "commitHold":
      commitHold(v);
      break;
    case "removeHold":
      show(
        "Remove position?",
        `<p>Remove all shares of ${esc(v)} from this portfolio?</p>`,
        done("removeConfirmed:" + v, "Remove"),
      );
      break;
    case "removeConfirmed":
      session.holdings = session.holdings.filter((r) => r.s !== v);
      persist();
      dialog.close();
      render();
      break;
    case "holdCSV":
      csv("portfolio", [
        [
          "Symbol",
          "Quantity",
          "Average cost",
          "Last price",
          "Date",
          "Cost basis",
          "Quoted value",
          "Unrealised P&L",
          "Return %",
        ],
        ...holdings().map((r) => [
          r.s,
          r.qty,
          r.cost,
          r.price,
          last(r.s)?.d,
          r.basis,
          r.value,
          r.pnl,
          r.change,
        ]),
      ]);
      break;
    case "note":
    case "editNote":
      editNote(v || symbol);
      break;
    case "saveNote": {
      let value = $("#noteText").value.trim();
      if (value) session.notes[noteSymbol] = value;
      else delete session.notes[noteSymbol];
      persist();
      dialog.close();
      render();
      toast("Research log updated");
      break;
    }
    case "terminalNews":
      tab = "News";
      go("terminal");
      if (!demo && !articles.has(symbol)) await fetchNews();
      break;
    case "news":
      if (!loading) await fetchNews();
      else toast("A data request is still in progress.");
      break;
    case "ask":
      await requestBrief(el);
      break;
    case "print":
      dialog.close();
      printBrief();
      break;
  }
}
document.addEventListener("click", (event) => {
  if (event.target === dialog) {
    let r = dialog.getBoundingClientRect();
    if (
      event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom
    )
      dialog.close();
  }
  let button = event.target.closest("[data-a]");
  if (!button || button.disabled) return;
  run(button.dataset.a, button).catch((e) => {
    console.error(e);
    problem("Could not finish this action. Please retry.");
  });
});
document.addEventListener("input", (e) => {
  let { id, value } = e.target;
  if (id === "search") find(value);
  if (id === "scrub") {
    stopReplay();
    replayShow(+value);
  }
  if (id === "peerSearch")
    dialog
      .querySelectorAll("[data-peer]")
      .forEach((el) => (el.style.display = el.dataset.peer.includes(value.toLowerCase()) ? "" : "none"));
  if (id.startsWith("filter")) {
    screenFilters[+id.at(-1)] =
      value === "" ? (id === "filter0" ? Infinity : id === "filter1" ? -Infinity : 0) : +value;
    screenTable();
  }
  if (id.startsWith("dcf")) {
    let a = assumptions().slice(),
      j = +id.at(-1);
    a[j] = +value;
    session.assumptions[symbol] = a;
    $("#assume" + j).textContent = value + "%";
    updateDCF();
    persist();
  }
  if (id === "shock") {
    $("#shockV").textContent = value + "%";
    $("#shocked").innerHTML = stress(+value);
  }
});
document.addEventListener("change", (e) => {
  let { id, value } = e.target;
  if (id === "weight") {
    mapWeight = value;
    screenTable();
  }
  if (id === "rf") {
    rate = clamp(+value, 0, 30);
    render();
  }
  if (id === "watchSort") {
    watchSort = value;
    render();
    manage();
  }
  if (id === "motion") {
    root.classList.toggle("noanim", e.target.checked);
    write("noMotion", e.target.checked);
  }
  if (id === "image") {
    let f = e.target.files[0];
    $("#preview").replaceChildren();
    if (!f) return;
    if (f.size > 4 * 1024 * 1024 || !["image/png", "image/jpeg", "image/webp"].includes(f.type)) {
      e.target.value = "";
      toast("Select a supported image under 4 MiB.");
      return;
    }
    let img = new Image();
    img.src = URL.createObjectURL(f);
    img.onload = img.onerror = () => URL.revokeObjectURL(img.src);
    img.alt = "Chart attachment";
    $("#preview").append(img);
  }
});
document.addEventListener("keydown", (e) => {
  if (dialog.open) {
    if (e.key === "Enter" && e.target.id === "search") $("#matches button")?.click();
    return;
  }
  if (e.key === "Escape" && root.classList.contains("expand")) {
    run("expand");
    return;
  }
  if (e.target.closest("input,select,textarea")) return;
  let key = e.key.toLowerCase();
  if (((e.ctrlKey || e.metaKey) && key === "k") || key === "/") {
    e.preventDefault();
    findDialog();
    return;
  }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (key === "a") alerts();
  if (key === "w") manage();
  if (key === "f") run("expand");
});
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => paint(false), 90);
});
if (backend?.transport === "streamlit") {
  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || e.data?.type !== "streamlit:render") return;
    let { config, response } = e.data.args;
    Object.assign(backend, config);
    if (waiting && response?.id === waiting.id) waiting.resolve(response.result);
    if (!booted) {
      sendParent("setFrameHeight", { height: 960 });
      initialize();
    }
  });
  sendParent("componentReady", { apiVersion: 1 });
} else initialize();

</script>
</body></html>
"""


if __name__ == "__main__":
    if "streamlit" in sys.modules:
        streamlit_app()
    else:
        serve()
