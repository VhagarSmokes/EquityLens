import base64
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
import yfinance as yf

# ==============================================================================
# EQUITYLENS // INSTITUTIONAL EQUITY & QUANTITATIVE RESEARCH TERMINAL
# ==============================================================================

st.set_page_config(
    page_title="EQUITYLENS // Institutional Equity Terminal",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ------------------------------------------------------------------------------
# 1. Institutional Obsidian & Glacier Palette (Zero-Scroll Cockpit CSS)
# ------------------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap');

    :root {
        --bg: #07090d;
        --panel: #0d1117;
        --panel-elevated: #131923;
        --border: rgba(255, 255, 255, 0.08);
        --border-subtle: rgba(255, 255, 255, 0.045);
        --accent: #38bdf8;
        --accent-dim: rgba(56, 189, 248, 0.12);
        --accent-border: rgba(56, 189, 248, 0.35);
        --platinum: #e2e8f0;
        --muted: #7d899c;
        --up: #10b981;
        --down: #f43f5e;
        --ease: cubic-bezier(0.22, 1, 0.36, 1);
    }

    @keyframes smoothFadeIn {
        0%   { opacity: 0; transform: translateY(5px); }
        100% { opacity: 1; transform: translateY(0); }
    }

    @keyframes statusPulse {
        0%, 100% { opacity: 1; }
        50%      { opacity: 0.35; }
    }

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        color: var(--platinum);
        -webkit-font-smoothing: antialiased;
        font-variant-numeric: tabular-nums;
    }

    .stApp {
        background:
            radial-gradient(ellipse 65% 30% at 80% -8%, rgba(56, 189, 248, 0.07), transparent 55%),
            var(--bg);
    }

    [data-testid="stHeader"] {
        background: rgba(7, 9, 13, 0.85);
        backdrop-filter: blur(12px);
        height: 2.1rem;
    }
    footer, #MainMenu { visibility: hidden; }

    .block-container {
        max-width: 1740px;
        padding: 2.15rem 1.25rem 0.9rem !important;
    }

    [data-testid="stVerticalBlock"] > div {
        animation: smoothFadeIn 0.25s var(--ease) both;
    }

    /* Institutional Header Strip */
    .inst-topbar {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 6px;
        padding: 7px 14px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        height: 38px;
    }
    .inst-brand-wrap {
        display: flex;
        align-items: center;
        gap: 10px;
    }
    .inst-wordmark {
        font-family: 'JetBrains Mono', monospace;
        font-weight: 700;
        font-size: 0.85rem;
        letter-spacing: 0.12em;
        color: #f8fafc;
    }
    .inst-submark {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.68rem;
        color: var(--muted);
        border-left: 1px solid var(--border);
        padding-left: 10px;
    }
    .status-dot {
        display: inline-block;
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: var(--up);
        margin-right: 6px;
        animation: statusPulse 2.2s infinite ease-in-out;
    }

    /* 8-Asset Global Macro Strip */
    .macro-grid {
        display: grid;
        grid-template-columns: repeat(8, 1fr);
        gap: 6px;
        margin: 6px 0 8px 0;
    }
    @media (max-width: 1150px) {
        .macro-grid { grid-template-columns: repeat(4, 1fr); }
    }
    .macro-cell {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 5px;
        padding: 5px 10px;
        transition: border-color 0.2s var(--ease), transform 0.2s var(--ease);
    }
    .macro-cell:hover {
        border-color: var(--accent-border);
        transform: translateY(-1px);
    }
    .macro-k {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.62rem;
        font-weight: 600;
        color: var(--muted);
        letter-spacing: 0.04em;
    }
    .macro-v {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.76rem;
        font-weight: 600;
        color: #f8fafc;
        margin-top: 1px;
    }

    /* Bento Panels */
    .desk-card {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 6px;
        padding: 10px 13px;
        transition: border-color 0.2s var(--ease);
    }
    .desk-card:hover {
        border-color: rgba(255, 255, 255, 0.15);
    }
    .desk-title {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.68rem;
        font-weight: 600;
        color: var(--muted);
        letter-spacing: 0.08em;
        text-transform: uppercase;
        border-bottom: 1px solid var(--border-subtle);
        padding-bottom: 5px;
        margin-bottom: 7px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }

    /* 3x4 Key Ratio Grid */
    .ratio-matrix {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 5px;
    }
    .ratio-cell {
        background: var(--panel-elevated);
        border: 1px solid var(--border-subtle);
        border-radius: 4px;
        padding: 5px 8px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        transition: background 0.18s ease, border-color 0.18s ease;
    }
    .ratio-cell:hover {
        border-color: var(--accent-border);
        background: rgba(56, 189, 248, 0.05);
    }
    .ratio-k {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.66rem;
        color: var(--muted);
    }
    .ratio-v {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.74rem;
        font-weight: 600;
        color: #f8fafc;
    }

    /* Segmented Control & Inputs */
    div[data-baseweb="button-group"] button {
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 0.71rem !important;
        font-weight: 600 !important;
        border-radius: 5px !important;
        transition: all 0.2s var(--ease) !important;
    }

    [data-testid="stMetric"] {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 6px;
        padding: 8px 12px;
        transition: border-color 0.2s var(--ease), transform 0.2s var(--ease);
    }
    [data-testid="stMetric"]:hover {
        border-color: var(--accent-border);
        transform: translateY(-1px);
    }
    [data-testid="stMetricLabel"] {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.66rem;
        color: var(--muted);
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    [data-testid="stMetricValue"] {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.12rem;
        color: #f8fafc;
    }

    [data-testid="stPlotlyChart"] {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 6px;
        padding: 4px;
    }

    .stButton > button, .stDownloadButton > button {
        font-family: 'JetBrains Mono', monospace;
        border-radius: 5px;
        border: 1px solid var(--border);
        background: var(--panel-elevated);
        color: var(--platinum);
        font-weight: 600;
        font-size: 0.71rem;
        padding: 0.32rem 0.45rem;
        white-space: nowrap;
        transition: all 0.18s var(--ease);
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
        border-color: var(--accent);
        background: var(--accent-dim);
        color: #ffffff;
    }

    .stTextInput input, .stSelectbox div[data-baseweb="select"], .stNumberInput input {
        font-family: 'JetBrains Mono', monospace !important;
        background: var(--panel) !important;
        border: 1px solid var(--border) !important;
        border-radius: 5px !important;
        color: #f8fafc !important;
        font-size: 0.77rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------------------
# 2. Universe, Peers & Macro Constants
# ------------------------------------------------------------------------------
NSE_STOCKS = {
    "Reliance Industries": "RELIANCE.NS",
    "HDFC Bank": "HDFCBANK.NS",
    "ICICI Bank": "ICICIBANK.NS",
    "TCS": "TCS.NS",
    "Infosys": "INFY.NS",
    "ITC": "ITC.NS",
    "Tata Motors": "TMPV.NS",
    "Bharti Airtel": "BHARTIARTL.NS",
    "SBI": "SBIN.NS",
    "Larsen & Toubro": "LT.NS",
    "Sun Pharma": "SUNPHARMA.NS",
    "Bajaj Finance": "BAJFINANCE.NS",
    "Hindustan Unilever": "HINDUNILVR.NS",
    "Mahindra & Mahindra": "M&M.NS",
    "NTPC": "NTPC.NS",
    "HCL Tech": "HCLTECH.NS",
    "Maruti Suzuki": "MARUTI.NS",
    "Titan": "TITAN.NS",
    "HAL": "HAL.NS",
    "BEL": "BEL.NS",
}

PEER_MAP = {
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
}

MACRO_STRIP = [
    ("NIFTY 50", "^NSEI", ""),
    ("BANK NIFTY", "^NSEBANK", ""),
    ("SENSEX", "^BSESN", ""),
    ("INDIA VIX", "^INDIAVIX", ""),
    ("USD/INR", "INR=X", "₹"),
    ("GOLD", "GC=F", "$"),
    ("CRUDE", "CL=F", "$"),
    ("S&P 500", "^GSPC", ""),
]

BULL_WORDS = {"surge", "rally", "jump", "gain", "beat", "profit", "growth", "upgrade", "buy", "record", "strong", "dividend", "wins", "high"}
BEAR_WORDS = {"fall", "drop", "slump", "loss", "miss", "downgrade", "sell", "weak", "decline", "probe", "penalty", "fine", "lawsuit", "cut", "risk"}

BRAND_SVG = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><rect x="2" y="2" width="20" height="20" rx="4" fill="#0F172A" stroke="#38BDF8" stroke-width="1.6"/><path d="M6.5 15.5L10 11.5L13 13.5L17.5 8.5" stroke="#38BDF8" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/><circle cx="17.5" cy="8.5" r="1.8" fill="#10B981"/></svg>'


# ------------------------------------------------------------------------------
# 3. Formatting & Chart Helpers
# ------------------------------------------------------------------------------
def num(val) -> float:
    if isinstance(val, pd.Series):
        val = val.iloc[0] if not val.empty else np.nan
    elif isinstance(val, np.ndarray):
        val = val.flat[0] if val.size else np.nan
    try:
        out = float(val)
        return out if np.isfinite(out) else np.nan
    except (TypeError, ValueError):
        return np.nan


def fmt_inr(val, dec: int = 2) -> str:
    v = num(val)
    return f"₹{v:,.{dec}f}" if pd.notna(v) else "—"


def fmt_cr(val, dec: int = 0) -> str:
    v = num(val)
    return f"₹{v / 1e7:,.{dec}f} Cr" if pd.notna(v) else "—"


def fmt_pct(val, already_pct: bool = False) -> str:
    v = num(val)
    if pd.isna(v):
        return "—"
    if not already_pct:
        v *= 100.0
    return f"{v:,.2f}%"


def fmt_div_yield(val) -> str:
    """Yahoo Finance returns Indian dividendYield either as 0.015 or already as 1.50."""
    v = num(val)
    if pd.isna(v) or v <= 0:
        return "—"
    pct = v * 100.0 if v < 0.25 else v
    return f"{pct:,.2f}%"


def fmt_num(val, dec: int = 2) -> str:
    v = num(val)
    return f"{v:,.{dec}f}" if pd.notna(v) else "—"


def style_chart(fig: go.Figure, height: int = 395, legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor="#0d1117",
        plot_bgcolor="#090c11",
        hovermode="x unified",
        showlegend=legend,
        font=dict(family="JetBrains Mono, monospace", size=10.5, color="#7d899c"),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)"),
        margin=dict(l=6, r=6, t=18, b=8),
        hoverlabel=dict(bgcolor="#07090d", bordercolor="#38bdf8", font=dict(family="JetBrains Mono, monospace", size=11, color="#f8fafc")),
        transition=dict(duration=260, easing="cubic-in-out"),
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.04)", zeroline=False)
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.04)", zeroline=False)
    return fig


def get_ist_status() -> str:
    ist = datetime.utcnow() + pd.Timedelta(hours=5, minutes=30)
    mins = ist.hour * 60 + ist.minute
    sess = "NSE CLOSED" if ist.weekday() >= 5 else ("NSE LIVE" if 555 <= mins <= 930 else "AFTER-HOURS")
    return f"{sess} · {ist.strftime('%d %b %H:%M')} IST"


# ------------------------------------------------------------------------------
# 4. Cached Telemetry Loaders
# ------------------------------------------------------------------------------
@st.cache_data(ttl=300, show_spinner=False)
def get_history(ticker: str, period: str = "5y") -> pd.DataFrame:
    try:
        df = yf.download(ticker, period=period, interval="1d", auto_adjust=True, progress=False, threads=False)
        if df is None or df.empty:
            return pd.DataFrame()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.loc[:, ~pd.Index(df.columns).duplicated()].copy()

        close = pd.to_numeric(df["Close"], errors="coerce")
        df["EMA 20"] = close.ewm(span=20, adjust=False).mean()
        df["DMA 50"] = close.rolling(50).mean()
        df["DMA 200"] = close.rolling(200).mean()

        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        df["RSI 14"] = 100.0 - (100.0 / (1.0 + gain / loss.replace(0, np.nan)))

        if "High" in df.columns and "Low" in df.columns:
            high = pd.to_numeric(df["High"], errors="coerce")
            low = pd.to_numeric(df["Low"], errors="coerce")
            prev = close.shift(1)
            tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
            df["ATR 14"] = tr.rolling(14).mean()
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=900, show_spinner=False)
def get_bundle(ticker: str) -> dict:
    try:
        t = yf.Ticker(ticker)
        return {
            "info": t.info or {},
            "income": t.financials if t.financials is not None else pd.DataFrame(),
            "q_income": t.quarterly_financials if t.quarterly_financials is not None else pd.DataFrame(),
            "balance": t.balance_sheet if t.balance_sheet is not None else pd.DataFrame(),
            "cashflow": t.cashflow if t.cashflow is not None else pd.DataFrame(),
        }
    except Exception:
        return {"info": {}, "income": pd.DataFrame(), "q_income": pd.DataFrame(), "balance": pd.DataFrame(), "cashflow": pd.DataFrame()}


@st.cache_data(ttl=600, show_spinner=False)
def get_news_wire(company_name: str) -> list[dict]:
    out = []
    try:
        q = urllib.parse.quote(f"{company_name} NSE BSE stock")
        url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            root = ET.fromstring(resp.read())
        for item in root.findall(".//item")[:10]:
            title = html.unescape(item.findtext("title") or "").strip()
            link = item.findtext("link") or ""
            pub = (item.findtext("pubDate") or "")[:16]
            src_el = item.find("source")
            src = src_el.text if src_el is not None and src_el.text else "WIRE"
            toks = set(re.findall(r"[a-z]+", title.lower()))
            b_u, b_d = len(toks & BULL_WORDS), len(toks & BEAR_WORDS)
            tag = "BULL" if b_u > b_d else ("BEAR" if b_d > b_u else "NEUT")
            if title:
                out.append({"title": title, "source": src, "date": pub, "link": link, "tag": tag})
    except Exception:
        pass
    return out


def get_openai_key() -> str:
    try:
        k = st.secrets.get("OPENAI_API_KEY", "")
    except Exception:
        k = ""
    return (k or os.environ.get("OPENAI_API_KEY", "")).strip()


# ------------------------------------------------------------------------------
# 5. Financial Statement & Analytics Engines
# ------------------------------------------------------------------------------
def extract_series(df: pd.DataFrame, names: list[str]) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)
    for n in names:
        if n in df.index:
            s = pd.to_numeric(df.loc[n], errors="coerce").dropna().sort_index()
            if not s.empty:
                return s
    return pd.Series(dtype=float)


def format_crores_table(df: pd.DataFrame, row_spec: list[tuple[str, list[str], bool]]) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    cols = sorted(df.columns)
    labels = [c.strftime("%b %Y") if hasattr(c, "strftime") else str(c)[:10] for c in cols]
    rows = []
    for disp, keys, to_cr in row_spec:
        found = None
        for k in keys:
            if k in df.index:
                found = df.loc[k, cols]
                break
        if found is not None:
            r = {"Particulars (₹ Cr)": disp}
            for lbl, val in zip(labels, found.values):
                v = num(val)
                r[lbl] = "—" if pd.isna(v) else (f"{v / 1e7:,.0f}" if to_cr else f"{v:,.2f}")
            rows.append(r)
    return pd.DataFrame(rows)


def compute_roce(info: dict, inc: pd.DataFrame, bs: pd.DataFrame) -> float:
    ebit = extract_series(inc, ["EBIT", "Operating Income"])
    assets = extract_series(bs, ["Total Assets"])
    curr_liab = extract_series(bs, ["Current Liabilities"])
    if not ebit.empty and not assets.empty:
        cap = assets.iloc[-1] - (curr_liab.iloc[-1] if not curr_liab.empty else 0.0)
        if cap > 0:
            return (ebit.iloc[-1] / cap) * 100.0
    roa = num(info.get("returnOnAssets"))
    return roa * 100.0 if pd.notna(roa) else np.nan


def compute_piotroski(inc: pd.DataFrame, bs: pd.DataFrame, cf: pd.DataFrame) -> tuple[int, int, pd.DataFrame]:
    ni = extract_series(inc, ["Net Income", "Net Income Common Stockholders"])
    ocf = extract_series(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
    ast = extract_series(bs, ["Total Assets"])
    ltd = extract_series(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
    ca = extract_series(bs, ["Current Assets"])
    cl = extract_series(bs, ["Current Liabilities"])
    sh = extract_series(bs, ["Ordinary Shares Number", "Share Issued"])
    rev = extract_series(inc, ["Total Revenue", "Operating Revenue"])
    gp = extract_series(inc, ["Gross Profit"])

    score, total, checks = 0, 0, []

    def chk(label: str, ok: bool | None):
        nonlocal score, total
        if ok is None:
            checks.append({"F-Score Criterion": label, "Result": "N/A"})
        else:
            total += 1
            score += int(ok)
            checks.append({"F-Score Criterion": label, "Result": "PASS (+1)" if ok else "FAIL (0)"})

    chk("1. Positive Net Income", bool(ni.iloc[-1] > 0) if len(ni) >= 1 else None)
    chk("2. Positive Operating Cash Flow", bool(ocf.iloc[-1] > 0) if len(ocf) >= 1 else None)
    chk("3. Rising Return on Assets (YoY)", bool((ni.iloc[-1] / ast.iloc[-1]) > (ni.iloc[-2] / ast.iloc[-2])) if len(ni) >= 2 and len(ast) >= 2 and ast.iloc[-1] > 0 and ast.iloc[-2] > 0 else None)
    chk("4. Cash Quality (OCF > Net Income)", bool(ocf.iloc[-1] > ni.iloc[-1]) if len(ocf) >= 1 and len(ni) >= 1 else None)
    chk("5. Declining Long-Term Leverage", bool((ltd.iloc[-1] / ast.iloc[-1]) <= (ltd.iloc[-2] / ast.iloc[-2])) if len(ltd) >= 2 and len(ast) >= 2 and ast.iloc[-1] > 0 and ast.iloc[-2] > 0 else None)
    chk("6. Improving Current Liquidity", bool((ca.iloc[-1] / cl.iloc[-1]) > (ca.iloc[-2] / cl.iloc[-2])) if len(ca) >= 2 and len(cl) >= 2 and cl.iloc[-1] > 0 and cl.iloc[-2] > 0 else None)
    chk("7. No Equity Share Dilution", bool(sh.iloc[-1] <= sh.iloc[-2] * 1.005) if len(sh) >= 2 else None)
    chk("8. Expanding Gross Margin (YoY)", bool((gp.iloc[-1] / rev.iloc[-1]) > (gp.iloc[-2] / rev.iloc[-2])) if len(gp) >= 2 and len(rev) >= 2 and rev.iloc[-1] > 0 and rev.iloc[-2] > 0 else None)
    chk("9. Higher Asset Turnover (YoY)", bool((rev.iloc[-1] / ast.iloc[-1]) > (rev.iloc[-2] / ast.iloc[-2])) if len(rev) >= 2 and len(ast) >= 2 and ast.iloc[-1] > 0 and ast.iloc[-2] > 0 else None)
    return score, total, pd.DataFrame(checks)


def generate_pros_cons(info: dict, roce_val: float) -> tuple[list[str], list[str]]:
    pros, cons = [], []
    de, roe, pe, pb, fcf = num(info.get("debtToEquity")), num(info.get("returnOnEquity")), num(info.get("trailingPE")), num(info.get("priceToBook")), num(info.get("freeCashflow"))
    if pd.notna(de):
        if de < 15:
            pros.append("Virtually debt-free capital structure.")
        elif de > 130:
            cons.append(f"Elevated leverage (Debt/Equity {de / 100:.2f}x).")
    if pd.notna(roe):
        if roe >= 0.16:
            pros.append(f"Strong Return on Equity ({roe * 100:.1f}%).")
        elif roe < 0.08:
            cons.append(f"Subdued Return on Equity ({roe * 100:.1f}%).")
    if pd.notna(roce_val) and roce_val >= 18.0:
        pros.append(f"High capital efficiency (ROCE {roce_val:.1f}%).")
    if pd.notna(fcf) and fcf > 0:
        pros.append(f"Positive Free Cash Flow ({fmt_cr(fcf)}).")
    if pd.notna(pe) and pe > 55:
        cons.append(f"Rich earnings multiple ({pe:.1f}x trailing P/E).")
    if pd.notna(pb) and pb > 7.5:
        cons.append(f"Trading at {pb:.1f}x Book Value.")
    if not pros:
        pros.append("Established exchange-listed enterprise with regular disclosures.")
    if not cons:
        cons.append("No material balance-sheet red flags triggered.")
    return pros[:3], cons[:3]


# ------------------------------------------------------------------------------
# 6. Top Command Bar + Instant Watchlist Strip (Single-Line Clean HTML)
# ------------------------------------------------------------------------------
if "active_ticker" not in st.session_state:
    st.session_state["active_ticker"] = "RELIANCE.NS"

top_c1, top_c2, top_c3, top_c4 = st.columns([2.2, 1.2, 1.2, 1.9])
with top_c1:
    topbar_html = (
        f'<div class="inst-topbar">'
        f'<div class="inst-brand-wrap">'
        f'{BRAND_SVG}'
        f'<span class="inst-wordmark">EQUITYLENS</span>'
        f'<span class="inst-submark"><span class="status-dot"></span>{get_ist_status()}</span>'
        f'</div></div>'
    )
    st.markdown(topbar_html, unsafe_allow_html=True)

with top_c2:
    preset_names = list(NSE_STOCKS.keys())
    cur_idx = list(NSE_STOCKS.values()).index(st.session_state["active_ticker"]) if st.session_state["active_ticker"] in NSE_STOCKS.values() else 0
    picked_name = st.selectbox("Select Stock", preset_names, index=cur_idx, label_visibility="collapsed")
    if NSE_STOCKS[picked_name] != st.session_state["active_ticker"] and not st.session_state.get("custom_override"):
        st.session_state["active_ticker"] = NSE_STOCKS[picked_name]

with top_c3:
    custom_in = st.text_input("Ticker Search", placeholder="Symbol + Enter (e.g. HAL.NS)", label_visibility="collapsed")
    if custom_in.strip():
        st.session_state["active_ticker"] = custom_in.strip().upper()
        st.session_state["custom_override"] = True
    else:
        st.session_state["custom_override"] = False

with top_c4:
    qw_cols = st.columns(4)
    quick_picks = [("RELIANCE", "RELIANCE.NS"), ("TCS", "TCS.NS"), ("HDFC", "HDFCBANK.NS"), ("HAL", "HAL.NS")]
    for idx_q, (q_lbl, q_sym) in enumerate(quick_picks):
        if qw_cols[idx_q].button(q_lbl, key=f"top_q_{q_sym}", use_container_width=True):
            st.session_state["active_ticker"] = q_sym
            st.session_state["custom_override"] = False
            st.rerun()

ticker = st.session_state["active_ticker"]

# 8-Asset Global Macro Strip
tape_html = []
for lbl, sym, pfx in MACRO_STRIP:
    mh = get_history(sym, "5d")
    if not mh.empty and len(mh) >= 2:
        vn, vp = num(mh["Close"].iloc[-1]), num(mh["Close"].iloc[-2])
        chg = ((vn / vp) - 1.0) * 100.0 if vp else 0.0
        clr = "#10b981" if chg >= 0 else "#f43f5e"
        tape_html.append(f'<div class="macro-cell"><div class="macro-k">{lbl}</div><div class="macro-v">{pfx}{vn:,.2f} <span style="color:{clr};font-size:0.66rem;">{chg:+.2f}%</span></div></div>')
    else:
        tape_html.append(f'<div class="macro-cell"><div class="macro-k">{lbl}</div><div class="macro-v">—</div></div>')
st.markdown(f'<div class="macro-grid">{"".join(tape_html)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------------------
# 7. Primary Security Telemetry & 1-Click Desk Navigation
# ------------------------------------------------------------------------------
with st.spinner(f"Loading telemetry for {ticker}..."):
    bundle = get_bundle(ticker)
    hist_5y = get_history(ticker, "5y")

info = bundle["info"]
inc_df, q_inc_df, bs_df, cf_df = bundle["income"], bundle["q_income"], bundle["balance"], bundle["cashflow"]

if hist_5y.empty or "Close" not in hist_5y.columns:
    st.error(f"Security not found: **{ticker}**. Append `.NS` for NSE or `.BO` for BSE.")
    st.stop()

prices_5y = pd.to_numeric(hist_5y["Close"], errors="coerce").dropna()
cmp = num(prices_5y.iloc[-1])
prev_cmp = num(prices_5y.iloc[-2]) if len(prices_5y) >= 2 else cmp
chg_1d = ((cmp / prev_cmp) - 1.0) * 100.0 if prev_cmp else 0.0
company_name = info.get("longName") or info.get("shortName") or ticker
roce_pct = compute_roce(info, inc_df, bs_df)
f_score, f_total, f_table = compute_piotroski(inc_df, bs_df, cf_df)
pros_list, cons_list = generate_pros_cons(info, roce_pct)

hdr_l, hdr_r = st.columns([1.6, 2.2])
with hdr_l:
    c_hex = "#10b981" if chg_1d >= 0 else "#f43f5e"
    sec_hdr_html = (
        f'<div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;padding:2px 0;">'
        f'<span style="font-family:Inter,sans-serif;font-size:1.22rem;font-weight:700;color:#f8fafc;">{html.escape(company_name)}</span>'
        f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:0.82rem;color:#38bdf8;font-weight:600;">{ticker}</span>'
        f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:1.26rem;font-weight:700;color:#f8fafc;">{fmt_inr(cmp)}</span>'
        f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:0.80rem;font-weight:600;color:{c_hex};">{chg_1d:+.2f}%</span>'
        f'</div>'
    )
    st.markdown(sec_hdr_html, unsafe_allow_html=True)

with hdr_r:
    active_view = st.segmented_control(
        "Desk Module",
        [
            "DES+GP Cockpit",
            "FA Financials",
            "RV+EQS Screener",
            "DCF+RISK Quant",
            "PORT+MACRO Desk",
            "NEWS+AI Intel",
        ],
        default="DES+GP Cockpit",
        label_visibility="collapsed",
    )


# ==============================================================================
# VIEW 1: DES + GP COCKPIT (Price + Technicals Left | Ratios + Pros/Cons Right)
# ==============================================================================
if active_view == "DES+GP Cockpit":
    left_pane, right_pane = st.columns([1.48, 1], gap="medium")

    with left_pane:
        c_tf, c_mode, c_ov = st.columns([1.2, 1.1, 1.4])
        with c_tf:
            tf = st.segmented_control("TF", ["1M", "6M", "1Y", "3Y", "5Y"], default="1Y", label_visibility="collapsed")
        with c_mode:
            cmode = st.segmented_control("Mode", ["Candles", "Line + Fib"], default="Candles", label_visibility="collapsed")
        with c_ov:
            show_rsi = st.toggle("RSI (14) Oscillator", value=True)

        d_map = {"1M": 22, "6M": 126, "1Y": 252, "3Y": 756, "5Y": len(hist_5y)}
        gdf = hist_5y.tail(d_map[tf]).copy()

        fig = make_subplots(rows=2 if show_rsi else 1, cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=[0.73, 0.27] if show_rsi else [1.0])
        if cmode == "Candles" and all(c in gdf.columns for c in ["Open", "High", "Low", "Close"]):
            fig.add_trace(
                go.Candlestick(
                    x=gdf.index,
                    open=gdf["Open"],
                    high=gdf["High"],
                    low=gdf["Low"],
                    close=gdf["Close"],
                    name="OHLC",
                    increasing_line_color="#10b981",
                    decreasing_line_color="#f43f5e",
                ),
                row=1,
                col=1,
            )
        else:
            fig.add_trace(go.Scatter(x=gdf.index, y=gdf["Close"], name="Close", line=dict(color="#38bdf8", width=2.1), fill="tozeroy", fillcolor="rgba(56,189,248,0.07)"), row=1, col=1)
            hi_p, lo_p = float(gdf["Close"].max()), float(gdf["Close"].min())
            for fr, fl in [(0.382, "38.2%"), (0.5, "50%"), (0.618, "61.8%")]:
                lvl = hi_p - fr * (hi_p - lo_p)
                fig.add_hline(y=lvl, line_dash="dot", line_color="#64748b", annotation_text=f"Fib {fl}: ₹{lvl:,.0f}", row=1, col=1)

        if "DMA 50" in gdf.columns:
            fig.add_trace(go.Scatter(x=gdf.index, y=gdf["DMA 50"], name="50 DMA", line=dict(color="#38bdf8", width=1.3)), row=1, col=1)
        if "DMA 200" in gdf.columns:
            fig.add_trace(go.Scatter(x=gdf.index, y=gdf["DMA 200"], name="200 DMA", line=dict(color="#10b981", width=1.3)), row=1, col=1)

        if show_rsi and "RSI 14" in gdf.columns:
            fig.add_trace(go.Scatter(x=gdf.index, y=gdf["RSI 14"], name="RSI 14", line=dict(color="#94a3b8", width=1.4)), row=2, col=1)
            fig.add_hline(y=70, line_dash="dot", line_color="#f43f5e", row=2, col=1)
            fig.add_hline(y=30, line_dash="dot", line_color="#10b981", row=2, col=1)

        fig.update_layout(xaxis_rangeslider_visible=False)
        st.plotly_chart(style_chart(fig, height=405, legend=True), use_container_width=True, key="cockpit_gp_chart")

    with right_pane:
        de_raw = num(info.get("debtToEquity"))
        de_str = f"{de_raw / 100.0:.2f}" if pd.notna(de_raw) else "—"
        ratios_12 = [
            ("Mkt Cap", fmt_cr(info.get("marketCap"))),
            ("Stock P/E", fmt_num(info.get("trailingPE"), 1)),
            ("ROCE %", f"{roce_pct:.1f}%" if pd.notna(roce_pct) else "—"),
            ("ROE %", fmt_pct(info.get("returnOnEquity"))),
            ("Book Val", fmt_inr(info.get("bookValue"), 0)),
            ("Div Yield", fmt_div_yield(info.get("dividendYield"))),
            ("Debt / Eq", de_str),
            ("Op Margin", fmt_pct(info.get("operatingMargins"))),
            ("EV/EBITDA", fmt_num(info.get("enterpriseToEbitda"), 1)),
            ("Free CF", fmt_cr(info.get("freeCashflow"))),
            ("F-Score", f"{f_score}/{f_total}"),
            ("RSI (14)", fmt_num(hist_5y["RSI 14"].iloc[-1], 1) if "RSI 14" in hist_5y.columns else "—"),
        ]
        kv_cards = "".join(f'<div class="ratio-cell"><span class="ratio-k">{k}</span><span class="ratio-v">{v}</span></div>' for k, v in ratios_12)

        lo52, hi52 = num(info.get("fiftyTwoWeekLow")), num(info.get("fiftyTwoWeekHigh"))
        pos_52 = min(max((cmp - lo52) / (hi52 - lo52) * 100.0, 0.0), 100.0) if (pd.notna(lo52) and pd.notna(hi52) and hi52 > lo52) else 50.0

        snap_html = (
            f'<div class="desk-card" style="margin-bottom:8px;">'
            f'<div class="desk-title"><span>FUNDAMENTAL SNAPSHOT</span><span>{html.escape(str(info.get("sector", "EQUITY")))}</span></div>'
            f'<div class="ratio-matrix">{kv_cards}</div>'
            f'<div style="margin-top:9px;">'
            f'<div style="display:flex;justify-content:space-between;font-family:\'JetBrains Mono\',monospace;font-size:0.66rem;color:#7d899c;margin-bottom:3px;">'
            f'<span>52W LOW: {fmt_inr(lo52, 0)}</span>'
            f'<span style="color:#38bdf8;">52W POS: {pos_52:.0f}%</span>'
            f'<span>52W HIGH: {fmt_inr(hi52, 0)}</span>'
            f'</div>'
            f'<div style="width:100%;height:5px;background:#1a2230;border-radius:3px;">'
            f'<div style="width:{pos_52}%;height:5px;background:linear-gradient(90deg,#64748b,#38bdf8,#10b981);border-radius:3px;"></div>'
            f'</div></div></div>'
        )
        st.markdown(snap_html, unsafe_allow_html=True)

        p_c1, p_c2 = st.columns(2, gap="small")
        with p_c1:
            li_p = "".join(f"<li style='margin-bottom:4px;'>{html.escape(x)}</li>" for x in pros_list)
            st.markdown(f'<div class="desk-card" style="border-top:2px solid #10b981;"><div class="desk-title" style="color:#10b981;">STRENGTHS</div><ul style="padding-left:15px;font-size:0.75rem;color:#cbd5e1;margin:0;">{li_p}</ul></div>', unsafe_allow_html=True)
        with p_c2:
            li_c = "".join(f"<li style='margin-bottom:4px;'>{html.escape(x)}</li>" for x in cons_list)
            st.markdown(f'<div class="desk-card" style="border-top:2px solid #f43f5e;"><div class="desk-title" style="color:#f43f5e;">RISK FACTORS</div><ul style="padding-left:15px;font-size:0.75rem;color:#cbd5e1;margin:0;">{li_c}</ul></div>', unsafe_allow_html=True)


# ==============================================================================
# VIEW 2: FA FINANCIALS (Quarters, P&L, Balance Sheet, Cash Flow, F-Score)
# ==============================================================================
elif active_view == "FA Financials":
    fa_mode = st.segmented_control(
        "Statement",
        ["Quarterly Results (₹ Cr)", "Annual P&L (₹ Cr)", "Balance Sheet (₹ Cr)", "Cash Flows (₹ Cr)", "Piotroski F-Score"],
        default="Quarterly Results (₹ Cr)",
        label_visibility="collapsed",
    )

    pnl_spec = [
        ("Sales +", ["Total Revenue", "Operating Revenue"], True),
        ("Expenses +", ["Total Expenses", "Cost Of Revenue"], True),
        ("Operating Profit", ["Operating Income", "EBIT"], True),
        ("Other Income", ["Other Non Operating Income Expenses", "Other Income Expense"], True),
        ("Interest", ["Interest Expense", "Interest Expense Non Operating"], True),
        ("Depreciation", ["Reconciled Depreciation", "Depreciation And Amortization"], True),
        ("Profit Before Tax", ["Pretax Income"], True),
        ("Tax", ["Tax Provision"], True),
        ("Net Profit +", ["Net Income", "Net Income Common Stockholders"], True),
        ("EPS (₹)", ["Diluted EPS", "Basic EPS"], False),
    ]

    if fa_mode == "Quarterly Results (₹ Cr)":
        st.dataframe(format_crores_table(q_inc_df, pnl_spec), use_container_width=True, hide_index=True, height=380)
    elif fa_mode == "Annual P&L (₹ Cr)":
        st.dataframe(format_crores_table(inc_df, pnl_spec), use_container_width=True, hide_index=True, height=380)
    elif fa_mode == "Balance Sheet (₹ Cr)":
        bs_spec = [
            ("Equity Capital", ["Common Stock", "Capital Stock"], True),
            ("Reserves", ["Retained Earnings", "Additional Paid In Capital"], True),
            ("Borrowings +", ["Total Debt", "Long Term Debt"], True),
            ("Other Liabilities", ["Current Liabilities"], True),
            ("Total Liabilities", ["Total Liabilities Net Minority Interest", "Total Assets"], True),
            ("Fixed Assets", ["Net PPE", "Gross PPE"], True),
            ("Investments", ["Investments And Advances", "Long Term Equity Investment"], True),
            ("Current Assets", ["Current Assets"], True),
            ("Total Assets", ["Total Assets"], True),
        ]
        st.dataframe(format_crores_table(bs_df, bs_spec), use_container_width=True, hide_index=True, height=380)
    elif fa_mode == "Cash Flows (₹ Cr)":
        cf_spec = [
            ("Cash from Operating Activity +", ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], True),
            ("Cash from Investing Activity +", ["Investing Cash Flow", "Cash Flow From Continuing Investing Activities"], True),
            ("Cash from Financing Activity +", ["Financing Cash Flow", "Cash Flow From Continuing Financing Activities"], True),
            ("Free Cash Flow / Net Change", ["Free Cash Flow", "Changes In Cash"], True),
        ]
        st.dataframe(format_crores_table(cf_df, cf_spec), use_container_width=True, hide_index=True, height=300)
    else:
        f_l, f_r = st.columns([1, 2.4])
        with f_l:
            st.metric("PIOTROSKI F-SCORE", f"{f_score} / {f_total}", "INSTITUTIONAL GRADE" if f_score >= 7 else ("MODERATE" if f_score >= 4 else "WEAK"))
        with f_r:
            st.dataframe(f_table, use_container_width=True, hide_index=True, height=350)


# ==============================================================================
# VIEW 3: RV + EQS PEERS & LIVE STOCK SCREENER
# ==============================================================================
elif active_view == "RV+EQS Screener":
    rv_col, eqs_col = st.columns([1.15, 1], gap="medium")

    with rv_col:
        st.markdown("##### SECTOR PEER BENCHMARK")
        peers = list(dict.fromkeys([ticker] + PEER_MAP.get(ticker, ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"])))[:6]
        p_rows = []
        for s in peers:
            pi = info if s == ticker else get_bundle(s)["info"]
            p_rows.append(
                {
                    "Ticker": s.replace(".NS", ""),
                    "CMP ₹": round(num(pi.get("currentPrice") or pi.get("regularMarketPrice")), 1),
                    "P/E": round(num(pi.get("trailingPE")), 1) if pd.notna(num(pi.get("trailingPE"))) else None,
                    "ROE %": round(num(pi.get("returnOnEquity")) * 100.0, 1) if pd.notna(num(pi.get("returnOnEquity"))) else None,
                    "OPM %": round(num(pi.get("operatingMargins")) * 100.0, 1) if pd.notna(num(pi.get("operatingMargins"))) else None,
                    "MktCap Cr": round(num(pi.get("marketCap")) / 1e7, 0) if pd.notna(num(pi.get("marketCap"))) else None,
                }
            )
        st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True, height=275)

    with eqs_col:
        st.markdown("##### MULTI-FACTOR NSE SCREENER")
        s1, s2, s3 = st.columns([1, 1, 0.9])
        max_pe = s1.slider("Max P/E", 15, 100, 50, 5)
        min_roe = s2.slider("Min ROE %", 0, 35, 14, 2)
        run_eqs = s3.button("RUN SCREEN", use_container_width=True)

        if run_eqs or "eqs_fast" not in st.session_state:
            out_s = []
            for nm, sym in list(NSE_STOCKS.items())[:14]:
                bi = get_bundle(sym)["info"]
                pe_v = num(bi.get("trailingPE"))
                roe_v = num(bi.get("returnOnEquity")) * 100.0 if pd.notna(num(bi.get("returnOnEquity"))) else np.nan
                if (pd.isna(pe_v) or pe_v <= max_pe) and (pd.isna(roe_v) or roe_v >= min_roe):
                    out_s.append({"Stock": sym.replace(".NS", ""), "P/E": round(pe_v, 1) if pd.notna(pe_v) else None, "ROE %": round(roe_v, 1) if pd.notna(roe_v) else None})
            st.session_state["eqs_fast"] = pd.DataFrame(out_s)
        st.dataframe(st.session_state["eqs_fast"], use_container_width=True, hide_index=True, height=245)


# ==============================================================================
# VIEW 4: DCF + RISK QUANT ENGINE
# ==============================================================================
elif active_view == "DCF+RISK Quant":
    dcf_c, risk_c = st.columns(2, gap="medium")

    with dcf_c:
        st.markdown("##### DCF INTRINSIC SENSITIVITY")
        d1, d2, d3 = st.columns(3)
        g_rate = d1.slider("5Y FCF Growth %", 2.0, 30.0, 12.0, 1.0)
        wacc_r = d2.slider("WACC %", 8.0, 18.0, 12.0, 0.5)
        tg_r = d3.slider("Terminal %", 2.0, 6.5, 4.5, 0.5)

        def_fcf = max(num(info.get("freeCashflow")), 1e9) if pd.notna(num(info.get("freeCashflow"))) else 1e9
        def_sh = max(num(info.get("sharesOutstanding")), 1e6) if pd.notna(num(info.get("sharesOutstanding"))) else 1e9
        net_cash = (num(info.get("totalCash")) if pd.notna(num(info.get("totalCash"))) else 0.0) - (num(info.get("totalDebt")) if pd.notna(num(info.get("totalDebt"))) else 0.0)

        def dcf_ps(w_pct: float, t_pct: float) -> float:
            w, t = w_pct / 100.0, t_pct / 100.0
            proj = [def_fcf * ((1.0 + g_rate / 100.0) ** y) for y in range(1, 6)]
            pv = sum(c / ((1.0 + w) ** y) for y, c in enumerate(proj, 1))
            tv = (proj[-1] * (1.0 + t) / max(w - t, 0.01)) / ((1.0 + w) ** 5)
            return max((pv + tv + net_cash) / def_sh, 0.0)

        fair_v = dcf_ps(wacc_r, tg_r)
        st.metric("INTRINSIC FAIR VALUE", fmt_inr(fair_v), f"{((fair_v / cmp) - 1) * 100:+.1f}% vs CMP")

        wg = [wacc_r - 1.5, wacc_r - 0.75, wacc_r, wacc_r + 0.75, wacc_r + 1.5]
        tg_grid = [tg_r - 1.0, tg_r - 0.5, tg_r, tg_r + 0.5, tg_r + 1.0]
        zm = [[dcf_ps(wi, ti) for ti in tg_grid] for wi in wg]
        tm = [[f"₹{val:,.0f}" for val in row] for row in zm]
        hm = go.Figure(go.Heatmap(z=zm, x=[f"TG {t:.1f}%" for t in tg_grid], y=[f"W {w:.1f}%" for w in wg], text=tm, texttemplate="%{text}", colorscale=["#3b0d16", "#0d1117", "#064e3b"], showscale=False))
        st.plotly_chart(style_chart(hm, height=230, legend=False), use_container_width=True, key="cockpit_dcf_hm")

    with risk_c:
        st.markdown("##### MONTE CARLO GBM & TAIL RISK")
        rets = prices_5y.pct_change().dropna()
        ann_vol = rets.std() * np.sqrt(252.0)
        sharpe = ((rets.mean() - 0.068 / 252.0) / rets.std() * np.sqrt(252.0)) if rets.std() > 0 else 0.0
        dd = ((1.0 + rets).cumprod() / (1.0 + rets).cumprod().cummax() - 1.0).min()

        r1, r2, r3 = st.columns(3)
        r1.metric("ANNUAL VOL", fmt_pct(ann_vol))
        r2.metric("SHARPE", fmt_num(sharpe))
        r3.metric("MAX DRAWDOWN", fmt_pct(dd))

        rng = np.random.default_rng(42)
        shocks = rng.normal(0.0, 1.0, size=(252, 500))
        paths = cmp * np.vstack([np.ones((1, 500)), np.cumprod(np.exp((float(rets.mean()) - 0.5 * float(rets.std()) ** 2) + float(rets.std()) * shocks), axis=0)])
        p10, p50, p90 = np.percentile(paths, 10, axis=1), np.percentile(paths, 50, axis=1), np.percentile(paths, 90, axis=1)
        xd = np.arange(253)

        mc = go.Figure()
        mc.add_trace(go.Scatter(x=xd, y=p90, name="P90 Bull", line=dict(color="#10b981", dash="dot")))
        mc.add_trace(go.Scatter(x=xd, y=p50, name="P50 Median", line=dict(color="#38bdf8", width=2.2)))
        mc.add_trace(go.Scatter(x=xd, y=p10, name="P10 Bear", line=dict(color="#f43f5e", dash="dot")))
        st.plotly_chart(style_chart(mc, height=290, legend=True), use_container_width=True, key="cockpit_mc_chart")


# ==============================================================================
# VIEW 5: PORT + MACRO DESK
# ==============================================================================
elif active_view == "PORT+MACRO Desk":
    pt_c, mc_c = st.columns([1.2, 1], gap="medium")

    with pt_c:
        st.markdown("##### PORTFOLIO BLOTTER & ATR POSITION SIZER")
        if "cockpit_port" not in st.session_state:
            st.session_state["cockpit_port"] = [
                {"Ticker": "RELIANCE.NS", "Qty": 20, "Avg": 1280.0},
                {"Ticker": "TCS.NS", "Qty": 10, "Avg": 3850.0},
                {"Ticker": "HDFCBANK.NS", "Qty": 25, "Avg": 1650.0},
            ]
        b_rows = []
        for item in st.session_state["cockpit_port"]:
            hi = hist_5y if item["Ticker"] == ticker else get_history(item["Ticker"], "1mo")
            ltp = num(hi["Close"].iloc[-1]) if not hi.empty else item["Avg"]
            pnl = (ltp - item["Avg"]) * item["Qty"]
            b_rows.append({"Stock": item["Ticker"].replace(".NS", ""), "Qty": item["Qty"], "Avg ₹": item["Avg"], "LTP ₹": round(ltp, 1), "P&L ₹": round(pnl, 0)})
        st.dataframe(pd.DataFrame(b_rows), use_container_width=True, hide_index=True, height=200)

        atr_v = num(hist_5y["ATR 14"].iloc[-1]) if "ATR 14" in hist_5y.columns else cmp * 0.025
        stop_d = 2.0 * atr_v if pd.notna(atr_v) and atr_v > 0 else cmp * 0.05
        a1, a2 = st.columns(2)
        a1.metric("2×ATR STOP LOSS", fmt_inr(max(cmp - stop_d, 0.0)))
        a2.metric("SIZE (₹5L @ 1% RISK)", f"{int(5000 / max(stop_d, 1.0)):,} sh")

    with mc_c:
        st.markdown("##### CROSS-ASSET CORRELATION MATRIX")
        m_dict = {}
        for lbl, sym, _ in MACRO_STRIP[:6]:
            mh = get_history(sym, "1y")
            if not mh.empty:
                m_dict[lbl] = pd.to_numeric(mh["Close"], errors="coerce").dropna()
        if len(m_dict) >= 3:
            corr = pd.DataFrame(m_dict).ffill().dropna().pct_change().dropna().corr()
            chm = go.Figure(go.Heatmap(z=corr.values, x=corr.columns, y=corr.index, text=np.round(corr.values, 2), texttemplate="%{text}", colorscale=["#881337", "#0d1117", "#0369a1"], zmin=-1, zmax=1, showscale=False))
            st.plotly_chart(style_chart(chm, height=320, legend=False), use_container_width=True, key="cockpit_macro_corr")


# ==============================================================================
# VIEW 6: NEWS + AI INTELLIGENCE
# ==============================================================================
elif active_view == "NEWS+AI Intel":
    nw_c, ai_c = st.columns([1.15, 1], gap="medium")

    with nw_c:
        st.markdown("##### REAL-TIME NEWS & SENTIMENT WIRE")
        wire = get_news_wire(company_name)
        for art in wire[:5]:
            clr = "#10b981" if art["tag"] == "BULL" else ("#f43f5e" if art["tag"] == "BEAR" else "#38bdf8")
            card_html = (
                f'<div class="desk-card" style="padding:8px 12px;margin-bottom:6px;">'
                f'<span style="font-family:\'JetBrains Mono\',monospace;color:{clr};font-size:0.68rem;font-weight:700;">[{art["tag"]}]</span>'
                f'<span style="font-size:0.69rem;color:#7d899c;margin-left:6px;">{html.escape(art["source"])}</span>'
                f'<div style="font-size:0.80rem;font-weight:500;margin-top:2px;">'
                f'<a href="{art["link"]}" target="_blank" style="color:#f8fafc;text-decoration:none;">{html.escape(art["title"])} ↗</a>'
                f'</div></div>'
            )
            st.markdown(card_html, unsafe_allow_html=True)

    with ai_c:
        st.markdown("##### RESEARCH SYNTHESIS & VISION OCR")
        api_key = get_openai_key()
        q_in = st.text_input("Mandate", value=f"Provide an institutional investment brief on {company_name} ({ticker}).", label_visibility="collapsed")
        if st.button("SYNTHESIZE RESEARCH NOTE", use_container_width=True):
            if not api_key:
                st.warning("Configure `OPENAI_API_KEY` in `.streamlit/secrets.toml` to enable AI synthesis.")
            else:
                from openai import OpenAI

                client = OpenAI(api_key=api_key)
                pkt = {"company": company_name, "ticker": ticker, "cmp": cmp, "pe": info.get("trailingPE"), "roe": info.get("returnOnEquity"), "roce": roce_pct, "f_score": f"{f_score}/{f_total}", "pros": pros_list, "cons": cons_list}
                res = client.chat.completions.create(
                    model="gpt-4o-mini",
                    temperature=0.2,
                    messages=[
                        {"role": "system", "content": "You are a senior institutional equity analyst. Deliver a concise, bulleted 150-word research note."},
                        {"role": "user", "content": f"Data: {json.dumps(pkt, default=str)}\nTask: {q_in}"},
                    ],
                )
                st.markdown(res.choices[0].message.content)

        up_img = st.file_uploader("Upload chart or financial table screenshot", type=["png", "jpg", "jpeg", "webp"], label_visibility="collapsed")
        if up_img is not None and api_key:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)
            b64 = base64.b64encode(up_img.read()).decode("utf-8")
            vr = client.chat.completions.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": [{"type": "text", "text": f"Extract key levels & financial metrics for {company_name}:"}, {"type": "image_url", "image_url": {"url": f"data:{up_img.type};base64,{b64}"}}]}],
            )
            st.markdown(vr.choices[0].message.content)