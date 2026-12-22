from __future__ import annotations

import base64
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
import yfinance as yf

# =============================================================================
# EQUITYLENS — Research workspace for Indian equities
# UI direction: premium dark research terminal, charcoal surfaces, restrained electric-blue accent.
# Data: Yahoo Finance via yfinance (may be delayed / unavailable at times).
# =============================================================================

st.set_page_config(
    page_title="EquityLens — Equity Research",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# -----------------------------------------------------------------------------
# Design system
# -----------------------------------------------------------------------------
st.markdown(
    r"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@500;600;700;800&display=swap');

    :root {
        --canvas: #f4f6f8;
        --surface: #ffffff;
        --surface-soft: #f8fafc;
        --ink: #17212f;
        --ink-2: #344255;
        --muted: #738094;
        --line: #e4e9ef;
        --blue: #2463eb;
        --blue-soft: #edf3ff;
        --green: #13845b;
        --green-soft: #e9f7f0;
        --red: #cf4b55;
        --red-soft: #fff0f0;
        --shadow: 0 10px 30px rgba(24, 39, 58, .045);
    }

    html, body, [class*="css"] {
        font-family: 'DM Sans', sans-serif;
        color: var(--ink);
        -webkit-font-smoothing: antialiased;
        font-variant-numeric: tabular-nums;
    }
    .stApp { background: var(--canvas); }
    [data-testid="stHeader"] {
        background: rgba(244,246,248,.88);
        backdrop-filter: blur(12px);
    }
    [data-testid="stToolbar"] { right: 1rem; }
    footer, #MainMenu { visibility: hidden; }
    .block-container {
        max-width: 1480px;
        padding: 1.65rem clamp(1rem, 2vw, 2.2rem) 3rem !important;
    }

    /* Sidebar */
    [data-testid="stSidebar"] {
        background: #fbfcfe;
        border-right: 1px solid var(--line);
    }
    [data-testid="stSidebar"] > div:first-child { padding-top: 1.2rem; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { margin-bottom: .3rem; }
    [data-testid="stSidebar"] .stRadio > div { gap: .26rem; }
    [data-testid="stSidebar"] .stRadio label {
        padding: .48rem .62rem;
        border-radius: 9px;
        color: #536176;
        font-weight: 600;
        font-size: .91rem;
    }
    [data-testid="stSidebar"] .stRadio label:hover { background: #f0f4fa; }
    [data-testid="stSidebar"] .stRadio label p { font-size: .91rem; }

    /* Native widgets */
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
        border: 1px solid #d8e0ea !important;
        border-radius: 9px !important;
        background: #fff !important;
        color: #26364b !important;
        font-weight: 700 !important;
        padding: .58rem .9rem !important;
        transition: .18s ease !important;
        box-shadow: 0 1px 2px rgba(21,34,52,.03) !important;
    }
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
        border-color: #9bb8f4 !important;
        background: #f6f9ff !important;
        color: var(--blue) !important;
        transform: translateY(-1px);
    }
    .stTextInput input, .stNumberInput input, .stSelectbox [data-baseweb="select"],
    .stMultiSelect [data-baseweb="select"] {
        border-radius: 9px !important;
        border-color: #dce3ec !important;
        background: #fff !important;
    }
    .stTextInput input:focus, .stNumberInput input:focus { border-color: #8caef4 !important; }
    [data-testid="stMetric"] {
        background: transparent;
        border: 0;
        padding: 0;
    }
    [data-testid="stMetricLabel"] {
        color: var(--muted) !important;
        font-size: .76rem !important;
        font-weight: 700 !important;
        letter-spacing: .035em;
        text-transform: uppercase;
    }
    [data-testid="stMetricValue"] {
        color: var(--ink) !important;
        font-family: 'Manrope', sans-serif !important;
        font-weight: 800 !important;
        font-size: 1.55rem !important;
    }
    [data-testid="stMetricDelta"] { font-size: .78rem !important; }
    [data-testid="stDataFrame"], [data-testid="stTable"] {
        border: 1px solid var(--line);
        border-radius: 12px;
        overflow: hidden;
        background: white;
    }
    [data-testid="stPlotlyChart"] {
        border: 1px solid var(--line);
        border-radius: 14px;
        overflow: hidden;
        background: #fff;
        box-shadow: var(--shadow);
    }
    [data-testid="stVerticalBlock"] > div { min-width: 0; }
    hr { border-color: var(--line) !important; margin: 1.15rem 0 !important; }

    /* App components */
    .brand-lockup { display:flex; align-items:center; gap:11px; padding: 0 .15rem .7rem; }
    .brand-mark {
        width:38px; height:38px; border-radius:12px; display:flex; align-items:center;
        justify-content:center; color:#fff; font-size:19px; font-weight:800;
        background:linear-gradient(145deg,#3478fa,#1746b6);
        box-shadow:0 7px 16px rgba(36,99,235,.2);
    }
    .brand-name { font-family:'Manrope',sans-serif; font-size:1.03rem; font-weight:800; letter-spacing:.09em; color:#16243a; }
    .brand-sub { font-family:'DM Mono',monospace; font-size:.57rem; letter-spacing:.12em; color:#8793a4; margin-top:1px; }
    .sidebar-kicker { color:#9aa5b4; font-family:'DM Mono',monospace; font-size:.62rem; letter-spacing:.13em; text-transform:uppercase; margin:1.05rem 0 .45rem; }
    .sidebar-note { color:#8793a4; font-size:.75rem; line-height:1.5; }

    .eyebrow { color:var(--blue); font-family:'DM Mono',monospace; font-size:.68rem; font-weight:500; letter-spacing:.14em; text-transform:uppercase; }
    .page-title { color:#172334; font-family:'Manrope',sans-serif; font-size:clamp(1.55rem,2.5vw,2.15rem); font-weight:800; line-height:1.15; letter-spacing:-.045em; margin:.25rem 0 .45rem; }
    .page-subtitle { color:#778396; font-size:.94rem; line-height:1.55; margin:0 0 1.15rem; }
    .section-head { display:flex; align-items:center; justify-content:space-between; gap:1rem; margin:1.3rem 0 .65rem; }
    .section-title { color:#1d2a3d; font-family:'Manrope',sans-serif; font-size:1.02rem; font-weight:800; letter-spacing:-.02em; }
    .section-meta { color:#91a0b1; font-family:'DM Mono',monospace; font-size:.63rem; letter-spacing:.08em; text-transform:uppercase; }

    .surface-card {
        background:var(--surface); border:1px solid var(--line); border-radius:14px;
        padding:1.05rem 1.15rem; box-shadow:var(--shadow); height:100%;
    }
    .surface-card.compact { padding:.85rem 1rem; }
    .surface-label { color:#8a96a7; font-family:'DM Mono',monospace; font-size:.64rem; font-weight:500; letter-spacing:.1em; text-transform:uppercase; }
    .surface-value { color:#1b293b; font-family:'Manrope',sans-serif; font-size:1.5rem; font-weight:800; letter-spacing:-.04em; margin-top:.28rem; }
    .surface-foot { color:#8a96a7; font-size:.74rem; margin-top:.22rem; }
    .ticker-hero {
        background:linear-gradient(120deg,#fff 0%,#f7faff 100%);
        border:1px solid #e1e8f2; border-radius:17px; padding:1.25rem 1.4rem;
        box-shadow:var(--shadow); margin:.55rem 0 1rem;
    }
    .ticker-name { color:#1a2739; font-family:'Manrope',sans-serif; font-size:1.55rem; font-weight:800; letter-spacing:-.04em; }
    .ticker-symbol { display:inline-block; color:#2862d6; background:#edf3ff; border:1px solid #dce8ff; border-radius:7px; padding:.2rem .48rem; font-family:'DM Mono',monospace; font-size:.68rem; font-weight:500; margin-left:.45rem; vertical-align:middle; }
    .ticker-price { color:#172334; font-family:'Manrope',sans-serif; font-size:2rem; font-weight:800; letter-spacing:-.05em; margin-top:.28rem; }
    .ticker-meta { color:#8190a2; font-size:.78rem; margin-top:.27rem; }
    .positive { color:var(--green) !important; }
    .negative { color:var(--red) !important; }
    .pill { display:inline-block; border-radius:99px; padding:.23rem .52rem; font-size:.66rem; font-weight:700; letter-spacing:.02em; }
    .pill-blue { color:#285bc5; background:#edf3ff; }
    .pill-green { color:#167653; background:#e9f7f0; }
    .pill-red { color:#bd4550; background:#fff0f0; }
    .pill-neutral { color:#64748b; background:#f0f3f7; }
    .market-card { background:#fff; border:1px solid var(--line); border-radius:12px; padding:.7rem .85rem; min-height:76px; }
    .market-name { color:#8a96a7; font-family:'DM Mono',monospace; font-size:.61rem; letter-spacing:.08em; text-transform:uppercase; }
    .market-price { color:#253348; font-family:'Manrope',sans-serif; font-weight:800; font-size:1.02rem; margin-top:.25rem; }
    .market-change { font-family:'DM Mono',monospace; font-size:.67rem; font-weight:500; margin-left:.35rem; }
    .signal-row { display:flex; align-items:flex-start; gap:.65rem; padding:.63rem 0; border-bottom:1px solid #eef1f5; }
    .signal-row:last-child { border-bottom:0; padding-bottom:0; }
    .signal-dot { width:7px; height:7px; border-radius:50%; margin-top:.38rem; flex:0 0 7px; }
    .signal-title { color:#28374b; font-weight:700; font-size:.82rem; }
    .signal-copy { color:#8793a3; font-size:.75rem; line-height:1.45; margin-top:.12rem; }
    .news-card { background:#fff; border:1px solid var(--line); border-radius:12px; padding:.95rem 1rem; margin:.55rem 0; }
    .news-title { color:#243246; font-size:.9rem; font-weight:700; line-height:1.45; }
    .news-meta { color:#8b98a8; font-family:'DM Mono',monospace; font-size:.62rem; margin-top:.42rem; }
    .empty-state { background:#fff; border:1px dashed #d8e0ea; border-radius:14px; padding:1.25rem; color:#7d8999; font-size:.86rem; line-height:1.55; }
    .footnote { color:#95a0af; font-size:.69rem; line-height:1.5; margin-top:.7rem; }
    .mono { font-family:'DM Mono',monospace; }
    @media (max-width: 900px) {
        .block-container { padding-left: .8rem !important; padding-right: .8rem !important; }
        .ticker-price { font-size:1.65rem; }
    }


    /* ------------------------------------------------------------------
       EQUITYLENS DARK SYSTEM — charcoal surfaces, electric blue accent
       ------------------------------------------------------------------ */
    :root {
        color-scheme: dark;
        --canvas: #070a0f;
        --surface: #0d131c;
        --surface-soft: #111a26;
        --ink: #edf3fb;
        --ink-2: #c5d0df;
        --muted: #8795a8;
        --line: rgba(148, 163, 184, .16);
        --blue: #55b8ff;
        --blue-soft: rgba(56, 150, 255, .13);
        --green: #27c995;
        --green-soft: rgba(39, 201, 149, .12);
        --red: #ff6878;
        --red-soft: rgba(255, 104, 120, .12);
        --shadow: 0 18px 48px rgba(0, 0, 0, .22);
    }
    html, body, [class*="css"] { color: var(--ink); }
    body { background: var(--canvas) !important; }
    .stApp {
        background:
            radial-gradient(ellipse 70% 34% at 72% -12%, rgba(42, 133, 220, .14), transparent 62%),
            radial-gradient(ellipse 40% 26% at 0% 12%, rgba(16, 185, 129, .045), transparent 70%),
            #070a0f !important;
    }
    [data-testid="stHeader"] {
        background: rgba(7, 10, 15, .84) !important;
        border-bottom: 1px solid rgba(148,163,184,.08);
        backdrop-filter: blur(18px);
    }
    [data-testid="stToolbar"] { background: transparent !important; }
    [data-testid="stMain"] { background: transparent !important; }
    .block-container { padding-top: 1.9rem !important; }

    /* Sidebar navigation */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0b111a 0%, #090e15 100%) !important;
        border-right: 1px solid rgba(148,163,184,.13) !important;
    }
    [data-testid="stSidebar"] > div:first-child { background: transparent !important; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] .stCaption { color: #aab7c8 !important; }
    [data-testid="stSidebar"] .stRadio label {
        color: #aebbd0 !important;
        background: transparent !important;
        border: 1px solid transparent;
        transition: background .18s ease, border-color .18s ease, color .18s ease;
    }
    [data-testid="stSidebar"] .stRadio label:hover {
        background: rgba(70, 145, 220, .10) !important;
        border-color: rgba(85,184,255,.14) !important;
        color: #f4f8ff !important;
    }
    [data-testid="stSidebar"] .stRadio label:has(input:checked) {
        background: linear-gradient(100deg, rgba(56,150,255,.19), rgba(56,150,255,.07)) !important;
        border: 1px solid rgba(85,184,255,.26) !important;
        color: #f3f8ff !important;
    }
    [data-testid="stSidebar"] .stRadio label:has(input:checked) p { color: #f3f8ff !important; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] strong { color: #f2f7ff !important; }

    /* Main text and headings */
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li, [data-testid="stText"] { color: #c3cede; }
    h1, h2, h3, h4, h5, h6,
    [data-testid="stMarkdownContainer"] h1,
    [data-testid="stMarkdownContainer"] h2,
    [data-testid="stMarkdownContainer"] h3 { color: #f1f6fd !important; }
    .brand-name { color: #f3f7ff !important; }
    .brand-sub, .sidebar-note { color: #78889e !important; }
    .sidebar-kicker { color: #71849d !important; }
    .eyebrow { color: #69c4ff !important; }
    .page-title { color: #f3f7ff !important; }
    .page-subtitle { color: #91a0b4 !important; }
    .section-title { color: #eaf1fa !important; }
    .section-meta { color: #718198 !important; }

    /* Cards and company hero */
    .surface-card, .market-card, .news-card, .empty-state {
        background: linear-gradient(145deg, #101823 0%, #0c131d 100%) !important;
        border-color: rgba(148,163,184,.15) !important;
        box-shadow: 0 14px 34px rgba(0,0,0,.17) !important;
    }
    .surface-card:hover, .market-card:hover, .news-card:hover {
        border-color: rgba(85,184,255,.32) !important;
        transform: translateY(-1px);
        transition: .18s ease;
    }
    .surface-label, .market-name { color: #8191a7 !important; }
    .surface-value, .market-price { color: #eff5fd !important; }
    .surface-foot, .signal-copy, .news-meta, .footnote { color: #8291a6 !important; }
    .ticker-hero {
        background:
            radial-gradient(ellipse 55% 130% at 100% 0%, rgba(45, 136, 220, .16), transparent 72%),
            linear-gradient(135deg, #111c2a 0%, #0c131d 72%) !important;
        border: 1px solid rgba(85,184,255,.20) !important;
        box-shadow: 0 20px 48px rgba(0,0,0,.22) !important;
    }
    .ticker-name, .ticker-price { color: #f4f8ff !important; }
    .ticker-meta { color: #8b9bb0 !important; }
    .ticker-symbol { color: #82ceff !important; background: rgba(56,150,255,.12) !important; border-color: rgba(85,184,255,.23) !important; }
    .signal-row { border-bottom-color: rgba(148,163,184,.12) !important; }
    .signal-title, .news-title { color: #e1eaf6 !important; }
    .news-title a { color: #e1eaf6 !important; }
    .empty-state { color: #9aabc0 !important; border-color: rgba(148,163,184,.25) !important; }
    .pill-blue { color: #8bcfff !important; background: rgba(56,150,255,.14) !important; }
    .pill-green { color: #55dfb4 !important; background: rgba(39,201,149,.13) !important; }
    .pill-red { color: #ff8995 !important; background: rgba(255,104,120,.13) !important; }
    .pill-neutral { color: #a0aec0 !important; background: rgba(148,163,184,.12) !important; }
    .positive { color: #35d6a2 !important; }
    .negative { color: #ff7786 !important; }

    /* Streamlit widgets */
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
        color: #dce7f5 !important;
        background: linear-gradient(180deg, #182536 0%, #111c2a 100%) !important;
        border: 1px solid rgba(148,163,184,.20) !important;
        border-radius: 10px !important;
        box-shadow: 0 4px 14px rgba(0,0,0,.14) !important;
    }
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
        color: #ffffff !important;
        background: linear-gradient(180deg, #1a3653 0%, #14283e 100%) !important;
        border-color: rgba(85,184,255,.55) !important;
    }
    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
        color: #06111c !important;
        background: linear-gradient(135deg, #79d0ff 0%, #3c9af3 100%) !important;
        border-color: #5db8ff !important;
    }
    .stTextInput input, .stNumberInput input, .stTextArea textarea,
    .stDateInput input, [data-baseweb="select"] > div {
        color: #eaf2fc !important;
        background: #101a27 !important;
        border-color: rgba(148,163,184,.22) !important;
        border-radius: 10px !important;
    }
    .stTextInput input::placeholder, .stTextArea textarea::placeholder { color: #718198 !important; }
    [data-baseweb="select"] *, [data-baseweb="input"] *, [data-baseweb="textarea"] * { color: #eaf2fc !important; }
    [data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"],
    [data-baseweb="select"] [role="option"] {
        background: #111b28 !important;
        color: #dce7f5 !important;
        border-color: rgba(148,163,184,.18) !important;
    }
    [role="option"]:hover, [aria-selected="true"] { background: #1b2d42 !important; }
    [data-testid="stExpander"] {
        background: #0e1722 !important;
        border: 1px solid rgba(148,163,184,.16) !important;
        border-radius: 12px !important;
    }
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary p { color: #dce7f5 !important; }
    [data-testid="stMetric"] { background: transparent !important; }
    [data-testid="stMetricLabel"] { color: #8b9bb0 !important; }
    [data-testid="stMetricValue"] { color: #f2f7ff !important; }
    [data-testid="stMetricDelta"] { color: #aab8ca !important; }
    [data-testid="stCheckbox"] label, [data-testid="stRadio"] label,
    [data-testid="stToggle"] label, [data-testid="stSlider"] label { color: #bac7d8 !important; }
    [data-testid="stSlider"] [role="slider"] { background: #65bdff !important; }

    /* Dataframes and charts */
    [data-testid="stDataFrame"], [data-testid="stTable"] {
        background: #0e1722 !important;
        border: 1px solid rgba(148,163,184,.16) !important;
        border-radius: 12px !important;
    }
    [data-testid="stDataFrame"] iframe { color-scheme: dark; }
    [data-testid="stPlotlyChart"] {
        background: #0d151f !important;
        border: 1px solid rgba(148,163,184,.16) !important;
        border-radius: 14px !important;
        box-shadow: 0 16px 38px rgba(0,0,0,.20) !important;
    }
    [data-testid="stAlert"] { border-radius: 11px !important; }
    hr { border-color: rgba(148,163,184,.15) !important; }
    code { color: #8bd1ff !important; background: rgba(56,150,255,.10) !important; }
    a { color: #76c8ff; }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Universe and constants
# -----------------------------------------------------------------------------
NSE_STOCKS: dict[str, str] = {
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

PEER_MAP: dict[str, list[str]] = {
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

MACRO = [
    ("NIFTY 50", "^NSEI", ""),
    ("BANK NIFTY", "^NSEBANK", ""),
    ("SENSEX", "^BSESN", ""),
    ("INDIA VIX", "^INDIAVIX", ""),
    ("USD / INR", "INR=X", "₹"),
    ("GOLD", "GC=F", "$"),
]

BULL_WORDS = {"surge", "rally", "jump", "gain", "beat", "profit", "growth", "upgrade", "buy", "record", "strong", "dividend", "wins", "high"}
BEAR_WORDS = {"fall", "drop", "slump", "loss", "miss", "downgrade", "sell", "weak", "decline", "probe", "penalty", "fine", "lawsuit", "cut", "risk"}

# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
def safe_num(value: Any) -> float:
    try:
        if isinstance(value, pd.Series):
            value = value.iloc[0] if not value.empty else np.nan
        if isinstance(value, np.ndarray):
            value = value.flat[0] if value.size else np.nan
        out = float(value)
        return out if np.isfinite(out) else np.nan
    except (TypeError, ValueError, OverflowError):
        return np.nan


def fmt_inr(value: Any, decimals: int = 2) -> str:
    n = safe_num(value)
    return f"₹{n:,.{decimals}f}" if pd.notna(n) else "—"


def fmt_cr(value: Any, decimals: int = 0) -> str:
    n = safe_num(value)
    return f"₹{n / 1e7:,.{decimals}f} Cr" if pd.notna(n) else "—"


def fmt_pct(value: Any, already_pct: bool = False, decimals: int = 2) -> str:
    n = safe_num(value)
    if pd.isna(n):
        return "—"
    if not already_pct:
        n *= 100
    return f"{n:+,.{decimals}f}%" if n < 0 else f"{n:,.{decimals}f}%"


def fmt_multiple(value: Any) -> str:
    n = safe_num(value)
    return f"{n:,.1f}x" if pd.notna(n) else "—"


def normalize_ticker(raw: str) -> str:
    symbol = re.sub(r"\s+", "", (raw or "").upper())
    if not symbol:
        return "RELIANCE.NS"
    if not re.fullmatch(r"[A-Z0-9^&._-]{1,30}", symbol):
        raise ValueError("Use a valid Yahoo Finance symbol, such as INFY.NS or TCS.NS.")
    if not symbol.startswith("^") and not symbol.endswith((".NS", ".BO")):
        symbol += ".NS"
    return symbol


def safe_info_value(info: dict, key: str) -> float:
    return safe_num(info.get(key))


def extract_series(frame: pd.DataFrame, candidates: list[str]) -> pd.Series:
    if frame is None or frame.empty:
        return pd.Series(dtype=float)
    for label in candidates:
        if label in frame.index:
            series = pd.to_numeric(frame.loc[label], errors="coerce").dropna()
            try:
                series = series.sort_index()
            except Exception:
                pass
            if not series.empty:
                return series
    return pd.Series(dtype=float)


def dataframe_to_crores(frame: pd.DataFrame, specs: list[tuple[str, list[str], bool]]) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    cols = sorted(frame.columns)
    labels = [c.strftime("%b %Y") if hasattr(c, "strftime") else str(c)[:10] for c in cols]
    rows: list[dict[str, Any]] = []
    for display, candidates, is_currency in specs:
        found = next((name for name in candidates if name in frame.index), None)
        if found is None:
            continue
        row: dict[str, Any] = {"Particulars": display}
        for label, value in zip(labels, frame.loc[found, cols].values):
            n = safe_num(value)
            row[label] = "—" if pd.isna(n) else (f"{n / 1e7:,.0f}" if is_currency else f"{n:,.2f}")
        rows.append(row)
    return pd.DataFrame(rows)


def market_status() -> str:
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    mins = now.hour * 60 + now.minute
    weekday = now.weekday() < 5
    # This describes the exchange schedule, not the freshness of Yahoo's feed.
    return "Regular session" if weekday and 9 * 60 + 15 <= mins <= 15 * 60 + 30 else "Outside regular session"


def chart_layout(fig: go.Figure, height: int = 390, show_legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor="#0d151f",
        plot_bgcolor="#0a111a",
        margin=dict(l=12, r=14, t=18, b=12),
        font=dict(family="DM Sans, sans-serif", size=11, color="#91a2b8"),
        hovermode="x unified",
        showlegend=show_legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(size=10, color="#b7c5d8")),
        hoverlabel=dict(bgcolor="#111d2a", bordercolor="#3b94d7", font=dict(color="#f2f7ff", family="DM Sans, sans-serif")),
    )
    fig.update_xaxes(showgrid=False, zeroline=False, showline=True, linecolor="rgba(148,163,184,.18)", tickfont=dict(color="#8293aa"))
    fig.update_yaxes(gridcolor="rgba(148,163,184,.12)", zeroline=False, tickfont=dict(color="#8293aa"), tickprefix="₹")
    return fig


def section_heading(title: str, meta: str = "") -> None:
    st.markdown(
        f'<div class="section-head"><div class="section-title">{html.escape(title)}</div>'
        f'<div class="section-meta">{html.escape(meta)}</div></div>',
        unsafe_allow_html=True,
    )


def metric_card(label: str, value: str, foot: str = "") -> None:
    st.markdown(
        f'<div class="surface-card compact"><div class="surface-label">{html.escape(label)}</div>'
        f'<div class="surface-value">{html.escape(value)}</div><div class="surface-foot">{html.escape(foot)}</div></div>',
        unsafe_allow_html=True,
    )


def signal_card(title: str, copy: str, tone: str = "blue") -> None:
    color = {"green": "#15936a", "red": "#cf4b55", "blue": "#3471e8", "grey": "#9aa5b4"}.get(tone, "#3471e8")
    st.markdown(
        f'<div class="signal-row"><span class="signal-dot" style="background:{color}"></span>'
        f'<div><div class="signal-title">{html.escape(title)}</div><div class="signal-copy">{html.escape(copy)}</div></div></div>',
        unsafe_allow_html=True,
    )

# -----------------------------------------------------------------------------
# Cached data loaders
# -----------------------------------------------------------------------------
@st.cache_data(ttl=300, show_spinner=False)
def get_history(ticker: str, period: str = "5y") -> pd.DataFrame:
    try:
        frame = yf.download(
            ticker, period=period, interval="1d", auto_adjust=True,
            progress=False, threads=False, timeout=12,
        )
        if frame is None or frame.empty:
            return pd.DataFrame()
        if isinstance(frame.columns, pd.MultiIndex):
            frame.columns = frame.columns.get_level_values(0)
        frame = frame.loc[:, ~pd.Index(frame.columns).duplicated()].copy()
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            if col in frame.columns:
                frame[col] = pd.to_numeric(frame[col], errors="coerce")
        if "Close" not in frame.columns:
            return pd.DataFrame()
        close = frame["Close"]
        frame["EMA 20"] = close.ewm(span=20, adjust=False).mean()
        frame["SMA 50"] = close.rolling(50).mean()
        frame["SMA 200"] = close.rolling(200).mean()
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
        rs = gain / loss.replace(0, np.nan)
        frame["RSI 14"] = 100 - (100 / (1 + rs))
        frame.loc[(loss == 0) & (gain > 0), "RSI 14"] = 100.0
        if {"High", "Low"}.issubset(frame.columns):
            previous = close.shift(1)
            tr = pd.concat(
                [frame["High"] - frame["Low"], (frame["High"] - previous).abs(), (frame["Low"] - previous).abs()],
                axis=1,
            ).max(axis=1)
            frame["ATR 14"] = tr.rolling(14).mean()
        return frame.dropna(subset=["Close"])
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=900, show_spinner=False)
def get_bundle(ticker: str) -> dict[str, Any]:
    empty = {"info": {}, "income": pd.DataFrame(), "quarterly": pd.DataFrame(), "balance": pd.DataFrame(), "cashflow": pd.DataFrame()}
    try:
        security = yf.Ticker(ticker)
        try:
            info = security.info or {}
        except Exception:
            info = {}
        out = {"info": info}
        for key, attr in [("income", "financials"), ("quarterly", "quarterly_financials"), ("balance", "balance_sheet"), ("cashflow", "cashflow")]:
            try:
                value = getattr(security, attr)
                out[key] = value if isinstance(value, pd.DataFrame) else pd.DataFrame()
            except Exception:
                out[key] = pd.DataFrame()
        return out
    except Exception:
        return empty


@st.cache_data(ttl=600, show_spinner=False)
def get_news(company: str) -> list[dict[str, str]]:
    articles: list[dict[str, str]] = []
    try:
        query = urllib.parse.quote(f'"{company}" stock NSE BSE')
        url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 EquityLens/2.0"})
        with urllib.request.urlopen(request, timeout=8) as response:
            root = ET.fromstring(response.read())
        for item in root.findall(".//item")[:12]:
            title = html.unescape((item.findtext("title") or "").strip())
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = (source_el.text or "News source") if source_el is not None else "News source"
            tokens = set(re.findall(r"[a-z]+", title.lower()))
            up, down = len(tokens & BULL_WORDS), len(tokens & BEAR_WORDS)
            tag = "Positive keywords" if up > down else ("Negative keywords" if down > up else "Mixed / neutral")
            try:
                parsed = parsedate_to_datetime(pub).astimezone(timezone.utc).strftime("%d %b %Y · %H:%M UTC")
            except Exception:
                parsed = pub[:25]
            if title and link:
                articles.append({"title": title, "link": link, "source": source, "date": parsed, "tag": tag})
    except Exception:
        return []
    return articles


@st.cache_data(ttl=600, show_spinner=False)
def get_macro_snapshot() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for label, symbol, prefix in MACRO:
        frame = get_history(symbol, "5d")
        if frame.empty or len(frame) < 2:
            out.append({"label": label, "value": "—", "change": None, "prefix": prefix})
            continue
        last, prev = safe_num(frame["Close"].iloc[-1]), safe_num(frame["Close"].iloc[-2])
        change = ((last / prev) - 1) * 100 if pd.notna(prev) and prev else np.nan
        out.append({"label": label, "value": f"{prefix}{last:,.2f}", "change": change, "prefix": prefix})
    return out

# -----------------------------------------------------------------------------
# Analytics
# -----------------------------------------------------------------------------
def compute_roce(income: pd.DataFrame, balance: pd.DataFrame) -> float:
    ebit = extract_series(income, ["EBIT", "Operating Income"])
    assets = extract_series(balance, ["Total Assets"])
    current_liabilities = extract_series(balance, ["Current Liabilities"])
    if len(ebit) and len(assets):
        capital = safe_num(assets.iloc[-1]) - (safe_num(current_liabilities.iloc[-1]) if len(current_liabilities) else 0)
        if capital > 0:
            return safe_num(ebit.iloc[-1]) / capital * 100
    return np.nan


def compute_piotroski(income: pd.DataFrame, balance: pd.DataFrame, cashflow: pd.DataFrame) -> tuple[int, int, pd.DataFrame]:
    net_income = extract_series(income, ["Net Income", "Net Income Common Stockholders"])
    ocf = extract_series(cashflow, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
    assets = extract_series(balance, ["Total Assets"])
    debt = extract_series(balance, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
    current_assets = extract_series(balance, ["Current Assets"])
    current_liabilities = extract_series(balance, ["Current Liabilities"])
    shares = extract_series(balance, ["Ordinary Shares Number", "Share Issued"])
    revenue = extract_series(income, ["Total Revenue", "Operating Revenue"])
    gross_profit = extract_series(income, ["Gross Profit"])
    checks: list[dict[str, str]] = []
    score = total = 0

    def add(label: str, result: bool | None) -> None:
        nonlocal score, total
        if result is None:
            checks.append({"Criterion": label, "Result": "Not available"})
        else:
            total += 1
            score += int(result)
            checks.append({"Criterion": label, "Result": "Pass" if result else "Fail"})

    add("Positive net income", bool(net_income.iloc[-1] > 0) if len(net_income) >= 1 else None)
    add("Positive operating cash flow", bool(ocf.iloc[-1] > 0) if len(ocf) >= 1 else None)
    add(
        "Improving return on assets",
        bool(net_income.iloc[-1] / assets.iloc[-1] > net_income.iloc[-2] / assets.iloc[-2])
        if len(net_income) >= 2 and len(assets) >= 2 and assets.iloc[-1] > 0 and assets.iloc[-2] > 0 else None,
    )
    add("Cash flow exceeds net income", bool(ocf.iloc[-1] > net_income.iloc[-1]) if len(ocf) and len(net_income) else None)
    add(
        "Declining long-term leverage",
        bool(debt.iloc[-1] / assets.iloc[-1] <= debt.iloc[-2] / assets.iloc[-2])
        if len(debt) >= 2 and len(assets) >= 2 and assets.iloc[-1] > 0 and assets.iloc[-2] > 0 else None,
    )
    add(
        "Improving current ratio",
        bool(current_assets.iloc[-1] / current_liabilities.iloc[-1] > current_assets.iloc[-2] / current_liabilities.iloc[-2])
        if len(current_assets) >= 2 and len(current_liabilities) >= 2 and current_liabilities.iloc[-1] > 0 and current_liabilities.iloc[-2] > 0 else None,
    )
    add("No material share dilution", bool(shares.iloc[-1] <= shares.iloc[-2] * 1.005) if len(shares) >= 2 else None)
    add(
        "Improving gross margin",
        bool(gross_profit.iloc[-1] / revenue.iloc[-1] > gross_profit.iloc[-2] / revenue.iloc[-2])
        if len(gross_profit) >= 2 and len(revenue) >= 2 and revenue.iloc[-1] > 0 and revenue.iloc[-2] > 0 else None,
    )
    add(
        "Improving asset turnover",
        bool(revenue.iloc[-1] / assets.iloc[-1] > revenue.iloc[-2] / assets.iloc[-2])
        if len(revenue) >= 2 and len(assets) >= 2 and assets.iloc[-1] > 0 and assets.iloc[-2] > 0 else None,
    )
    return score, total, pd.DataFrame(checks)


def build_pros_cons(info: dict, roce: float) -> tuple[list[str], list[str]]:
    pros: list[str] = []
    cons: list[str] = []
    debt_equity = safe_num(info.get("debtToEquity"))
    roe = safe_num(info.get("returnOnEquity"))
    pe = safe_num(info.get("trailingPE"))
    fcf = safe_num(info.get("freeCashflow"))
    if pd.notna(debt_equity):
        if debt_equity < 15:
            pros.append("Low reported debt relative to equity.")
        elif debt_equity > 130:
            cons.append(f"Elevated debt-to-equity ratio ({debt_equity / 100:.2f}x).")
    if pd.notna(roe):
        if roe >= .16:
            pros.append(f"Strong reported return on equity ({roe * 100:.1f}%).")
        elif roe < .08:
            cons.append(f"Low reported return on equity ({roe * 100:.1f}%).")
    if pd.notna(roce) and roce >= 18:
        pros.append(f"High estimated capital efficiency (ROCE {roce:.1f}%).")
    if pd.notna(fcf) and fcf > 0:
        pros.append(f"Positive reported free cash flow ({fmt_cr(fcf)}).")
    if pd.notna(pe) and pe > 55:
        cons.append(f"Premium earnings multiple ({pe:.1f}x trailing P/E).")
    if not pros:
        pros.append("No positive quality signal could be confirmed from the available fields.")
    if not cons:
        cons.append("No screening red flag triggered; this is not a full risk assessment.")
    return pros[:4], cons[:4]


def performance_return(prices: pd.Series, sessions: int) -> float:
    clean = pd.to_numeric(prices, errors="coerce").dropna()
    if len(clean) <= sessions:
        return np.nan
    old, new = safe_num(clean.iloc[-sessions - 1]), safe_num(clean.iloc[-1])
    return ((new / old) - 1) * 100 if old else np.nan


def dcf_value_per_share(fcf: float, shares: float, cash: float, debt: float, growth: float, wacc: float, terminal: float) -> float:
    if not all(np.isfinite(x) for x in [fcf, shares, cash, debt, growth, wacc, terminal]):
        return np.nan
    if fcf <= 0 or shares <= 0 or wacc <= terminal:
        return np.nan
    cashflows = [fcf * ((1 + growth) ** year) for year in range(1, 6)]
    pv_cashflows = sum(cf / ((1 + wacc) ** year) for year, cf in enumerate(cashflows, start=1))
    terminal_value = cashflows[-1] * (1 + terminal) / (wacc - terminal)
    pv_terminal = terminal_value / ((1 + wacc) ** 5)
    return (pv_cashflows + pv_terminal + cash - debt) / shares

# -----------------------------------------------------------------------------
# Sidebar: identity, navigation and ticker selection
# -----------------------------------------------------------------------------
if "active_ticker" not in st.session_state:
    st.session_state.active_ticker = "RELIANCE.NS"
if "portfolio_positions" not in st.session_state:
    st.session_state.portfolio_positions = []
if "navigation" not in st.session_state:
    st.session_state.navigation = "Overview"

with st.sidebar:
    st.markdown(
        '<div class="brand-lockup"><div class="brand-mark">◈</div><div>'
        '<div class="brand-name">EQUITYLENS</div><div class="brand-sub">INDEPENDENT EQUITY RESEARCH</div></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="sidebar-kicker">Workspace</div>', unsafe_allow_html=True)
    pages = ["Overview", "Financials", "Peer lab", "Valuation & risk", "Portfolio", "News & AI"]
    page = st.radio("Workspace navigation", pages, label_visibility="collapsed", key="navigation")
    st.markdown('<div class="sidebar-kicker">Security</div>', unsafe_allow_html=True)
    name_options = list(NSE_STOCKS.keys())
    current_name = next((name for name, symbol in NSE_STOCKS.items() if symbol == st.session_state.active_ticker), name_options[0])
    with st.form("security_picker", border=False):
        preset = st.selectbox("NSE watchlist", name_options, index=name_options.index(current_name))
        custom = st.text_input("Or enter a ticker", placeholder="e.g. INFY.NS")
        apply_ticker = st.form_submit_button("Open security", use_container_width=True)
        if apply_ticker:
            try:
                st.session_state.active_ticker = normalize_ticker(custom.strip() or NSE_STOCKS[preset])
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    st.markdown('<div class="sidebar-kicker">Quick access</div>', unsafe_allow_html=True)
    quick_cols = st.columns(2)
    for idx, (label, symbol) in enumerate([("RELIANCE", "RELIANCE.NS"), ("TCS", "TCS.NS"), ("HDFC BANK", "HDFCBANK.NS"), ("HAL", "HAL.NS")]):
        if quick_cols[idx % 2].button(label, key=f"quick_{symbol}", use_container_width=True):
            st.session_state.active_ticker = symbol
            st.rerun()
    st.divider()
    st.markdown(f'<div class="sidebar-note"><b style="color:#536176">{market_status()}</b><br>Market schedule indicator only. Price data may be delayed or unavailable.</div>', unsafe_allow_html=True)
    st.markdown('<div class="sidebar-note" style="margin-top:1rem">DATA: YAHOO FINANCE<br>BUILD: EQUITYLENS 3.0</div>', unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# Load current security
# -----------------------------------------------------------------------------
ticker = st.session_state.active_ticker
with st.spinner(f"Loading {ticker} research data…"):
    history = get_history(ticker, "5y")
    bundle = get_bundle(ticker)
    info = bundle["info"]

if history.empty or "Close" not in history.columns:
    st.markdown('<div class="eyebrow">Security lookup</div><div class="page-title">We could not load this ticker.</div>', unsafe_allow_html=True)
    st.error(f"No daily price history was returned for `{ticker}`. Check the symbol or try an NSE symbol such as `INFY.NS` or a BSE symbol ending in `.BO`.")
    st.info("Yahoo Finance data can temporarily fail or rate-limit requests. Try again later or use another symbol.")
    st.stop()

prices = pd.to_numeric(history["Close"], errors="coerce").dropna()
cmp = safe_num(prices.iloc[-1])
previous = safe_num(prices.iloc[-2]) if len(prices) >= 2 else cmp
daily_change = ((cmp / previous) - 1) * 100 if previous else np.nan
company = info.get("longName") or info.get("shortName") or ticker
sector = info.get("sector") or "Sector unavailable"
exchange_date = history.index[-1]
try:
    latest_date = exchange_date.strftime("%d %b %Y")
except Exception:
    latest_date = str(exchange_date)[:10]
roce = compute_roce(bundle["income"], bundle["balance"])
f_score, f_total, f_table = compute_piotroski(bundle["income"], bundle["balance"], bundle["cashflow"])
pros, cons = build_pros_cons(info, roce)

# Top workspace heading
st.markdown('<div class="eyebrow">MARKET INTELLIGENCE / RESEARCH WORKSPACE</div>', unsafe_allow_html=True)
st.markdown('<div class="page-title">See the business behind the ticker.</div>', unsafe_allow_html=True)
st.markdown('<div class="page-subtitle">A focused workspace for price action, financial quality, valuation, risk and portfolio decisions.</div>', unsafe_allow_html=True)

change_class = "positive" if pd.notna(daily_change) and daily_change >= 0 else "negative"
change_label = fmt_pct(daily_change, already_pct=True) if pd.notna(daily_change) else "Change unavailable"
st.markdown(
    f'<div class="ticker-hero"><div style="display:flex;align-items:center;flex-wrap:wrap;gap:.35rem">'
    f'<span class="ticker-name">{html.escape(company)}</span><span class="ticker-symbol">{html.escape(ticker)}</span></div>'
    f'<div style="display:flex;align-items:baseline;gap:.75rem;flex-wrap:wrap">'
    f'<span class="ticker-price">{fmt_inr(cmp)}</span><span class="{change_class}" style="font-weight:800;font-size:.95rem">{html.escape(change_label)}</span></div>'
    f'<div class="ticker-meta">{html.escape(str(sector))} &nbsp;·&nbsp; Latest available daily bar: {html.escape(latest_date)} &nbsp;·&nbsp; Feed: Yahoo Finance</div></div>',
    unsafe_allow_html=True,
)

# Overview macro snapshot — deliberately six readable tiles, not a clipped eight-cell tape.
if page == "Overview":
    snapshot = get_macro_snapshot()
    macro_cols = st.columns(6, gap="small")
    for col, item in zip(macro_cols, snapshot):
        with col:
            chg = item["change"]
            chg_text = "—" if chg is None or pd.isna(chg) else f"{chg:+.2f}%"
            color = "positive" if chg is not None and pd.notna(chg) and chg >= 0 else "negative"
            st.markdown(
                f'<div class="market-card"><div class="market-name">{html.escape(item["label"])}</div>'
                f'<div class="market-price">{html.escape(item["value"])}<span class="market-change {color}">{html.escape(chg_text)}</span></div></div>',
                unsafe_allow_html=True,
            )
    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)

# =============================================================================
# PAGE 1 — OVERVIEW
# =============================================================================
if page == "Overview":
    st.markdown('<div class="eyebrow">01 / SECURITY OVERVIEW</div>', unsafe_allow_html=True)
    section_heading("Performance at a glance", "TOTAL RETURN · PRICE ONLY")
    perf_specs = [("1 month", 21), ("6 months", 126), ("1 year", 252), ("3 years", 756)]
    perf_cols = st.columns(4, gap="small")
    for col, (label, days) in zip(perf_cols, perf_specs):
        value = performance_return(prices, days)
        val_text = fmt_pct(value, already_pct=True) if pd.notna(value) else "Not enough history"
        with col:
            metric_card(label, val_text, "Price return; excludes dividends")

    section_heading("Price action", f"LAST DATA POINT · {latest_date}")
    chart_controls = st.columns([1.1, 1.0, 1.2, 2.7])
    with chart_controls[0]:
        timeframe = st.selectbox("Timeframe", ["1M", "6M", "1Y", "3Y", "5Y"], index=2, label_visibility="collapsed")
    with chart_controls[1]:
        chart_mode = st.selectbox("Chart style", ["Line", "Candles"], label_visibility="collapsed")
    with chart_controls[2]:
        overlay = st.selectbox("Overlay", ["None", "20D + 50D", "50D + 200D"], label_visibility="collapsed")
    with chart_controls[3]:
        show_rsi = st.toggle("Show RSI oscillator", value=True)
    days_map = {"1M": 22, "6M": 126, "1Y": 252, "3Y": 756, "5Y": len(history)}
    plot_df = history.tail(days_map[timeframe]).copy()
    rows = 2 if show_rsi else 1
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=.08, row_heights=[.74, .26] if show_rsi else [1.0])
    if chart_mode == "Candles" and {"Open", "High", "Low", "Close"}.issubset(plot_df.columns):
        fig.add_trace(go.Candlestick(x=plot_df.index, open=plot_df["Open"], high=plot_df["High"], low=plot_df["Low"], close=plot_df["Close"], name="Price", increasing_line_color="#16966b", decreasing_line_color="#d65a62", increasing_fillcolor="#16966b", decreasing_fillcolor="#d65a62"), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df["Close"], name="Close", mode="lines", line=dict(color="#2868e8", width=2.5), fill="tozeroy", fillcolor="rgba(40,104,232,.08)"), row=1, col=1)
    if overlay == "20D + 50D":
        for col_name, color, label in [("EMA 20", "#e39a42", "20D EMA"), ("SMA 50", "#15936a", "50D SMA")]:
            if col_name in plot_df:
                fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df[col_name], name=label, line=dict(color=color, width=1.5)), row=1, col=1)
    elif overlay == "50D + 200D":
        for col_name, color, label in [("SMA 50", "#e39a42", "50D SMA"), ("SMA 200", "#15936a", "200D SMA")]:
            if col_name in plot_df:
                fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df[col_name], name=label, line=dict(color=color, width=1.5)), row=1, col=1)
    if show_rsi and "RSI 14" in plot_df:
        fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df["RSI 14"], name="RSI 14", line=dict(color="#8b78cf", width=1.5)), row=2, col=1)
        fig.add_hline(y=70, line_dash="dot", line_color="#d65a62", row=2, col=1)
        fig.add_hline(y=30, line_dash="dot", line_color="#16966b", row=2, col=1)
        fig.update_yaxes(range=[0, 100], row=2, col=1, title_text="RSI", tickprefix="")
    fig.update_layout(xaxis_rangeslider_visible=False, dragmode="pan")
    chart_layout(fig, height=470 if show_rsi else 400)
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False, "scrollZoom": True}, key="overview_price_chart")

    left, right = st.columns([1.45, 1], gap="large")
    with left:
        section_heading("Fundamental snapshot", "LATEST REPORTED / YAHOO FINANCE")
        debt_eq = safe_num(info.get("debtToEquity"))
        fundamentals = [
            ("Market capitalisation", fmt_cr(info.get("marketCap"))),
            ("Trailing P/E", fmt_multiple(info.get("trailingPE"))),
            ("Price / book", fmt_multiple(info.get("priceToBook"))),
            ("ROE", fmt_pct(info.get("returnOnEquity"))),
            ("Estimated ROCE", fmt_pct(roce, already_pct=True)),
            ("Operating margin", fmt_pct(info.get("operatingMargins"))),
            ("Debt / equity", fmt_multiple(debt_eq / 100 if pd.notna(debt_eq) else np.nan)),
            ("Dividend yield", fmt_pct(info.get("dividendYield"))),
        ]
        fund_cols = st.columns(4, gap="small")
        for i, (label, value) in enumerate(fundamentals):
            with fund_cols[i % 4]:
                metric_card(label, value)
    with right:
        section_heading("Business quality signals", f"PIOTROSKI · {f_score}/{f_total} AVAILABLE")
        signal_html = ''.join(
            f'<div class="signal-row"><span class="signal-dot" style="background:#15936a"></span>'
            f'<div><div class="signal-title">Strength signal</div><div class="signal-copy">{html.escape(item)}</div></div></div>'
            for item in pros[:3]
        ) + ''.join(
            f'<div class="signal-row"><span class="signal-dot" style="background:#cf4b55"></span>'
            f'<div><div class="signal-title">Watch item</div><div class="signal-copy">{html.escape(item)}</div></div></div>'
            for item in cons[:3]
        )
        st.markdown(f'<div class="surface-card">{signal_html}</div>', unsafe_allow_html=True)
    st.markdown('<div class="footnote">Returns are historical price changes, not forecasts. Ratios and financial fields depend on provider availability and reporting periods; the F-Score can contain unavailable criteria.</div>', unsafe_allow_html=True)

# =============================================================================
# PAGE 2 — FINANCIALS
# =============================================================================
elif page == "Financials":
    st.markdown('<div class="eyebrow">02 / FINANCIAL STATEMENTS</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-title">Follow the fundamentals.</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">Reported income statement, balance sheet and cash-flow fields. Monetary values are shown in ₹ crore.</div>', unsafe_allow_html=True)
    statement = st.selectbox("Statement", ["Quarterly results", "Annual income statement", "Balance sheet", "Cash flow", "Piotroski F-Score"])
    pnl_specs = [
        ("Revenue", ["Total Revenue", "Operating Revenue"], True),
        ("Cost of revenue", ["Cost Of Revenue"], True),
        ("Gross profit", ["Gross Profit"], True),
        ("Operating income / EBIT", ["Operating Income", "EBIT"], True),
        ("Interest expense", ["Interest Expense", "Interest Expense Non Operating"], True),
        ("Depreciation & amortisation", ["Reconciled Depreciation", "Depreciation And Amortization"], True),
        ("Pretax income", ["Pretax Income"], True),
        ("Tax provision", ["Tax Provision"], True),
        ("Net income", ["Net Income", "Net Income Common Stockholders"], True),
        ("Diluted EPS (₹)", ["Diluted EPS", "Basic EPS"], False),
    ]
    if statement == "Quarterly results":
        data = dataframe_to_crores(bundle["quarterly"], pnl_specs)
    elif statement == "Annual income statement":
        data = dataframe_to_crores(bundle["income"], pnl_specs)
    elif statement == "Balance sheet":
        specs = [
            ("Cash & cash equivalents", ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"], True),
            ("Current assets", ["Current Assets"], True),
            ("Net property, plant & equipment", ["Net PPE"], True),
            ("Total assets", ["Total Assets"], True),
            ("Current liabilities", ["Current Liabilities"], True),
            ("Long-term debt", ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"], True),
            ("Total debt", ["Total Debt"], True),
            ("Total liabilities", ["Total Liabilities Net Minority Interest", "Total Liabilities"], True),
            ("Shareholders' equity", ["Stockholders Equity", "Total Equity Gross Minority Interest"], True),
        ]
        data = dataframe_to_crores(bundle["balance"], specs)
    elif statement == "Cash flow":
        specs = [
            ("Operating cash flow", ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], True),
            ("Investing cash flow", ["Investing Cash Flow", "Cash Flow From Continuing Investing Activities"], True),
            ("Financing cash flow", ["Financing Cash Flow", "Cash Flow From Continuing Financing Activities"], True),
            ("Capital expenditure", ["Capital Expenditure"], True),
            ("Free cash flow", ["Free Cash Flow"], True),
            ("Changes in cash", ["Changes In Cash"], True),
        ]
        data = dataframe_to_crores(bundle["cashflow"], specs)
    else:
        score_col, table_col = st.columns([.8, 1.7], gap="large")
        with score_col:
            metric_card("Piotroski F-Score", f"{f_score} / {f_total}", "Available criteria only")
            if f_total == 9:
                st.caption("All nine criteria were available.")
            else:
                st.caption(f"{9 - f_total} of 9 criteria could not be calculated from provider fields.")
        with table_col:
            st.dataframe(f_table, use_container_width=True, hide_index=True)
        data = pd.DataFrame()
    if statement != "Piotroski F-Score":
        if data.empty:
            st.markdown('<div class="empty-state">No data was returned for this statement. This can happen when Yahoo Finance does not expose a particular field for the selected company.</div>', unsafe_allow_html=True)
        else:
            st.dataframe(data, use_container_width=True, hide_index=True, height=420)
            st.download_button("Download statement CSV", data=data.to_csv(index=False).encode("utf-8"), file_name=f"{ticker.replace('.', '_')}_{statement.lower().replace(' ', '_')}.csv", mime="text/csv")
    st.markdown('<div class="footnote">Provider statement labels and periods may vary by company. These tables are not a substitute for audited filings. EPS is not converted to crore.</div>', unsafe_allow_html=True)

# =============================================================================
# PAGE 3 — PEER LAB
# =============================================================================
elif page == "Peer lab":
    st.markdown('<div class="eyebrow">03 / RELATIVE VALUATION</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-title">Put the valuation in context.</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">Compare operating quality and valuation across a selected peer set, then screen the core NSE universe.</div>', unsafe_allow_html=True)
    defaults = [p for p in PEER_MAP.get(ticker, ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]) if p != ticker][:3]
    peer_choices = sorted(set(list(NSE_STOCKS.values()) + [p for peers in PEER_MAP.values() for p in peers]))
    selected_peers = st.multiselect("Compare with", peer_choices, default=defaults[:3], help="Peer data is retrieved on demand and may take a little time.")
    if st.button("Build peer comparison", type="primary"):
        rows = []
        for symbol in list(dict.fromkeys([ticker] + selected_peers))[:8]:
            pi = info if symbol == ticker else get_bundle(symbol)["info"]
            rows.append({
                "Ticker": symbol,
                "Company": pi.get("shortName") or pi.get("longName") or symbol,
                "Price (₹)": safe_num(pi.get("currentPrice") or pi.get("regularMarketPrice")),
                "P/E": safe_num(pi.get("trailingPE")),
                "P/B": safe_num(pi.get("priceToBook")),
                "ROE (%)": safe_num(pi.get("returnOnEquity")) * 100 if pd.notna(safe_num(pi.get("returnOnEquity"))) else np.nan,
                "Operating margin (%)": safe_num(pi.get("operatingMargins")) * 100 if pd.notna(safe_num(pi.get("operatingMargins"))) else np.nan,
                "Market cap (₹ Cr)": safe_num(pi.get("marketCap")) / 1e7 if pd.notna(safe_num(pi.get("marketCap"))) else np.nan,
            })
        st.session_state.peer_comparison = pd.DataFrame(rows)
    if "peer_comparison" in st.session_state:
        peer_df = st.session_state.peer_comparison
        st.dataframe(peer_df, use_container_width=True, hide_index=True)
        st.download_button("Export peer comparison", peer_df.to_csv(index=False).encode("utf-8"), "equitylens_peer_comparison.csv", "text/csv")
    else:
        st.markdown('<div class="empty-state">Choose the companies you want to compare, then select <b>Build peer comparison</b>. The app will not make network calls for every peer until you ask it to.</div>', unsafe_allow_html=True)

    st.divider()
    section_heading("Multi-factor NSE screen", "USER-DEFINED FILTERS")
    filter_cols = st.columns(3)
    max_pe = filter_cols[0].slider("Maximum trailing P/E", 5, 100, 45, 5)
    min_roe = filter_cols[1].slider("Minimum ROE (%)", 0, 40, 12, 2)
    min_mcap = filter_cols[2].slider("Minimum market cap (₹ Cr)", 0, 500000, 10000, 5000)
    if st.button("Run NSE screen", type="primary"):
        results = []
        with st.spinner("Screening the selected universe…"):
            for company_name, symbol in NSE_STOCKS.items():
                bi = get_bundle(symbol)["info"]
                pe = safe_num(bi.get("trailingPE"))
                roe = safe_num(bi.get("returnOnEquity")) * 100 if pd.notna(safe_num(bi.get("returnOnEquity"))) else np.nan
                cap = safe_num(bi.get("marketCap")) / 1e7 if pd.notna(safe_num(bi.get("marketCap"))) else np.nan
                if pd.notna(pe) and pd.notna(roe) and pd.notna(cap) and pe <= max_pe and roe >= min_roe and cap >= min_mcap:
                    results.append({"Company": company_name, "Ticker": symbol, "P/E": round(pe, 1), "ROE (%)": round(roe, 1), "Market cap (₹ Cr)": round(cap, 0)})
        st.session_state.screen_results = pd.DataFrame(results)
    if "screen_results" in st.session_state:
        screen_df = st.session_state.screen_results
        if screen_df.empty:
            st.info("No securities met all selected filters. Try widening one or more thresholds.")
        else:
            st.dataframe(screen_df, use_container_width=True, hide_index=True)
            st.download_button("Download screen results", screen_df.to_csv(index=False).encode("utf-8"), "equitylens_nse_screen.csv", "text/csv")

# =============================================================================
# PAGE 4 — VALUATION & RISK
# =============================================================================
elif page == "Valuation & risk":
    st.markdown('<div class="eyebrow">04 / VALUATION & QUANTITATIVE RISK</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-title">Test the assumptions, not just the price.</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">A transparent five-year DCF scenario and historical risk statistics. Model outputs are scenario tools, not price targets.</div>', unsafe_allow_html=True)
    fcf = safe_num(info.get("freeCashflow"))
    shares = safe_num(info.get("sharesOutstanding"))
    cash = safe_num(info.get("totalCash"))
    debt = safe_num(info.get("totalDebt"))
    if pd.isna(cash): cash = 0.0
    if pd.isna(debt): debt = 0.0
    dcf_col, assumptions_col = st.columns([1.25, 1], gap="large")
    with assumptions_col:
        section_heading("DCF assumptions", "EDITABLE SCENARIO")
        growth_pct = st.slider("Annual FCF growth", 0.0, 30.0, 10.0, 1.0)
        wacc_pct = st.slider("Discount rate / WACC", 8.0, 20.0, 12.0, .5)
        terminal_pct = st.slider("Terminal growth", 1.0, 7.0, 4.0, .5)
        st.markdown('<div class="footnote">FCF is held to a constant annual growth assumption for five years. Cash and debt are added/subtracted at face value. No sector-specific adjustments are applied.</div>', unsafe_allow_html=True)
    with dcf_col:
        section_heading("Intrinsic value scenario", "₹ / SHARE")
        if pd.isna(fcf) or fcf <= 0 or pd.isna(shares) or shares <= 0:
            st.markdown('<div class="empty-state"><b>DCF unavailable for this security.</b><br>A positive reported free-cash-flow value and a valid diluted share count are required. The model will not invent a cash-flow base to force a valuation.</div>', unsafe_allow_html=True)
        elif terminal_pct >= wacc_pct:
            st.warning("Terminal growth must remain below WACC. Increase WACC or reduce terminal growth.")
        else:
            fair_value = dcf_value_per_share(fcf, shares, cash, debt, growth_pct / 100, wacc_pct / 100, terminal_pct / 100)
            upside = ((fair_value / cmp) - 1) * 100 if cmp > 0 and pd.notna(fair_value) else np.nan
            k1, k2 = st.columns(2)
            with k1:
                metric_card("Scenario value", fmt_inr(fair_value), "Five-year DCF · per share")
            with k2:
                metric_card("Implied difference vs CMP", fmt_pct(upside, already_pct=True), "Scenario output; not a recommendation")
            st.markdown(
                f'<div class="surface-card compact" style="margin-top:.8rem">'
                f'<div class="surface-label">Reported free cash flow</div><div class="surface-value">{fmt_cr(fcf)}</div>'
                f'<div class="surface-foot">Shares outstanding: {shares:,.0f} &nbsp;·&nbsp; Net cash / (debt): {fmt_cr(cash - debt)}</div></div>',
                unsafe_allow_html=True,
            )
            wacc_grid = np.linspace(max(8, wacc_pct - 2), wacc_pct + 2, 5)
            term_grid = np.linspace(max(1, terminal_pct - 1.5), min(7, terminal_pct + 1.5), 5)
            z = []
            for w in wacc_grid:
                row = []
                for g in term_grid:
                    v = dcf_value_per_share(fcf, shares, cash, debt, growth_pct / 100, w / 100, g / 100)
                    row.append(v if w > g else np.nan)
                z.append(row)
            heat = go.Figure(go.Heatmap(z=z, x=[f"{v:.1f}%" for v in term_grid], y=[f"{v:.1f}%" for v in wacc_grid], colorscale=[[0, "#101a29"], [.5, "#245b91"], [1, "#78c9ff"]], colorbar=dict(title="₹ / share"), hovertemplate="Terminal: %{x}<br>WACC: %{y}<br>Value: ₹%{z:,.2f}<extra></extra>"))
            heat.update_layout(title="Sensitivity · WACC vs terminal growth", height=310, margin=dict(l=10, r=10, t=44, b=10), paper_bgcolor="#0d151f", plot_bgcolor="#0a111a", font=dict(family="DM Sans", color="#91a2b8"))
            st.plotly_chart(heat, use_container_width=True, config={"displaylogo": False})

    st.divider()
    section_heading("Historical risk profile", "DAILY RETURNS · 5Y PRICE HISTORY")
    returns = prices.pct_change().dropna()
    if len(returns) < 30:
        st.markdown('<div class="empty-state">There is not enough return history to estimate risk metrics reliably.</div>', unsafe_allow_html=True)
    else:
        vol = safe_num(returns.std()) * np.sqrt(252)
        rf_daily = .065 / 252
        sharpe = ((safe_num(returns.mean()) - rf_daily) / safe_num(returns.std()) * np.sqrt(252)) if safe_num(returns.std()) > 0 else np.nan
        wealth = (1 + returns).cumprod()
        drawdown = wealth / wealth.cummax() - 1
        max_dd = safe_num(drawdown.min())
        var_95 = -safe_num(returns.quantile(.05))
        cvar_95 = -safe_num(returns[returns <= returns.quantile(.05)].mean())
        risk_cols = st.columns(5, gap="small")
        stats = [("Annualised volatility", fmt_pct(vol), "Daily std. × √252"), ("Sharpe ratio", f"{sharpe:.2f}" if pd.notna(sharpe) else "—", "6.5% risk-free assumption"), ("Maximum drawdown", fmt_pct(max_dd, already_pct=True), "Peak-to-trough decline"), ("Historical VaR 95%", fmt_pct(var_95, already_pct=True), "One-day loss threshold"), ("Historical CVaR 95%", fmt_pct(cvar_95, already_pct=True), "Average tail loss")]
        for col, (label, value, foot) in zip(risk_cols, stats):
            with col: metric_card(label, value, foot)
        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)
        hist_col, mc_col = st.columns(2, gap="large")
        with hist_col:
            section_heading("Drawdown history", "FROM ROLLING PEAK")
            dd_fig = go.Figure(go.Scatter(x=drawdown.index, y=drawdown * 100, fill="tozeroy", line=dict(color="#d65a62", width=1.5), fillcolor="rgba(214,90,98,.10)", name="Drawdown"))
            dd_fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="#0d151f", plot_bgcolor="#0a111a", yaxis_title="Drawdown (%)", font=dict(family="DM Sans", color="#91a2b8"))
            dd_fig.update_yaxes(gridcolor="rgba(148,163,184,.12)", ticksuffix="%")
            dd_fig.update_xaxes(showgrid=False)
            st.plotly_chart(dd_fig, use_container_width=True, config={"displaylogo": False})
        with mc_col:
            section_heading("One-year Monte Carlo", "GBM · 1,000 PATHS")
            rng = np.random.default_rng(42)
            daily_sigma = safe_num(returns.std())
            daily_mu = safe_num(returns.mean())
            shocks = rng.normal(0, 1, size=(252, 1000))
            increments = np.exp((daily_mu - .5 * daily_sigma ** 2) + daily_sigma * shocks)
            paths = cmp * np.vstack([np.ones((1, 1000)), np.cumprod(increments, axis=0)])
            p10, p50, p90 = np.percentile(paths, [10, 50, 90], axis=1)
            mc = go.Figure()
            mc.add_trace(go.Scatter(x=np.arange(253), y=p90, name="90th percentile", line=dict(color="#15936a", width=1.2, dash="dot")))
            mc.add_trace(go.Scatter(x=np.arange(253), y=p50, name="Median", line=dict(color="#2868e8", width=2.3)))
            mc.add_trace(go.Scatter(x=np.arange(253), y=p10, name="10th percentile", line=dict(color="#d65a62", width=1.2, dash="dot")))
            mc.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="#0d151f", plot_bgcolor="#0a111a", font=dict(family="DM Sans", color="#91a2b8"), legend=dict(orientation="h", y=1.08, x=1, xanchor="right"), yaxis_title="Simulated price (₹)")
            mc.update_yaxes(gridcolor="rgba(148,163,184,.12)", tickprefix="₹")
            mc.update_xaxes(showgrid=False, title="Trading days")
            st.plotly_chart(mc, use_container_width=True, config={"displaylogo": False})
        st.markdown('<div class="footnote">Historical risk measures are backward-looking. Monte Carlo paths are mathematical scenarios calibrated to historical daily returns; they do not predict future prices, include corporate events, or account for changing volatility regimes.</div>', unsafe_allow_html=True)

# =============================================================================
# PAGE 5 — PORTFOLIO
# =============================================================================
elif page == "Portfolio":
    st.markdown('<div class="eyebrow">05 / PORTFOLIO WORKSPACE</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-title">Know what you own.</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">Track positions using your own quantity and average cost. The workspace starts empty—no sample holdings are preloaded.</div>', unsafe_allow_html=True)
    with st.expander("Add a holding", expanded=not bool(st.session_state.portfolio_positions)):
        with st.form("add_position_form"):
            add_cols = st.columns([1.4, 1, 1, .9])
            p_ticker = add_cols[0].text_input("Ticker", placeholder="e.g. RELIANCE.NS")
            p_qty = add_cols[1].number_input("Quantity", min_value=1, step=1, value=1)
            p_avg = add_cols[2].number_input("Average cost (₹)", min_value=0.01, step=1.0, value=100.0)
            submitted = add_cols[3].form_submit_button("Add holding", use_container_width=True)
            if submitted:
                try:
                    symbol = normalize_ticker(p_ticker)
                    existing = next((p for p in st.session_state.portfolio_positions if p["ticker"] == symbol), None)
                    if existing:
                        total_qty = existing["quantity"] + int(p_qty)
                        existing["avg_cost"] = ((existing["quantity"] * existing["avg_cost"]) + (int(p_qty) * float(p_avg))) / total_qty
                        existing["quantity"] = total_qty
                    else:
                        st.session_state.portfolio_positions.append({"ticker": symbol, "quantity": int(p_qty), "avg_cost": float(p_avg)})
                    st.success(f"Added {symbol}.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    positions = st.session_state.portfolio_positions
    if not positions:
        st.markdown('<div class="empty-state"><b>Your portfolio is empty.</b><br>Add a holding above to see market value, cost basis, unrealised P&amp;L and allocation. Positions are stored in this Streamlit session; they are not synced to a database.</div>', unsafe_allow_html=True)
    else:
        rows = []
        for position in positions:
            sym = position["ticker"]
            pos_hist = history if sym == ticker else get_history(sym, "1mo")
            ltp = safe_num(pos_hist["Close"].iloc[-1]) if not pos_hist.empty else np.nan
            qty, avg = position["quantity"], position["avg_cost"]
            cost = qty * avg
            market_value = qty * ltp if pd.notna(ltp) else np.nan
            pnl = market_value - cost if pd.notna(market_value) else np.nan
            rows.append({"Ticker": sym, "Qty": qty, "Avg. cost (₹)": avg, "Last price (₹)": ltp, "Cost value (₹)": cost, "Market value (₹)": market_value, "Unrealised P&L (₹)": pnl, "Return (%)": (pnl / cost * 100) if pd.notna(pnl) and cost else np.nan})
        portfolio_df = pd.DataFrame(rows)
        total_cost = safe_num(portfolio_df["Cost value (₹)"].sum())
        known_market = safe_num(portfolio_df["Market value (₹)"].sum(min_count=1))
        known_pnl = known_market - total_cost if pd.notna(known_market) else np.nan
        total_cols = st.columns(3, gap="small")
        with total_cols[0]: metric_card("Total cost basis", fmt_inr(total_cost, 0), "Based on entered average costs")
        with total_cols[1]: metric_card("Known market value", fmt_inr(known_market, 0), "Excludes holdings with missing quotes")
        with total_cols[2]: metric_card("Unrealised P&L", fmt_inr(known_pnl, 0), "Partial if any quote is unavailable")
        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)
        st.dataframe(portfolio_df, use_container_width=True, hide_index=True)
        st.download_button("Export portfolio CSV", portfolio_df.to_csv(index=False).encode("utf-8"), "equitylens_portfolio.csv", "text/csv")
        remove_choice = st.selectbox("Remove a holding", ["— Select ticker —"] + [p["ticker"] for p in positions])
        if remove_choice != "— Select ticker —" and st.button("Remove selected holding"):
            st.session_state.portfolio_positions = [p for p in positions if p["ticker"] != remove_choice]
            st.rerun()
        st.markdown('<div class="footnote">Quotes are the latest available daily close returned by the provider, not guaranteed real-time execution prices. Corporate actions, fees, taxes and dividends are not modelled.</div>', unsafe_allow_html=True)

# =============================================================================
# PAGE 6 — NEWS & AI
# =============================================================================
elif page == "News & AI":
    st.markdown('<div class="eyebrow">06 / NEWS & RESEARCH INTELLIGENCE</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-title">Add context to the numbers.</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">Company news, transparent keyword tags and an optional AI-generated research brief from the available metrics.</div>', unsafe_allow_html=True)
    news_col, ai_col = st.columns([1.15, 1], gap="large")
    with news_col:
        section_heading("Company news", "GOOGLE NEWS RSS")
        with st.spinner("Fetching news headlines…"):
            articles = get_news(company)
        if not articles:
            st.markdown('<div class="empty-state">No headlines were returned. The RSS feed may be unavailable or rate-limited.</div>', unsafe_allow_html=True)
        for article in articles[:10]:
            tag = article["tag"]
            tag_class = "pill-green" if tag == "Positive keywords" else ("pill-red" if tag == "Negative keywords" else "pill-neutral")
            st.markdown(
                f'<div class="news-card"><span class="pill {tag_class}">{html.escape(tag)}</span>'
                f'<div class="news-title" style="margin-top:.55rem"><a href="{html.escape(article["link"], quote=True)}" target="_blank" style="color:#e1eaf6;text-decoration:none">{html.escape(article["title"])} ↗</a></div>'
                f'<div class="news-meta">{html.escape(article["source"])} &nbsp;·&nbsp; {html.escape(article["date"])}</div></div>',
                unsafe_allow_html=True,
            )
        st.markdown('<div class="footnote">Positive / negative tags are simple keyword counts in headlines. They are not a trained sentiment model and should not be treated as investment signals.</div>', unsafe_allow_html=True)
    with ai_col:
        section_heading("AI research brief", "OPTIONAL · OPENAI API")
        api_key = ""
        try:
            api_key = st.secrets.get("OPENAI_API_KEY", "")
        except Exception:
            pass
        api_key = (api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
        if not api_key:
            st.markdown('<div class="empty-state">AI synthesis is optional. Add <code>OPENAI_API_KEY</code> to <code>.streamlit/secrets.toml</code> or your environment variables to enable it. News and the rest of the app work without an API key.</div>', unsafe_allow_html=True)
        mandate = st.text_area("Research question", value=f"Write a balanced research brief on {company} ({ticker}). Cover business quality, valuation, risks and what would change the thesis.", height=125)
        if st.button("Generate research brief", type="primary", use_container_width=True):
            if not api_key:
                st.warning("Add an OpenAI API key to enable synthesis.")
            else:
                try:
                    from openai import OpenAI
                    client = OpenAI(api_key=api_key)
                    packet = {
                        "company": company, "ticker": ticker, "latest_available_close": cmp,
                        "sector": sector, "market_cap": info.get("marketCap"), "trailing_pe": info.get("trailingPE"),
                        "roe": info.get("returnOnEquity"), "estimated_roce_pct": roce,
                        "piotroski_score": f"{f_score}/{f_total}", "strength_signals": pros, "watch_items": cons,
                        "data_date": latest_date,
                    }
                    with st.spinner("Preparing the research note…"):
                        response = client.chat.completions.create(
                            model="gpt-4o-mini", temperature=.2,
                            messages=[
                                {"role": "system", "content": "You are an equity research analyst. Write a balanced, concise research brief. Separate reported facts from interpretation. State missing data and uncertainty. Do not give personalised financial advice or fabricate missing metrics."},
                                {"role": "user", "content": f"Available data: {json.dumps(packet, default=str)}\nResearch request: {mandate}"},
                            ],
                        )
                    with st.container(border=True):
                        st.markdown(response.choices[0].message.content or "No response content returned.")
                except Exception as exc:
                    st.error(f"AI request failed: {exc}")
        st.divider()
        section_heading("Analyse a chart screenshot", "OPTIONAL VISION INPUT")
        uploaded_image = st.file_uploader("Upload a chart or financial table", type=["png", "jpg", "jpeg", "webp"])
        if uploaded_image is not None:
            st.image(uploaded_image, caption="Uploaded image", use_container_width=True)
            if st.button("Analyse uploaded image", use_container_width=True):
                if not api_key:
                    st.warning("Add an OpenAI API key to enable image analysis.")
                else:
                    try:
                        from openai import OpenAI
                        encoded = base64.b64encode(uploaded_image.getvalue()).decode("utf-8")
                        client = OpenAI(api_key=api_key)
                        response = client.chat.completions.create(
                            model="gpt-4o", temperature=.1,
                            messages=[{"role": "user", "content": [
                                {"type": "text", "text": f"Analyse this chart or financial table for {company} ({ticker}). Extract only values and levels that are legible; label uncertain readings. Do not infer missing figures."},
                                {"type": "image_url", "image_url": {"url": f"data:{uploaded_image.type};base64,{encoded}"}},
                            ]}],
                        )
                        st.markdown(response.choices[0].message.content or "No analysis returned.")
                    except Exception as exc:
                        st.error(f"Image analysis failed: {exc}")

# -----------------------------------------------------------------------------
# Persistent footer / source note
# -----------------------------------------------------------------------------
st.divider()
st.markdown(
    '<div class="footnote">EQUITYLENS is a research and educational tool, not a broker or investment adviser. It does not execute trades. '
    'Market data is supplied by Yahoo Finance through yfinance and may be delayed, incomplete, adjusted or unavailable. '
    'Verify material figures against exchange filings and company disclosures before making decisions.</div>',
    unsafe_allow_html=True,
)
