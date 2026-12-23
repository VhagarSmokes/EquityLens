# EquityLens

**[Open EquityLens ↗](https://equitylens-brown.vercel.app)** · [How it works](docs/methods.md) · [Tests](docs/testing.md)

An equity research terminal for Indian stocks. Check a price against its trading date, inspect the financial statements and test a valuation.

![EquityLens dashboard](docs/equitylens.png)

Yahoo Finance supplies daily prices through yfinance. Quotes can be delayed. The data source menu switches between provider data and a separate synthetic demo.

## Follow a number back to its source

1. Select **Research → Full review → Run research**.
2. Pick a figure in the brief and check its reporting period. Annual statements and trailing four-quarter flows can cover different dates.
3. Change the discount rate in the five-year valuation and compare the implied value with the peer range.

The filing cutoff applies to the documents searched. It doesn’t rewind the rest of the financial snapshot, so an earlier cutoff alone won’t reproduce a historical valuation.

[finance.js](finance.js) contains the calculations. [orchestrator.js](orchestrator.js) combines the results with filing evidence. The [filings](filings) module handles local document search and extraction.

## Run locally

From a Python 3.12 virtual environment, run

```sh
python setup_assets.py
python -m pip install -r requirements.txt
python serve.py
```

Open http://127.0.0.1:8002.

[Voice setup](docs/voice.md) · [Deployment](docs/deployment.md)
