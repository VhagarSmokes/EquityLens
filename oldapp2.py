import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime

# ============================================================
# EQUITYLENS | Indian Equity Research & Intelligence
# Data source: Yahoo Finance (unofficial access via yfinance)
# Educational research tool — not investment advice.
# ============================================================

st.set_page_config(
    page_title="EquityLens | Indian Equity Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------------------- DESIGN -----------------------------

st.markdown(
    """
    <style>
    .stApp { background: #0b1120; color: #e5e7eb; }
    [data-testid="stSidebar"] { background: #111827; }
    [data-testid="stMetric"] {
        background: #172033; border: 1px solid #273449;
        padding: 13px 15px; border-radius: 10px;
    }
    h1, h2, h3 { color: #f8fafc; }
    div[data-testid="stAlert"] { border-radius: 9px; }
    .small-note { color: #94a3b8; font-size: 0.82rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ----------------------------- HELPERS -----------------------------

STOCK_OPTIONS = {
    "Reliance Industries": "RELIANCE.NS",
    "HDFC Bank": "HDFCBANK.NS",
    "ICICI Bank": "ICICIBANK.NS",
    "TCS": "TCS.NS",
    "Infosys": "INFY.NS",
    "ITC": "ITC.NS",
    "Tata Motors": "TMPV.NS",
    "Bharti Airtel": "BHARTIARTL.NS",
    "State Bank of India": "SBIN.NS",
    "Larsen & Toubro": "LT.NS",
}

PEER_DEFAULTS = {
    "RELIANCE.NS": "ONGC.NS, BPCL.NS, IOC.NS",
    "HDFCBANK.NS": "ICICIBANK.NS, SBIN.NS, AXISBANK.NS",
    "ICICIBANK.NS": "HDFCBANK.NS, SBIN.NS, AXISBANK.NS",
    "TCS.NS": "INFY.NS, HCLTECH.NS, WIPRO.NS",
    "INFY.NS": "TCS.NS, HCLTECH.NS, WIPRO.NS",
    "ITC.NS": "HINDUNILVR.NS, NESTLEIND.NS, VBL.NS",
    "TMPV.NS": "M&M.NS, MARUTI.NS, HEROMOTOCO.NS",
    "BHARTIARTL.NS": "IDEA.NS, RJIO.NS",
    "SBIN.NS": "HDFCBANK.NS, ICICIBANK.NS, AXISBANK.NS",
    "LT.NS": "SIEMENS.NS, ABB.NS, BHEL.NS",
}


def scalar(value):
    """Convert common yfinance/numpy values to a Python scalar."""
    if isinstance(value, pd.Series):
        return value.iloc[0] if not value.empty else np.nan
    if isinstance(value, np.ndarray):
        return value.flat[0] if value.size else np.nan
    return value


def number(value):
    value = scalar(value)
    try:
        value = float(value)
        return value if np.isfinite(value) else np.nan
    except (TypeError, ValueError):
        return np.nan


def fmt_num(value, decimals=2):
    value = number(value)
    return f"{value:,.{decimals}f}" if pd.notna(value) else "N/A"


def fmt_inr(value, decimals=2):
    value = number(value)
    return f"₹{value:,.{decimals}f}" if pd.notna(value) else "N/A"


def fmt_pct(value, already_percent=False):
    value = number(value)
    if pd.isna(value):
        return "N/A"
    if not already_percent:
        value *= 100
    return f"{value:,.2f}%"


def fmt_cr(value):
    value = number(value)
    return f"₹{value / 1e7:,.2f} Cr" if pd.notna(value) else "N/A"


def clean_history(frame):
    """Flatten yfinance MultiIndex columns and return a usable OHLCV frame."""
    if frame is None or frame.empty:
        return pd.DataFrame()
    data = frame.copy()
    if isinstance(data.columns, pd.MultiIndex):
        # yfinance can return (Price, Ticker) or (Ticker, Price).
        if "Close" in data.columns.get_level_values(0):
            data.columns = data.columns.get_level_values(0)
        elif "Close" in data.columns.get_level_values(-1):
            data.columns = data.columns.get_level_values(-1)
        else:
            data.columns = [
                "_".join(str(part) for part in col if part)
                for col in data.columns
            ]
    data = data.loc[:, ~pd.Index(data.columns).duplicated()]
    return data


@st.cache_data(ttl=300, show_spinner=False)
def get_history(ticker, period, interval="1d"):
    raw = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    return clean_history(raw)


@st.cache_data(ttl=900, show_spinner=False)
def get_company_info(ticker):
    try:
        return yf.Ticker(ticker).info or {}
    except Exception:
        return {}


@st.cache_data(ttl=900, show_spinner=False)
def get_financial_statements(ticker):
    try:
        obj = yf.Ticker(ticker)
        return {
            "income": obj.financials,
            "balance": obj.balance_sheet,
            "cashflow": obj.cashflow,
        }
    except Exception:
        return {"income": pd.DataFrame(), "balance": pd.DataFrame(), "cashflow": pd.DataFrame()}


@st.cache_data(ttl=900, show_spinner=False)
def get_news(ticker):
    try:
        return yf.Ticker(ticker).news or []
    except Exception:
        return []


@st.cache_data(ttl=300, show_spinner=False)
def get_index_history(symbol, period="1y"):
    return get_history(symbol, period)


def close_series(data):
    if data.empty or "Close" not in data.columns:
        return pd.Series(dtype=float)
    result = pd.to_numeric(data["Close"], errors="coerce").dropna()
    result.name = "Close"
    return result


def add_indicators(data):
    out = data.copy()
    close = pd.to_numeric(out["Close"], errors="coerce")
    out["SMA 20"] = close.rolling(20).mean()
    out["SMA 50"] = close.rolling(50).mean()
    out["EMA 20"] = close.ewm(span=20, adjust=False).mean()
    out["EMA 50"] = close.ewm(span=50, adjust=False).mean()
    out["EMA 200"] = close.ewm(span=200, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    out["RSI 14"] = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    out["MACD"] = ema12 - ema26
    out["MACD Signal"] = out["MACD"].ewm(span=9, adjust=False).mean()
    out["MACD Histogram"] = out["MACD"] - out["MACD Signal"]

    middle = close.rolling(20).mean()
    std = close.rolling(20).std()
    out["BB Upper"] = middle + 2 * std
    out["BB Lower"] = middle - 2 * std

    if "High" in out and "Low" in out:
        previous_close = close.shift(1)
        tr = pd.concat(
            [
                pd.to_numeric(out["High"], errors="coerce") - pd.to_numeric(out["Low"], errors="coerce"),
                (pd.to_numeric(out["High"], errors="coerce") - previous_close).abs(),
                (pd.to_numeric(out["Low"], errors="coerce") - previous_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        out["ATR 14"] = tr.rolling(14).mean()

    if "Volume" in out:
        volume = pd.to_numeric(out["Volume"], errors="coerce")
        out["Volume SMA 20"] = volume.rolling(20).mean()
    return out


def latest_statement_value(statement, possible_names):
    if statement is None or statement.empty:
        return np.nan
    for name in possible_names:
        if name in statement.index:
            row = statement.loc[name].dropna()
            if not row.empty:
                return number(row.iloc[0])
    return np.nan


def statement_series(statement, possible_names):
    if statement is None or statement.empty:
        return pd.Series(dtype=float)
    for name in possible_names:
        if name in statement.index:
            series = pd.to_numeric(statement.loc[name], errors="coerce").dropna()
            if not series.empty:
                return series.sort_index()
    return pd.Series(dtype=float)


def cagr(series, years):
    series = pd.to_numeric(series, errors="coerce").dropna()
    if len(series) < 2:
        return np.nan
    # Statements are generally newest-first in yfinance; sort chronologically.
    series = series.sort_index()
    start, end = number(series.iloc[0]), number(series.iloc[-1])
    if pd.isna(start) or pd.isna(end) or start <= 0 or end <= 0:
        return np.nan
    actual_years = max((series.index[-1] - series.index[0]).days / 365.25, 0.5)
    return (end / start) ** (1 / min(actual_years, years)) - 1


def safe_info_metric(info, key, kind="number"):
    value = info.get(key)
    if kind == "percent":
        return fmt_pct(value)
    if kind == "inr":
        return fmt_inr(value)
    if kind == "cr":
        return fmt_cr(value)
    return fmt_num(value)


def make_price_chart(indicators):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=indicators.index, y=indicators["Close"], name="Price", line=dict(width=2, color="#38bdf8")))
    for col, color in [("EMA 20", "#f59e0b"), ("EMA 50", "#a78bfa"), ("EMA 200", "#34d399")]:
        if col in indicators and indicators[col].notna().any():
            fig.add_trace(go.Scatter(x=indicators.index, y=indicators[col], name=col, line=dict(width=1.4, color=color)))
    fig.update_layout(
        template="plotly_dark", height=470, paper_bgcolor="#0b1120",
        plot_bgcolor="#111827", hovermode="x unified",
        xaxis_title="Date", yaxis_title="Adjusted price (₹)",
        legend=dict(orientation="h", y=1.12),
        margin=dict(l=10, r=10, t=35, b=10),
    )
    return fig


def metric_or_na(label, value, help_text=None):
    st.metric(label, value if value not in (None, "") else "N/A", help=help_text)


# ----------------------------- SIDEBAR -----------------------------

st.sidebar.title("📈 EQUITYLENS")
st.sidebar.caption("INDIAN EQUITY INTELLIGENCE")
company = st.sidebar.selectbox("Select company", list(STOCK_OPTIONS.keys()))
custom_ticker = st.sidebar.text_input("Or enter a Yahoo Finance ticker", placeholder="e.g. WIPRO.NS")
ticker = custom_ticker.strip().upper() if custom_ticker.strip() else STOCK_OPTIONS[company]
period = st.sidebar.selectbox("Historical period", ["1mo", "3mo", "6mo", "1y", "2y", "5y", "10y"], index=3)
st.sidebar.markdown("---")
st.sidebar.caption("Data: Yahoo Finance via yfinance")
st.sidebar.caption("Prices and company data may be delayed, incomplete or unavailable.")
st.sidebar.caption("For educational research only. Not investment advice.")

# ----------------------------- DATA LOAD -----------------------------

st.title("EquityLens")
st.caption("INDIAN EQUITY MARKET | RESEARCH, VALUATION & RISK ANALYTICS")
st.markdown("---")

with st.spinner(f"Loading market data for {ticker}..."):
    history = get_history(ticker, period)
    info = get_company_info(ticker)

if history.empty or "Close" not in history.columns:
    st.error(f"No usable price history was returned for **{ticker}**. Check the ticker symbol or try again later.")
    st.stop()

prices = close_series(history)
if len(prices) < 2:
    st.error("Not enough historical observations to analyse this security.")
    st.stop()

history = history.copy()
history["Close"] = prices
indicators = add_indicators(history)
current_price = number(prices.iloc[-1])
previous_price = number(prices.iloc[-2])
daily_change = (current_price / previous_price - 1) * 100 if previous_price else np.nan
company_name = info.get("longName") or info.get("shortName") or (company if not custom_ticker else ticker)

# ----------------------------- TOP SUMMARY -----------------------------

st.subheader("Market Snapshot")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Latest Price", fmt_inr(current_price), fmt_pct(daily_change, already_percent=True))
m2.metric("Market Capitalisation", fmt_cr(info.get("marketCap")))
m3.metric("52-week High", fmt_inr(info.get("fiftyTwoWeekHigh")))
m4.metric("52-week Low", fmt_inr(info.get("fiftyTwoWeekLow")))

with st.expander("NIFTY 50 and BANK NIFTY snapshot", expanded=False):
    ix1, ix2 = st.columns(2)
    for col, label, symbol in [(ix1, "NIFTY 50", "^NSEI"), (ix2, "BANK NIFTY", "^NSEBANK")]:
        idx = get_index_history(symbol, "5d")
        idx_close = close_series(idx)
        with col:
            if len(idx_close) >= 2:
                chg = (idx_close.iloc[-1] / idx_close.iloc[-2] - 1) * 100
                st.metric(label, fmt_num(idx_close.iloc[-1]), fmt_pct(chg, already_percent=True))
            else:
                st.metric(label, "Unavailable")

# ----------------------------- ANALYSIS NAVIGATION -----------------------------

tabs = st.tabs([
    "Overview",
    "Technical",
    "Fundamentals",
    "Valuation",
    "Risk",
    "Peer Comparison",
    "News",
    "Portfolio",
])

# ============================= OVERVIEW =============================

with tabs[0]:
    st.subheader(f"{company_name} — Research Overview")
    st.plotly_chart(make_price_chart(indicators), use_container_width=True)

    perf_cols = st.columns(4)
    for col, label, period_key in zip(perf_cols, ["1 month", "3 months", "6 months", "1 year"], ["1mo", "3mo", "6mo", "1y"]):
        sample = get_history(ticker, period_key)
        sample_close = close_series(sample)
        if len(sample_close) >= 2:
            ret = (sample_close.iloc[-1] / sample_close.iloc[0] - 1) * 100
            col.metric(label, fmt_pct(ret, already_percent=True))
        else:
            col.metric(label, "N/A")

    st.markdown("#### Company profile")
    profile_cols = st.columns(3)
    profile_cols[0].write(f"**Sector**  \n{info.get('sector', 'N/A')}")
    profile_cols[1].write(f"**Industry**  \n{info.get('industry', 'N/A')}")
    profile_cols[2].write(f"**Exchange / ticker**  \n{ticker}")
    summary = info.get("longBusinessSummary")
    if summary:
        with st.expander("Business description"):
            st.write(summary)
    else:
        st.info("A company description was not provided by the data source.")

    st.markdown("#### Recent price observations")
    display_cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in history.columns]
    if display_cols:
        st.dataframe(history[display_cols].tail(10).sort_index(ascending=False), use_container_width=True)

# ============================= TECHNICAL =============================

with tabs[1]:
    st.subheader("Technical Analysis")
    st.caption("Indicators are calculated from the selected historical price series.")
    price_fig = make_price_chart(indicators)
    st.plotly_chart(
        price_fig,
        use_container_width=True,
        key="technical_price_chart"
    )
    last = indicators.iloc[-1]
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("RSI (14)", fmt_num(last.get("RSI 14")))
    t2.metric("MACD", fmt_num(last.get("MACD")))
    t3.metric("MACD Signal", fmt_num(last.get("MACD Signal")))
    t4.metric("ATR (14)", fmt_inr(last.get("ATR 14")))

    rsi = number(last.get("RSI 14"))
    if pd.notna(rsi):
        if rsi >= 70:
            st.warning("RSI is above 70. This is commonly described as an overbought zone; it is not a standalone sell signal.")
        elif rsi <= 30:
            st.info("RSI is below 30. This is commonly described as an oversold zone; it is not a standalone buy signal.")
        else:
            st.success("RSI is between 30 and 70.")
    else:
        st.info("RSI is unavailable for the selected data window.")

    st.markdown("#### MACD")

        # MACD CHART
    macd_fig = go.Figure()

    macd_fig.add_trace(go.Scatter(
        x=indicators.index,
        y=indicators["MACD"],
        name="MACD",
        line=dict(color="#38bdf8")
    ))

    macd_fig.add_trace(go.Scatter(
        x=indicators.index,
        y=indicators["MACD Signal"],
        name="Signal",
        line=dict(color="#f59e0b")
    ))

    macd_fig.add_trace(go.Bar(
        x=indicators.index,
        y=indicators["MACD Histogram"],
        name="Histogram",
        opacity=0.5
    ))

    macd_fig.update_layout(
        template="plotly_dark",
        height=330,
        paper_bgcolor="#0b1120",
        plot_bgcolor="#111827"
    )

    st.plotly_chart(
        macd_fig,
        use_container_width=True,
        key="macd_chart"
    )

    # BOLLINGER BANDS
    st.markdown("#### Bollinger Bands")

    bb_fig = go.Figure()

    bb_fig.add_trace(go.Scatter(
        x=indicators.index,
        y=indicators["BB Upper"],
        name="Upper Band"
    ))

    bb_fig.add_trace(go.Scatter(
        x=indicators.index,
        y=indicators["Close"],
        name="Stock Price"
    ))

    bb_fig.add_trace(go.Scatter(
        x=indicators.index,
        y=indicators["BB Lower"],
        name="Lower Band"
    ))

    bb_fig.update_layout(
        template="plotly_dark",
        height=330,
        paper_bgcolor="#0b1120",
        plot_bgcolor="#111827"
    )

    st.plotly_chart(
        bb_fig,
        use_container_width=True,
        key="bollinger_chart"
    )

    if "Volume" in indicators.columns:
        st.markdown("#### Trading volume")
        vol_fig = go.Figure()
        vol_fig.add_trace(go.Bar(x=indicators.index, y=indicators["Volume"], name="Volume"))
        if indicators["Volume SMA 20"].notna().any():
            vol_fig.add_trace(go.Scatter(x=indicators.index, y=indicators["Volume SMA 20"], name="20-day average volume"))
        vol_fig.update_layout(template="plotly_dark", height=300, paper_bgcolor="#0b1120", plot_bgcolor="#111827")
        st.plotly_chart(vol_fig, use_container_width=True)

    st.markdown("#### Indicator reference")
    st.dataframe(indicators[["Close", "EMA 20", "EMA 50", "EMA 200", "RSI 14", "MACD", "MACD Signal", "BB Upper", "BB Lower"]].tail(15).sort_index(ascending=False), use_container_width=True)

# ============================= FUNDAMENTALS =============================

with tabs[2]:
    st.subheader("Fundamental Analysis")
    st.caption("Company ratios are reported by Yahoo Finance where available; definitions and periods may differ by company.")
    f1, f2, f3, f4 = st.columns(4)
    f1.metric("Trailing P/E", safe_info_metric(info, "trailingPE"))
    f2.metric("Forward P/E", safe_info_metric(info, "forwardPE"))
    f3.metric("Price / Book", safe_info_metric(info, "priceToBook"))
    f4.metric("PEG Ratio", safe_info_metric(info, "trailingPegRatio"))

    f5, f6, f7, f8 = st.columns(4)
    f5.metric("Return on Equity", safe_info_metric(info, "returnOnEquity", "percent"))
    f6.metric("Profit Margin", safe_info_metric(info, "profitMargins", "percent"))
    f7.metric("Operating Margin", safe_info_metric(info, "operatingMargins", "percent"))
    f8.metric("Debt / Equity", safe_info_metric(info, "debtToEquity"))

    f9, f10, f11, f12 = st.columns(4)
    f9.metric("Revenue", fmt_cr(info.get("totalRevenue")))
    f10.metric("Net Income", fmt_cr(info.get("netIncomeToCommon")))
    f11.metric("Free Cash Flow", fmt_cr(info.get("freeCashflow")))
    f12.metric("Dividend Yield", safe_info_metric(info, "dividendYield", "percent"))

    statements = get_financial_statements(ticker)
    income = statements["income"]
    balance = statements["balance"]
    cashflow = statements["cashflow"]

    st.markdown("#### Annual financial statements")
    statement_choice = st.selectbox("Choose statement", ["Income Statement", "Balance Sheet", "Cash Flow"])
    selected_statement = {"Income Statement": income, "Balance Sheet": balance, "Cash Flow": cashflow}[statement_choice]
    if selected_statement is not None and not selected_statement.empty:
        st.dataframe(selected_statement, use_container_width=True)
    else:
        st.info(f"{statement_choice} is not available from the current data source.")

    st.markdown("#### Growth indicators")
    revenue_series = statement_series(income, ["Total Revenue", "Operating Revenue", "Revenue"])
    net_income_series = statement_series(income, ["Net Income", "Net Income Common Stockholders", "Net Income From Continuing Operations"])
    growth1, growth2 = st.columns(2)
    growth1.metric("Revenue CAGR (available statement period)", fmt_pct(cagr(revenue_series, 5)))
    growth2.metric("Net income CAGR (available statement period)", fmt_pct(cagr(net_income_series, 5)))
    st.caption("CAGR is calculated only when at least two positive statement observations are available. It is not a forecast.")

    if not income.empty:
        rev = statement_series(income, ["Total Revenue", "Operating Revenue", "Revenue"])
        ni = statement_series(income, ["Net Income", "Net Income Common Stockholders", "Net Income From Continuing Operations"])
        if not rev.empty or not ni.empty:
            fig = go.Figure()
            if not rev.empty:
                fig.add_trace(go.Bar(x=[str(x.date()) if hasattr(x, "date") else str(x) for x in rev.index], y=rev.values, name="Revenue"))
            if not ni.empty:
                fig.add_trace(go.Scatter(x=[str(x.date()) if hasattr(x, "date") else str(x) for x in ni.index], y=ni.values, name="Net income", mode="lines+markers", yaxis="y2"))
            fig.update_layout(template="plotly_dark", height=370, paper_bgcolor="#0b1120", plot_bgcolor="#111827", yaxis=dict(title="Revenue"), yaxis2=dict(title="Net income", overlaying="y", side="right"))
            st.plotly_chart(fig, use_container_width=True)

# ============================= VALUATION =============================

with tabs[3]:
    st.subheader("Valuation Analysis")
    st.caption("Valuation tools are assumption-driven. Outputs are scenarios, not target prices or recommendations.")
    v1, v2, v3, v4 = st.columns(4)
    v1.metric("Trailing P/E", safe_info_metric(info, "trailingPE"))
    v2.metric("Forward P/E", safe_info_metric(info, "forwardPE"))
    v3.metric("Price / Book", safe_info_metric(info, "priceToBook"))
    v4.metric("EV / EBITDA", safe_info_metric(info, "enterpriseToEbitda"))

    st.markdown("#### Simplified discounted cash flow scenario")
    st.write("Enter an annual free-cash-flow estimate and assumptions. The model discounts projected cash flows and a terminal value.")
    default_fcf = number(info.get("freeCashflow"))
    if pd.isna(default_fcf) or default_fcf <= 0:
        default_fcf = 1000000000.0
    d1, d2, d3 = st.columns(3)
    with d1:
        base_fcf = st.number_input("Base annual free cash flow (₹)", min_value=0.0, value=float(default_fcf), step=10000000.0, format="%.0f")
        growth_rate = st.number_input("Annual FCF growth (%)", min_value=-50.0, max_value=100.0, value=8.0, step=1.0)
    with d2:
        discount_rate = st.number_input("Discount rate / WACC (%)", min_value=0.1, max_value=50.0, value=12.0, step=0.5)
        terminal_growth = st.number_input("Terminal growth (%)", min_value=-10.0, max_value=20.0, value=4.0, step=0.5)
    with d3:
        projection_years = st.number_input("Projection years", min_value=3, max_value=10, value=5, step=1)
        shares_outstanding = number(info.get("sharesOutstanding"))
        shares_input = st.number_input("Shares outstanding", min_value=1.0, value=float(shares_outstanding if pd.notna(shares_outstanding) and shares_outstanding > 0 else 1000000000.0), step=1000000.0, format="%.0f")

    if st.button("Calculate DCF scenario", type="primary"):
        wacc = discount_rate / 100
        g = growth_rate / 100
        tg = terminal_growth / 100
        if wacc <= tg:
            st.error("Discount rate must be greater than terminal growth rate.")
        elif base_fcf <= 0 or shares_input <= 0:
            st.error("Enter positive free cash flow and shares outstanding.")
        else:
            projected = [base_fcf * ((1 + g) ** year) for year in range(1, int(projection_years) + 1)]
            pv_cashflows = [fcf / ((1 + wacc) ** year) for year, fcf in enumerate(projected, start=1)]
            terminal_value = projected[-1] * (1 + tg) / (wacc - tg)
            pv_terminal = terminal_value / ((1 + wacc) ** int(projection_years))
            equity_value = sum(pv_cashflows) + pv_terminal
            value_per_share = equity_value / shares_input
            st.success(f"Illustrative DCF value per share: {fmt_inr(value_per_share)}")
            st.write(f"Present value of projected cash flows: **{fmt_cr(sum(pv_cashflows))}**")
            st.write(f"Present value of terminal value: **{fmt_cr(pv_terminal)}**")
            st.dataframe(pd.DataFrame({"Year": range(1, int(projection_years) + 1), "Projected FCF (₹)": projected, "Present value (₹)": pv_cashflows}), use_container_width=True)
            st.caption("This simplified model does not automatically adjust enterprise value for debt, cash, minority interests or other claims. Validate all assumptions independently.")

# ============================= RISK =============================

with tabs[4]:
    st.subheader("Risk Analysis")
    st.caption("Historical risk statistics use daily adjusted-price returns and are backward-looking.")
    returns = prices.pct_change().dropna()
    annual_vol = returns.std() * np.sqrt(252) if len(returns) > 1 else np.nan
    annual_return = (prices.iloc[-1] / prices.iloc[0]) ** (252 / max(len(returns), 1)) - 1 if len(returns) > 1 and prices.iloc[0] > 0 else np.nan
    daily_rf = 0.0
    sharpe = ((returns.mean() - daily_rf) / returns.std() * np.sqrt(252)) if len(returns) > 1 and returns.std() > 0 else np.nan
    wealth = (1 + returns).cumprod()
    drawdown = wealth / wealth.cummax() - 1 if not wealth.empty else pd.Series(dtype=float)
    max_drawdown = drawdown.min() if not drawdown.empty else np.nan
    var_95 = returns.quantile(0.05) if len(returns) > 1 else np.nan

    r1, r2, r3, r4, r5 = st.columns(5)
    r1.metric("Annualised volatility", fmt_pct(annual_vol))
    r2.metric("Annualised historical return", fmt_pct(annual_return))
    r3.metric("Sharpe ratio*", fmt_num(sharpe))
    r4.metric("Maximum drawdown", fmt_pct(max_drawdown))
    r5.metric("Daily VaR (95%)", fmt_pct(var_95))

    st.caption("*Sharpe ratio here assumes a 0% risk-free rate. VaR is the historical 5th percentile daily return, not a maximum-loss estimate.")

    benchmark = close_series(get_index_history("^NSEI", period))
    aligned = pd.concat([returns.rename("Stock"), benchmark.pct_change().rename("NIFTY 50")], axis=1).dropna()
    if len(aligned) >= 20 and aligned["NIFTY 50"].var() > 0:
        beta = aligned["Stock"].cov(aligned["NIFTY 50"]) / aligned["NIFTY 50"].var()
        corr = aligned["Stock"].corr(aligned["NIFTY 50"])
        b1, b2 = st.columns(2)
        b1.metric("Beta vs NIFTY 50", fmt_num(beta))
        b2.metric("Correlation vs NIFTY 50", fmt_num(corr))
    else:
        st.info("Not enough overlapping observations to calculate beta and correlation against NIFTY 50.")

    if not drawdown.empty:
        dd_fig = go.Figure()
        dd_fig.add_trace(go.Scatter(x=drawdown.index, y=drawdown * 100, fill="tozeroy", name="Drawdown (%)", line=dict(color="#f87171")))
        dd_fig.update_layout(template="plotly_dark", height=330, paper_bgcolor="#0b1120", plot_bgcolor="#111827", yaxis_title="Drawdown (%)")
        st.plotly_chart(dd_fig, use_container_width=True)

    hist_fig = go.Figure()
    hist_fig.add_trace(go.Histogram(x=returns * 100, nbinsx=45, name="Daily returns"))
    hist_fig.update_layout(template="plotly_dark", height=330, paper_bgcolor="#0b1120", plot_bgcolor="#111827", xaxis_title="Daily return (%)", yaxis_title="Frequency")
    st.plotly_chart(hist_fig, use_container_width=True)

# ============================= PEER COMPARISON =============================

with tabs[5]:
    st.subheader("Peer & Sector Comparison")
    st.caption("Peer metrics are fetched individually. Compare like-for-like businesses and verify reporting periods before drawing conclusions.")
    default_peers = PEER_DEFAULTS.get(ticker, "RELIANCE.NS, HDFCBANK.NS, TCS.NS")
    peer_text = st.text_input("Peer tickers (comma-separated)", value=default_peers, help="Use Yahoo Finance symbols, e.g. INFY.NS, HCLTECH.NS")
    peer_tickers = [p.strip().upper() for p in peer_text.split(",") if p.strip()]
    compare_tickers = list(dict.fromkeys([ticker] + peer_tickers))[:8]

    if st.button("Load peer comparison"):
        rows = []
        progress = st.progress(0)
        for i, symbol in enumerate(compare_tickers):
            peer_info = get_company_info(symbol)
            rows.append({
                "Ticker": symbol,
                "Company": peer_info.get("shortName") or peer_info.get("longName") or symbol,
                "Price (₹)": number(peer_info.get("currentPrice") or peer_info.get("regularMarketPrice")),
                "Market Cap (₹ Cr)": number(peer_info.get("marketCap")) / 1e7 if pd.notna(number(peer_info.get("marketCap"))) else np.nan,
                "P/E": number(peer_info.get("trailingPE")),
                "P/B": number(peer_info.get("priceToBook")),
                "ROE (%)": number(peer_info.get("returnOnEquity")) * 100 if pd.notna(number(peer_info.get("returnOnEquity"))) else np.nan,
                "Profit Margin (%)": number(peer_info.get("profitMargins")) * 100 if pd.notna(number(peer_info.get("profitMargins"))) else np.nan,
                "Debt/Equity": number(peer_info.get("debtToEquity")),
            })
            progress.progress((i + 1) / len(compare_tickers))
        comparison = pd.DataFrame(rows)
        st.session_state["equitylens_peer_comparison"] = comparison

    if "equitylens_peer_comparison" in st.session_state:
        comparison = st.session_state["equitylens_peer_comparison"]
        st.dataframe(comparison, use_container_width=True)
        if comparison["P/E"].notna().sum() >= 2:
            pe_fig = go.Figure(go.Bar(x=comparison["Ticker"], y=comparison["P/E"], name="P/E"))
            pe_fig.update_layout(template="plotly_dark", height=320, paper_bgcolor="#0b1120", plot_bgcolor="#111827", yaxis_title="Trailing P/E")
            st.plotly_chart(pe_fig, use_container_width=True)
    else:
        st.info("Enter peer tickers and click **Load peer comparison** to retrieve comparable metrics.")

# ============================= NEWS =============================

with tabs[6]:
    st.subheader("Company News & Events")
    news_items = get_news(ticker)
    if not news_items:
        st.info("No news items were returned for this ticker. News availability varies by company and data source.")
    else:
        for item in news_items[:15]:
            content = item.get("content", item)
            title = content.get("title") or item.get("title") or "Untitled news item"
            publisher = content.get("provider", {}).get("displayName") if isinstance(content.get("provider"), dict) else item.get("publisher", "Source unavailable")
            link = content.get("canonicalUrl", {}).get("url") if isinstance(content.get("canonicalUrl"), dict) else item.get("link")
            pub_date = content.get("pubDate") or item.get("providerPublishTime")
            with st.container(border=True):
                st.markdown(f"**{title}**")
                meta = f"{publisher or 'Publisher unavailable'}"
                if pub_date:
                    try:
                        if isinstance(pub_date, (int, float)):
                            meta += " · " + datetime.fromtimestamp(pub_date).strftime("%d %b %Y, %H:%M")
                        else:
                            meta += " · " + str(pub_date)
                    except Exception:
                        pass
                st.caption(meta)
                if link:
                    st.markdown(f"[Read article]({link})")
    st.caption("News headlines and links are supplied by Yahoo Finance and may be incomplete. EquityLens does not independently verify publisher content.")

# ============================= PORTFOLIO =============================

with tabs[7]:
    st.subheader("Investment & Position Calculator")
    st.caption("Single-position calculator. Brokerage, taxes, dividends, slippage and corporate actions are excluded.")
    p1, p2, p3 = st.columns(3)
    with p1:
        quantity = st.number_input("Number of shares", min_value=1, value=10, step=1)
    with p2:
        buy_price = st.number_input("Average purchase price (₹)", min_value=0.01, value=float(current_price), step=1.0)
    with p3:
        extra_costs = st.number_input("Other costs (₹)", min_value=0.0, value=0.0, step=10.0)
    invested = quantity * buy_price + extra_costs
    market_value = quantity * current_price
    pnl = market_value - invested
    pnl_pct = pnl / invested * 100 if invested > 0 else np.nan
    p4, p5, p6 = st.columns(3)
    p4.metric("Total cost", fmt_inr(invested))
    p5.metric("Current market value", fmt_inr(market_value))
    p6.metric("Unrealised P/L", fmt_inr(pnl), fmt_pct(pnl_pct, already_percent=True))

    st.markdown("#### Return scenario calculator")
    s1, s2 = st.columns(2)
    with s1:
        target_return = st.slider("Hypothetical price return (%)", min_value=-80, max_value=200, value=15, step=5)
    with s2:
        target_price = current_price * (1 + target_return / 100)
        st.metric("Hypothetical price", fmt_inr(target_price))
        st.metric("Hypothetical position value", fmt_inr(target_price * quantity))

    st.markdown("#### Export current price history")
    csv_data = history.to_csv().encode("utf-8")
    st.download_button("Download price history CSV", data=csv_data, file_name=f"{ticker.replace('.', '_')}_price_history.csv", mime="text/csv")

# ----------------------------- FOOTER -----------------------------

st.markdown("---")
st.caption("EQUITYLENS © 2026 | Built for financial research and education.")
st.caption("Data availability, definitions and update frequency depend on Yahoo Finance. Verify financial statements and corporate disclosures from official exchange/company filings before relying on them.")
