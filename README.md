# EquityLens

[Open the research workspace](https://equitylens-mg-2a7e6.fluffypaver5.chatgpt.site)

Start in **Research** and select **Run research**. Pick one figure in the brief and follow it back to the filing. Then change the discount rate in the five-year cash flow model and compare the result with the peer range.

![Equity research workspace](https://equitylens-mg-2a7e6.fluffypaver5.chatgpt.site/walkthrough.png)

The demo uses synthetic companies. Annual figures and trailing four-quarter flows are shown separately so you can check which period feeds the valuation. The local service adds filing search and OCR for scanned pages. Review extracted figures against the document before using them.

The earlier Python app is in [legacy](legacy).

## Run locally

Use a Python 3.12 virtual environment. From the repository root, run

```sh
python setup_assets.py
python -m pip install -r requirements.txt
python serve.py
```

The setup script verifies a [versioned asset pack](https://equitylens-mg-2a7e6.fluffypaver5.chatgpt.site/assets-a15d3edf3c.zip) with SHA-256. For an offline install, pass the downloaded ZIP path to the script.

Open http://127.0.0.1:8002. The public demo runs in the browser. The local service is for workflows that need a backend. Vapi calls are optional.

[Implementation notes](ENGINEERING.md) · [Checks](VALIDATION.md) · [Voice setup](VOICE.md) · [Deployment](DEPLOY.md)
