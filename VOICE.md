# EquityLens · Voice and analytics

[Mobile screenshot](voice/mobile.png) · [Test output](voice/evidence.txt)

1. Open **Voice** or press **Alt + V**. Try **Operating margin**. Typed questions match supported topics. Inspect the source label and choose **Open view** to see the underlying dashboard. **Read aloud** uses browser speech synthesis if available.
2. For two-way audio use HTTPS or localhost. In **Connect a Vapi account**, enter only a [Vapi public web key](https://dashboard.vapi.ai) restricted to the intended domain. Enable transient assistants for the included configuration or export setup JSON to configure a matching saved assistant and supply its ID. Keep private keys out of the app and repository.
3. Review provider settings and pricing. Confirm audio processing, press **Start call** and grant microphone access. Use Mute or End call. Closing the dialog stops the session and clears the key and visible conversation. The built-in assistant specifies 300 seconds maximum. Saved assistants use their own settings.
4. The app has no embedded credential. Speech goes to Vapi and its providers. Results read through Vapi are also sent. Keep private material out of calls. The included configuration requests no recording, logging or transcript artifacts. Check provider retention separately. An end-of-call message does not prove remote deletion.

The browser validates the inspectDashboard topic and inputs, ignores duplicate call IDs and runs the local calculator. The model selects a tool and may answer general questions. Trust the displayed calculation over free-form speech. The tool cannot place orders or write dashboard records.

## Research workflow · sections 6.4 to 6.7

In Research, use Export report for a JSON worksheet with 20 ratio slots, assumptions, three scenarios where eligible, bridge checks and limitations. Index a text PDF or TXT with fiscal and filing dates. Set a cutoff and choose Find evidence. Browser search ranks 112-word windows with 20 words of overlap. Export excerpts for the page, source, dates and SHA-256. Use HTTPS or python serve.py for PDFs. Scans require OCR. The browser index is scoped to the company and data mode in memory. Reloading deletes it. The cutoff applies to document retrieval only. Filing dates and issuer assignments are supplied by the user.

The optional Python index below persists separately on the local computer. For integration with the Research archive, install its dependencies in the server’s Python 3.12 virtual environment. Replace the example with an authorized document and accurate dates.

~~~sh
python -m pip install -r filings/requirements.txt
python filings/check.py
python filings/search.py index EXAMPLE.NS 2025-03-31 2025-06-08 annual.pdf
python filings/search.py search EXAMPLE.NS 2025-06-30 "What changed in capital expenditure?"
~~~

The CPU MiniLM encoder is bundled under filings/encoder with its license. SQLite stores text, 384-dimensional vectors and file hashes. The index uses 95-word chunks, 15-word overlap, maximum 256 tokens per encoder input. SQL filters by ticker and date before exact cosine and BM25 ranking. Reciprocal rank fusion uses a constant of 20. Try --method dense or --method lexical. The score filter is heuristic. Open the original filing and verify every quotation. A correction is stored as a new version, so repeated disclosures may return both versions. Remove one with python filings/search.py remove EXAMPLE.NS followed by its SHA-256. The local index is unencrypted. Use trusted files only and keep filings/private out of version control. Three synthetic queries check plumbing and dates. They cannot measure real-world accuracy.

Portfolio shows the last 250 local edits and exports a CSV. HHI sums squared weights of priced holdings. Its reciprocal gives effective position count. The shock table reduces one sector by 10% at a time. Volatility and drawdown use constant current quantities over at most 253 shared closing dates, excluding dividends, fees and deposits. No trades take place. Only synthetic company figures can be spoken by the provided tools. Holdings, filings and provider results stay on screen. The worksheet uses deterministic calculations. See ENGINEERING.md for the bounded research planner and the optional OCR command. Brokerage and live provider validation remain open.

## Verification and deployment

The browser checks covered six example questions at 375 and 1440 pixels. Simulated events covered transcript handling, tool requests, repeated IDs, mute and hang-up. A separate test used the shipping SDK with synthetic audio, intercepted the outgoing web-call request and checked microphone release after a simulated rejection. Real audio quality, provider acceptance, call cost and account permissions remain unverified. No paid call was made.

Run these in a development environment from the project root. The browser tests use loopback ports. The committed bundle is ready to run. Rebuilding it requires Node.js and npm.

~~~sh
python -m pip install playwright pymupdf
python -m playwright install chromium
python voice/test_voice.py
python voice/check_sdk.py
cd voice
npm ci
npm run build -- ../voice.bundle.js
cd ..
python build_demo.py
~~~

For a Vercel static deployment use the project root and the checked-in output directory (dist). The demo has no dependency on a paid account for typed tools. Exclude private data, local databases and API credentials. The local Python service needs a separate runtime. Check the deployment URL, Voice and the example question before promoting it. The workflow under .github runs local checks when hosted on GitHub. A workflow definition alone does not establish a green remote run.
