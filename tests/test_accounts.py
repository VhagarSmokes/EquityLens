from pathlib import Path
from tempfile import TemporaryDirectory
import unittest, accounts


class Archive(unittest.TestCase):
    def test_accounts(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite3"
            a = accounts.issue("first", "reader", path)
            b = accounts.issue("second", "research", path)

            def execute(token, action, mode="demo", **params):
                return accounts.dispatch(
                    token, dict(op=action, ticker="ABC.NS", mode=mode, **params), path
                )

            i = execute(a, "save", report=dict(mode="demo", symbol="ABC.NS", trace=[]))[
                "saved"
            ]
            self.assertEqual(len(execute(a, "list")["rows"]), 1)
            self.assertEqual(execute(b, "list")["rows"], [])
            self.assertEqual(execute(a, "list", "provider")["rows"], [])
            with self.assertRaises(LookupError):
                execute(b, "read", id=i)
            with self.assertRaises(LookupError):
                execute(b, "delete", id=i)
            with self.assertRaises(PermissionError):
                execute(a, "search")
            accounts.revoke("first", path)
            with self.assertRaises(PermissionError):
                execute(a, "list")
            a2 = accounts.issue("first", "reader", path)
            self.assertEqual(execute(a2, "delete", id=i)["removed"], i)
            self.assertNotIn(a2.encode(), path.read_bytes())
