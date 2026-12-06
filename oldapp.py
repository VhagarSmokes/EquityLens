
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go

# ---------------- PAGE CONFIG ----------------

st.set_page_config(
    page_title="EquityLens | Indian Market Intelligence",
    page_icon="📈",
    layout="wide"
)

# ---------------- DESIGN ----------------

st.markdown("""
<style>
.stApp {
    background-color: #0b1120;
    color: #e5e7eb;
}
[data-testid="stSidebar"] {
    background-color: #111827;
}
.metric-card {
    background: #172033;
    padding: 20px;
    border: 1px solid #273449;
    border-radius: 12px;
}
h1, h2, h3 {
    color: #f8fafc;
}
</style>
""", unsafe_allow_html=True)

# ---------------- FUNCTIONS ----------------

@st.cache_data(ttl=300)
def get_stock_data(ticker, period):
    return yf.download(
        ticker,
        period=period,
        interval="1d",
        auto_adjust=True,
        progress=False
    )

def get_close(data):
    if isinstance(data.columns, pd.MultiIndex):
        return data["Close"].iloc[:, 0].dropna()
    return data["Close"].dropna()

def calculate_rsi(prices, period=14):
    delta = prices.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/period, min_periods=period
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/period, min_periods=period
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

# ---------------- SIDEBAR ----------------

st.sidebar.title("📈 EQUITYLENS")
st.sidebar.caption("INDIAN EQUITY INTELLIGENCE")

stock_options = {
    "Reliance Industries": "RELIANCE.NS",
    "HDFC Bank": "HDFCBANK.NS",
    "ICICI Bank": "ICICIBANK.NS",
    "TCS": "TCS.NS",
    "Infosys": "INFY.NS",
    "ITC": "ITC.NS",
    "Tata Motors": "TMPV.NS",
    "Bharti Airtel": "BHARTIARTL.NS",
    "State Bank of India": "SBIN.NS",
    "Larsen & Toubro": "LT.NS"
}

company = st.sidebar.selectbox(
    "Select company",
    list(stock_options.keys())
)

custom_ticker = st.sidebar.text_input(
    "Or enter a Yahoo Finance ticker",
    placeholder="e.g. WIPRO.NS"
)

ticker = custom_ticker.strip().upper() if custom_ticker.strip() else stock_options[company]

period = st.sidebar.selectbox(
    "Historical period",
    ["1mo", "3mo", "6mo", "1y", "2y", "5y"],
    index=3
)

st.sidebar.caption("Data source: Yahoo Finance")
st.sidebar.caption("Educational research tool, not investment advice.")

# ---------------- HEADER ----------------

st.title("EquityLens")
st.caption("INDIAN STOCK MARKET | RESEARCH & ANALYTICS")

st.markdown("---")

# ---------------- MARKET OVERVIEW ----------------

st.subheader("Market Overview")

col1, col2 = st.columns(2)

@st.cache_data(ttl=300)
def get_market_index(symbol):
    data = yf.download(
        symbol,
        period="5d",
        interval="1d",
        auto_adjust=True,
        progress=False
    )
    return get_close(data)

with col1:
    try:
        nifty = get_market_index("^NSEI")
        if len(nifty) >= 2:
            change = (nifty.iloc[-1] / nifty.iloc[-2] - 1) * 100
            st.metric("NIFTY 50", f"{nifty.iloc[-1]:,.2f}", f"{change:.2f}%")
        else:
            st.metric("NIFTY 50", "Unavailable")
    except Exception:
        st.metric("NIFTY 50", "Data unavailable")

with col2:
    try:
        bank = get_market_index("^NSEBANK")
        if len(bank) >= 2:
            change = (bank.iloc[-1] / bank.iloc[-2] - 1) * 100
            st.metric("BANK NIFTY", f"{bank.iloc[-1]:,.2f}", f"{change:.2f}%")
        else:
            st.metric("BANK NIFTY", "Unavailable")
    except Exception:
        st.metric("BANK NIFTY", "Data unavailable")

st.markdown("---")

# ---------------- STOCK ANALYSIS ----------------

st.subheader(f"{company if not custom_ticker else ticker} — Stock Analysis")

with st.spinner("Fetching market data..."):
    try:
        data = get_stock_data(ticker, period)

        if data.empty:
            st.error("No data found. Check the ticker symbol and try again.")
            st.stop()

        prices = get_close(data)

        if len(prices) < 2:
            st.error("Not enough historical data.")
            st.stop()

        current_price = float(prices.iloc[-1])
        previous_price = float(prices.iloc[-2])

        daily_change = (
            (current_price / previous_price) - 1
        ) * 100

        high = float(data["High"].iloc[-1].iloc[0]) if isinstance(data["High"].iloc[-1], pd.Series) else float(data["High"].iloc[-1])
        low = float(data["Low"].iloc[-1].iloc[0]) if isinstance(data["Low"].iloc[-1], pd.Series) else float(data["Low"].iloc[-1])

        metric1, metric2, metric3, metric4 = st.columns(4)

        metric1.metric("Latest Price", f"₹{current_price:,.2f}", f"{daily_change:.2f}%")
        metric2.metric("Previous Close", f"₹{previous_price:,.2f}")
        metric3.metric("Day High", f"₹{high:,.2f}")
        metric4.metric("Day Low", f"₹{low:,.2f}")

        # ---------------- INDICATORS ----------------

        prices = prices.copy()
        prices.name = "Close"

        prices_df = prices.to_frame()
        prices_df["SMA 20"] = prices.rolling(20).mean()
        prices_df["SMA 50"] = prices.rolling(50).mean()
        prices_df["RSI"] = calculate_rsi(prices)

        # ---------------- CHART ----------------

        st.markdown("### Historical Price Performance")

        chart = go.Figure()

        chart.add_trace(go.Scatter(
            x=prices_df.index,
            y=prices_df["Close"],
            name="Stock Price",
            line=dict(color="#38bdf8", width=2)
        ))

        chart.add_trace(go.Scatter(
            x=prices_df.index,
            y=prices_df["SMA 20"],
            name="20 Day SMA",
            line=dict(color="#f59e0b", width=1.5)
        ))

        chart.add_trace(go.Scatter(
            x=prices_df.index,
            y=prices_df["SMA 50"],
            name="50 Day SMA",
            line=dict(color="#a78bfa", width=1.5)
        ))

        chart.update_layout(
            template="plotly_dark",
            height=450,
            paper_bgcolor="#0b1120",
            plot_bgcolor="#111827",
            xaxis_title="Date",
            yaxis_title="Price (INR)",
            hovermode="x unified",
            legend=dict(orientation="h", y=1.1)
        )

        st.plotly_chart(chart, use_container_width=True)

        # ---------------- RSI ----------------

        st.markdown("### Technical Indicators")

        rsi_value = prices_df["RSI"].iloc[-1]

        rsi_col, sma_col = st.columns(2)

        with rsi_col:
            st.metric(
                "RSI (14)",
                f"{rsi_value:.2f}" if pd.notna(rsi_value) else "Unavailable"
            )

            if pd.notna(rsi_value):
                if rsi_value > 70:
                    st.warning("RSI indicates potentially overbought conditions.")
                elif rsi_value < 30:
                    st.info("RSI indicates potentially oversold conditions.")
                else:
                    st.success("RSI is in the neutral range.")

        with sma_col:
            sma20 = prices_df["SMA 20"].iloc[-1]
            if pd.notna(sma20):
                st.metric("20 Day Moving Average", f"₹{sma20:,.2f}")

        # ---------------- PORTFOLIO CALCULATOR ----------------

        st.markdown("---")
        st.subheader("Investment Calculator")

        calc1, calc2 = st.columns(2)

        with calc1:
            quantity = st.number_input(
                "Number of shares",
                min_value=1,
                value=10
            )

        with calc2:
            buying_price = st.number_input(
                "Your purchase price (₹)",
                min_value=0.01,
                value=1000.0
            )

        invested = quantity * buying_price
        market_value = quantity * current_price
        profit = market_value - invested
        returns = (profit / invested) * 100

        result1, result2, result3 = st.columns(3)

        result1.metric("Investment", f"₹{invested:,.2f}")
        result2.metric("Current Value", f"₹{market_value:,.2f}")
        result3.metric("Profit / Loss", f"₹{profit:,.2f}", f"{returns:.2f}%")

        st.caption(
            "Calculations exclude brokerage, taxes, dividends and other transaction costs."
        )


        # ---------------- FUNDAMENTAL ANALYSIS ----------------
        st.markdown("---")
        st.subheader("Fundamental Analysis")

        try:
            info = yf.Ticker(ticker).info

            def format_ratio(value):
                return f"{value:.2f}" if isinstance(value, (int, float)) else "N/A"

            def format_percent(value):
                return f"{value * 100:.2f}%" if isinstance(value, (int, float)) else "N/A"

            def format_market_cap(value):
                return f"₹{value / 10000000:,.2f} Cr" if isinstance(value, (int, float)) else "N/A"

            f1, f2, f3 = st.columns(3)

            with f1:
                st.metric("P/E Ratio", format_ratio(info.get("trailingPE")))
                st.metric("P/B Ratio", format_ratio(info.get("priceToBook")))

            with f2:
                st.metric("EPS", format_ratio(info.get("trailingEps")))
                st.metric("Return on Equity", format_percent(info.get("returnOnEquity")))

            with f3:
                st.metric("Debt to Equity", format_ratio(info.get("debtToEquity")))
                st.metric("Dividend Yield", format_percent(info.get("dividendYield")))

            st.metric("Market Capitalisation", format_market_cap(info.get("marketCap")))

            st.markdown("#### 52-Week Range")

            low = info.get("fiftyTwoWeekLow")
            high = info.get("fiftyTwoWeekHigh")

            if low is not None and high is not None:
                st.write(f"₹{low:,.2f} — ₹{high:,.2f}")
            else:
                st.write("52-week range unavailable.")

            st.markdown("#### Business Overview")
            summary = info.get("longBusinessSummary")

            if summary:
                st.write(summary)
            else:
                st.info("Business overview unavailable.")

        except Exception as fundamental_error:
            st.warning(f"Fundamental data unavailable: {fundamental_error}")

    except Exception as error:
        st.error("Something went wrong while retrieving or processing stock data.")
        st.caption(f"Technical details: {error}")

# ---------------- FOOTER ----------------

st.markdown("---")
st.caption(
    "EQUITYLENS © 2026 | Built for financial research and education."
)
