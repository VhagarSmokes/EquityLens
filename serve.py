"""Loopback-only server for the terminal and the same handler used on Vercel."""

import argparse, json, accounts, sqlite3, time, logging
from http.server import ThreadingHTTPServer
from pathlib import Path

from api.feed import handler

ROOT = Path(__file__).resolve().parent


class Local(handler):
    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"status": "ok", "mode": "local", "trading": False})
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            path = "/index.html"
        if path not in (
            "/index.html",
            "/finance.js",
            "/terminal.js",
            "/terminal.css",
            "/voice.bundle.js",
            "/research.js",
            "/orchestrator.js",
            "/pdf.min.mjs",
            "/pdf.worker.min.mjs",
        ):
            return self.send_error(404)
        raw = (ROOT / path[1:]).read_bytes()
        if path == "/index.html":
            raw = raw.replace(
                b"<head>", b"<head><script>window.selfHostedLens=true</script>", 1
            )
        self.send_response(200)
        self.send_header(
            "Content-Type",
            {
                "js": "text/javascript",
                "mjs": "text/javascript",
                "css": "text/css",
                "html": "text/html",
            }[path.split(".")[-1]]
            + "; charset=utf-8",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path == "/api/v1/research":
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if (
                host.split(":")[0] not in ("127.0.0.1", "localhost")
                or origin
                and origin != "http://" + host
                or self.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                return self.reply(403, {"error": "Local requests only."})
            if (
                self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding")
            ):
                return self.reply(415, {"error": "JSON required."})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 150000:
                    return self.reply(413, {"error": "Request too large."})
                result = accounts.dispatch(
                    self.headers.get("X-Research-Key", ""),
                    json.loads(self.rfile.read(size)),
                )
            except PermissionError:
                return self.reply(
                    403, {"error": "Check your operator-issued key and account tier."}
                )
            except TimeoutError:
                return self.reply(429, {"error": "Try again in one minute."})
            except OverflowError:
                return self.reply(
                    409, {"error": "Archive full. Remove an older entry."}
                )
            except (ValueError, TypeError, LookupError):
                return self.reply(
                    422,
                    {
                        "error": "Invalid report, date or request. Semantic filing search requires provider mode."
                    },
                )
            except ImportError:
                return self.reply(
                    503,
                    {
                        "error": "Install filings/requirements.txt in the server environment."
                    },
                )
            except Exception:
                return self.reply(503, {"error": "Archive or model unavailable."})
            return self.reply(200, result)
        if self.path != "/api/feed":
            return self.send_error(404)
        return super().do_POST()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument(
        "--container",
        action="store_true",
        help="Use only behind a loopback Docker port mapping.",
    )
    args = parser.parse_args()
    port = args.port
    host = "0.0.0.0" if args.container else "127.0.0.1"
    print(f"EquityLens at http://127.0.0.1:{port}", flush=True)
    with ThreadingHTTPServer((host, port), Local) as server:
        server.serve_forever()
