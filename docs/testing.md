# How to reproduce the checks

Run python setup_assets.py in the repository root in a fresh Python 3.12 virtual environment. Use requirements-linux.lock on Linux, plus the optional packages for the checks you choose. Use disposable accounts and databases. Remove any operator environment variables before testing. See ../README.md for installation, methods.md for optional components and voice.md for the two separate voice checks.

~~~sh
python -m unittest discover -s tests -v
python -m pip install playwright pymupdf
python -m playwright install chromium
python tests/journeys.py
python voice/test_voice.py
python voice/check_sdk.py
~~~

[Browser log](results/journeys.txt) covers the new workflow at 375 and 1440 CSS pixels, static and server. It includes a warm loopback health check with 30 requests and concurrency three. Those timings exclude Internet traffic and expensive calculations. Browser tests cover Chromium only. The [voice log](results/voice.txt) includes an expected failure from a deliberately rejected SDK request.

[Python tests](results/coverage-test.txt) and [line coverage](results/coverage.txt) use Python coverage 7.18.0. Run coverage with --source=. and omit tests/*, voice/*, original/*, verification/*, vercel/*, migrations/*, research/* and twin-src/*. Start with the unittest command and append runs for filings/check.py, filings/check_routing.py and filings/check_extract.py. The percentage includes some scripts with no direct tests. Browser and Node checks are outside the Python measure.

~~~sh
python -m pip install ruff==0.17.8 mypy==2.5.0 coverage==7.18.0
ruff check --select E9,F63,F7,F82 .
python -m mypy --ignore-missing-imports --follow-imports=skip --check-untyped-defs accounts.py serve.py api/feed.py filings/search.py filings/grounded.py filings/router.py
~~~

The [lint check](results/lint.txt) targets syntax, unresolved names and selected logic errors. [Type checking](results/types.txt) covers the listed modules with third-party imports skipped. [Python dependency audit](results/python-audit.json) used pip-audit --disable-pip --no-deps -r requirements-linux.lock -f json. [Voice audit](results/voice-audit.json) used npm audit --package-lock-only --json on the common, byte-identical voice lockfile. These checks cover the named snapshots only. Development tools, research dependencies, operating system packages and external services require their own review.

For deployment use DEPLOY.md. No hosted CI or Docker run is certified by these results. Recheck /health or /api/health and a representative prediction or research task in the intended environment. Keep private keys and user data out of demo folders.
