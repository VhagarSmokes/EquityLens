# EquityLens · Release and interview notes

[Desktop](evidence/overview-1440.png) · [Mobile](evidence/overview-375.png) · [Changes](CHANGELOG.md)

[Voice and analytics release checks](VOICE.md)

## Acceptance status

| Area | Outcome | Scope |
| --- | --- | --- |
| Application | Pass | [Desktop and mobile workflows](evidence/web.txt) in Chromium |
| Core tests | Pass | [Regression and validation checks](evidence/back.txt) and isolated Python 3.12 installation |
| Model and data | Partial | Scoped findings and limitations in this guide and the README |
| Browser deployment | Pending | This revision was checked locally. Upload and check the new deployment separately. |
| Containers and CI | Unverified | Configuration included. No local Docker engine or hosted workflow run. |
| Public production | Open | Verify GitHub and Vercel release status separately. The hosted browser demo excludes the local Python services. Identity, hardening and operational monitoring remain outstanding. |

## Operations

Bind the server to loopback. GET /health reports process availability, independent of Yahoo Finance. Observe 429, 502 and 503 responses. The five-minute cache is disposable. This service does not submit orders or store brokerage credentials. For public use keep the synthetic static export. A Vercel environment disables upstream requests by default. Only enable EQUITYLENS_ALLOW_FEED=1 with appropriate data rights and independent access controls. No market-data entitlement is included.

The browser stores state per origin and per data mode. Export holdings and copy important notes before changing devices. A CSV is not a complete browser backup. For recovery restore the corresponding browser profile and use the original origin. Roll back the application directory as a unit. The local rules provide evidence checks. The local research archive has user-level access. Four-quarter flows are separate from annual ratios. A complete transaction ledger and independent live validation remain open.

For the optional Linux container build, run docker build -t equitylens . and then docker run --rm -p 127.0.0.1:8002:8002 equitylens. Use a private host. Publish only the intended static output. For a rollback redeploy the previous verified static archive or rebuild from an earlier trusted checkout. Preserve any private operator data separately. The static demo has no paid model API dependency. Hosting charges, external data contracts and production compute costs have not been measured.

## Interview preparation

| Level | Question | Answer |
| --- | --- | --- |
| Beginner | Why subtract debt? | The cash flows belong to all capital providers. Adjust enterprise value for cash and debt to estimate the equity claim. |
| Intermediate | Why use two balance sheets for ROE? | Profit is a period flow. Averaging opening and closing equity approximates the capital employed through the period. |
| Advanced | A refresh returns USD statements with an INR quote. What happens? | The adapter clears incompatible financials. The client blocks valuation and will require a valid new snapshot. Test this sequence with prior INR data. |

**Portfolio wording**

Built an equity research terminal with currency and freshness checks, testable financial ratios and a five-year FCFF sensitivity model using explicit assumptions.
