# Change log

## 2026-12-21 · Expanded manual release

Updated serve.py, api/feed.py, research.js and the terminal. Added orchestrator.js, accounts.py, optional OCR and table extraction, semantic routing and pgvector. The provider adapter now keeps dividends, splits and adjusted closes separate from ordinary prices. See [engineering notes](ENGINEERING.md) and [journey tests](evidence/journeys.txt). Remote deployment is pending.

## 2026-12-21 · Voice and analytics

Cited filing search, a local semantic index, research exports, position history and portfolio risk. Added the optional Vapi web SDK, typed tools and accessible microphone controls. See [VOICE.md](VOICE.md) for verification and limitations.

## 2026-12-20 · Genesis implementation release

**Objective.** Prevent stale financial statements from affecting valuation, expose assumptions and improve financial navigation.

- Changed api/feed.py and index.html to validate request shape, limit concurrency, reject mixed-currency statements and replace full snapshots atomically. Replay fixtures cover an empty, foreign or out-of-order refresh.
- Added finance.js for annual calculations, five-year operating projections, scenario changes and sensitivity. Added terminal.js and terminal.css for source context, evidence checks, assumptions and export.
- Added serve.py, build_demo.py, isolated unit and browser tests, and a self-contained illustrative build. Existing comparison, risk, news, watchlist, model portfolio and note workflows are preserved.

The upstream archive was preserved. See the original SHA-256 in evidence/original.sha256 and the release guide for tested and outstanding work.
