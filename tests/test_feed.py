"""Provider fixtures, no market calls or tokens required."""

import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import pandas as pd

from api import feed
from serve import Local


class Ticker:
    info = {
        "currency": "INR",
        "financialCurrency": "INR",
        "longName": "Demo",
        "marketCap": 10000,
    }
    financials = pd.DataFrame(
        {"2025-03-31": [200, 10], "2024-03-31": [100, 5]},
        index=["Total Revenue", "Net Income"],
    )
    balance_sheet = pd.DataFrame(
        {"2025-03-31": [25, 18]}, index=["Total Debt", "Ordinary Shares Number"]
    )
    cashflow = pd.DataFrame({"2024-03-31": [10]}, index=["Free Cash Flow"])
    quarterly_financials = financials

    def history(self, **kwargs):
        return pd.DataFrame(
            {
                "Close": [108, 105, -50, float("nan")],
                "Adj Close": [108, 103, -50, 0],
                "Dividends": [2, 0, 0, 0],
                "Stock Splits": [0, 2, 0, 0],
            },
            index=["2025-04-02", "2025-04-01", "2025-04-03", "2025-04-04"],
        )


class TestFeed(unittest.TestCase):
    def setUp(self):
        feed.budget.clear()
        self.f = feed.Feeds()
        self.addCleanup(self.f.pool.shutdown)

    def test_join(self):
        t = Ticker()
        with patch.object(feed.yf, "Ticker", return_value=t):
            r = feed.get_market("TEST.NS", "full")
            self.assertEqual(len(r["bars"]), 2)
            self.assertEqual(r["bars"][0]["c"], 105)
            self.assertEqual(r["bars"][0]["adjustedClose"], 103)
            self.assertEqual(r["bars"][1]["dividend"], 2)
            self.assertEqual(r["bars"][0]["split"], 2)
            self.assertEqual(r["book"]["2025-03-31"]["debt"], 25)
            self.assertEqual(r["book"]["2024-03-31"]["fcf"], 10)
            self.assertNotIn("fcf", r["book"]["2025-03-31"])
            for currency in ["USD", None]:
                t.info = {**Ticker.info, "financialCurrency": currency}
                r = feed.get_market("TEST.NS", "full")
                self.assertTrue(r["foreignStatements"])
                self.assertEqual(r["book"], {})
                self.assertIsNone(r["info"]["marketCap"])

    def test_cache(self):
        args = dict(op="full", symbols=["TEST.NS", "TEST.NS"])
        with patch.object(
            feed, "get_market", return_value={"s": "TEST.NS", "bars": [{"c": 1}]}
        ) as fn:
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(self.f.query, [args] * 4))
            self.assertEqual(len(results[0]["items"]), 1)
            self.assertEqual(fn.call_count, 1)
            fn.side_effect = TimeoutError
            self.assertEqual(
                self.f.query({**args, "force": True})["items"][0]["bars"], []
            )
            self.assertEqual(self.f.cache, {})

    def test_contract(self):
        for args in [
            dict(op="full", symbols=["TEST.NS"], force="no"),
            dict(op="full", symbols="TEST.NS"),
            dict(op="full", symbols=["A"] * 2),
            dict(op="buy"),
            dict(op="news", name=23),
        ]:
            with self.assertRaises(ValueError):
                self.f.query(args)
        for _ in range(45):
            self.assertTrue(feed.allow_call(0))
        self.assertFalse(feed.allow_call(59))
        self.assertTrue(feed.allow_call(60))

    def test_http(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Local) as srv:
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:

                def status(headers, body=None):
                    c = HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
                    c.request(
                        "POST",
                        "/api/feed",
                        body or json.dumps({"op": "full", "symbols": ["TEST.NS"]}),
                        headers,
                    )
                    r = c.getresponse()
                    r.read()
                    c.close()
                    return r.status

                headers = {"X-EquityLens": "web"}
                self.assertEqual(status({}), 403)
                self.assertEqual(
                    status({**headers, "Sec-Fetch-Site": "cross-site"}), 403
                )
                with patch.dict(os.environ, VERCEL="1", EQUITYLENS_ALLOW_FEED="0"):
                    self.assertEqual(status(headers), 403)
                self.assertEqual(status(headers, "null"), 400)
                self.assertEqual(status(headers, " " * 20000), 413)
                with (
                    patch.object(feed, "feeds", self.f),
                    patch.object(feed, "get_market", side_effect=TimeoutError),
                ):
                    self.assertEqual(status(headers), 503)
            finally:
                srv.shutdown()
                th.join()
