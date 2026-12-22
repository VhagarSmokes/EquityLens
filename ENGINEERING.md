# EquityLens · Technical field guide

[Installation](README.md) · [Tests](VALIDATION.md) · [Voice](VOICE.md) · [Interview questions](RELEASE.md)

## From question to research brief

An analyst can open **Research**, choose **Full review**, then **Run research**. Check the fiscal period, source, closing date, valuation inputs, evidence and warnings. The filing cutoff limits the documents, while the remaining analysis uses its own dated snapshot. A historical cutoff alone does not reconstruct an old investment decision. Export brief downloads JSON. The synthetic universe must never be interpreted as current prices.

~~~mermaid
flowchart TD
  U[Research desk] --> P[Plan requested tasks]
  P --> A[Annual and trailing flows]
  P --> B[FCFF and peer values]
  P --> C[Portfolio and market risk]
  P --> D[Filings by issuer and date]
  D --> R[Rank and verify excerpts]
  A --> V[Verify arithmetic and dates]
  B --> V
  C --> V
  R --> V
  V --> E[Brief with trace and warnings]
  E --> S[Optional private archive]
~~~

orchestrator.js selects bounded tasks and records timings. finance.js performs deterministic calculations. research.js supplies browser evidence and exposure analysis. An optional CPU classifier can add tasks, with explicit fallback to rules. One of the four [routing examples](evidence/filing-checks.txt) returned an extra task. Scores are cosine similarities, not calibrated probabilities. The checker flags a same-period revenue gap above 1% and an EPS bridge gap above 5%, with a one-rupee floor. These are review cues. Recomputing the same FCFF model checks consistency but cannot independently verify a provider's financial statements.

## Local accounts

From the application root, issue access in a private terminal. The printed value grants access. Reissuing the same user rotates the key. The reader plan can manage its own briefs. The research plan adds local semantic routing and access to the shared operator-curated index.

~~~sh
python -m pip install -r filings/requirements.txt
python accounts.py issue analyst --plan research
python serve.py
~~~

In the local browser open **Research archive**, enter the key, run research and save. Sign out when finished. Revoke with python accounts.py revoke analyst. The archive API accepts POST /api/v1/research with X-Research-Key and application/json. An example body is {"op":"list","ticker":"RELIANCE.NS","mode":"demo"}. The other operations are read, save, delete, plan and search. Search requires provider mode and an asof date. Unknown accounts, cross-owner reads and revoked keys are rejected. The cap is 200 reports per account and 30 events per minute. Archive entries are user-submitted reports. No independent certification is implied. The account applies to reports only. Other workspace preferences and holdings live in the browser. Use separate browser profiles on a shared machine.

~~~mermaid
erDiagram
  accounts ||--o{ snapshots : owns
  accounts ||..o{ audit : records
  accounts {
    text id PK
    text digest UK
    text plan
    int active
  }
  snapshots {
    int id PK
    text owner FK
    text ticker
    text mode
    text report
  }
  audit {
    text account
    int at
    text event
  }
  chunks {
    text ticker
    text version
    date period
    date filed
    int page
    int seq
    blob vector
  }
~~~

The default archive is private/research.sqlite3. EQUITYLENS_ARCHIVE can select a different private file. The filing index defaults to filings/private/filings.sqlite3. Stop writes before copying both. Reports may contain portfolio information. Private files are unencrypted at rest, so use a protected disk and keep backups private.

## Filings and extraction

Use authorized documents. VOICE.md describes the direct intake path. For ruled tables and scanned pages, install Tesseract with English language data and add the following Python dependencies. Replace example names and dates before indexing.

~~~sh
python -m pip install -r filings/extraction-requirements.txt
python filings/extract.py annual.pdf private/annual.txt --ocr
~~~

Review the extracted text and adjacent source manifest against the original PDF, especially minus signs, columns and units. Keep form-feed page boundaries. The tool uses OCR for pages with fewer than 20 native characters. Tables detected from ruling lines are appended as labelled rows and can repeat visible text. The tool does not automatically populate ratios. After review run the following.

~~~sh
python filings/search.py index EXAMPLE.NS 2025-03-31 2025-06-08 private/annual.txt
python filings/search.py search EXAMPLE.NS 2025-06-30 "capital expenditure"
python filings/check.py
python filings/check_routing.py
python -m pip install reportlab==4.4.10
python filings/check_extract.py
~~~

## Formula and provider assumptions

Ratios use the annual book. Margins divide gross profit, EBIT or net income by revenue. ROE and ROA use mean consecutive equity and assets. ROCE uses EBIT divided by assets less current liabilities. Current, quick and cash ratios divide current assets, cash plus receivables plus short-term investments, or cash alone by current liabilities. Leverage uses debt over equity and debt over assets. Interest cover uses EBIT over interest. Annual growth uses change over a positive prior value. Revenue CAGR uses elapsed fiscal years. Annual P/E and P/B divide market capitalization by income and equity. EV equals market capitalization plus debt less cash. EBITDA approximates EBIT plus depreciation. The median positive same-year peer P/E requires two usable peers and multiplies the subject's annual EPS. A peer set can span sectors.

Trailing totals sum only four consecutive quarterly flows. Portfolio analytics assume fixed quantities over common closes. The risk-free assumption appears on the risk panel. Dividend and split events come from optional feed fields. Ordinary price returns exclude dividend reinvestment. See README.md for DCF mechanics. An unavailable value is distinct from zero.

| Source | Coverage and refresh | Cost, access and limits | Reliability boundary |
| --- | --- | --- | --- |
| Synthetic browser fixture | Repeatable companies, periods and quotes | Bundled, no provider requests | Illustrative only |
| Yahoo Finance through yfinance | On-demand snapshots, statements, prices, sector, splits and dividends when returned | Local cache 5 minutes and feed budget 45 requests/minute. Provider limits, redistribution rights and commercial costs unverified | No service guarantee. Missing values and currency mismatches can block valuation |
| Reviewed issuer reports | Manually supplied annual, interim or ownership disclosures, refreshed on filing | No external API required. Operator must have rights to the input | Extraction and reported dates need review |
| [NSE market data](https://www.nseindia.com/market-data/real-time-data-subscription) | Candidate exchange feed for future licensed quotes | Confirm contracted segments, price, frequency and redistribution before integration | No entitlement, uptime measurement or connection supplied |
| [Kite Connect](https://kite.trade/docs/connect/v3/user/) | Candidate for user-approved holdings reconciliation | Verify application, current tariff and quotas. No keys supplied | Deferred. Require backend login exchange, user-scoped storage, revocation and audit before any read-only sync |

No live brokerage, order placement, billing, automated shareholding feed or autonomous investment advice. Local access tiers separate permissions only.

## Interview notes

- **Why specialist functions?** Their outputs have explicit periods, units and evidence. An unconstrained language model cannot safely resolve missing denominators. CPU routing adds semantic matching without giving a model control of money.
- **What fails at scale?** Requests rely on a bounded process cache and SQLite. Use a licensed ingestion service, dated snapshots and tenant-scoped database controls before expanding. Batch duplicate requests to avoid unnecessary quota use.
- **Resume line.** Built a research terminal with 20 annual measures, scenario-based cash-flow valuation, a traceable research planner and issuer-scoped filing search with page citations.

## Optional search infrastructure

The default index uses SQLite and a local quantized 384-dimensional MiniLM encoder. For PostgreSQL, install the driver with python -m pip install "psycopg[binary]==3.3.10". Set GENESIS_VECTOR_URL outside the repository to a private database with the vector extension available. With migration privileges run the command below, then switch to a role restricted to the application's data and required tables. Re-index original authorized sources after switching. Existing SQLite rows are not automatically copied.
~~~sh
python filings/semantic_pg.py filing
~~~

A B-tree narrows metadata. Exact cosine ordering in PostgreSQL returns at most 120 candidate excerpts before application ranking. This can exclude a lexical match outside that pool. Benchmark a larger collection before adopting a specialized nearest-neighbor index. SQLite scans the bounded collection directly. Filters serve retrieval scope, not identity isolation.

For optional local selection, set GENESIS_OLLAMA_MODEL to a model already installed on the machine running the service. The adapter uses the [local chat protocol](https://docs.ollama.com/api/chat) on 127.0.0.1 port 11434. It requests JSON, up to 80 output tokens and a 3,072-token context. It accepts only verified sentence IDs and constructs answers from exact excerpts. Up to nine sentences from at most three hits are considered. A timeout or invalid response gets one retry before local extraction. An empty selection abstains. Only use an operator-controlled local model for sensitive text. This adapter was tested with controlled inputs. No live model quality, latency or cost is claimed.
