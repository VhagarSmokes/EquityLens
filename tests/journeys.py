"""Run from one application root. Launch temporary loopback fixtures for both editions."""

import sys, os, tempfile, subprocess, json, time, statistics
from pathlib import Path
from urllib.request import urlopen
from contextlib import contextmanager
from playwright.sync_api import sync_playwright
from concurrent.futures import ThreadPoolExecutor

root = Path.cwd()
app = (
    "retail"
    if (root / "ledger.py").is_file()
    else "gas"
    if (root / "monitor.py").is_file()
    else "equity"
)
report = Path("qa-output")
report.mkdir(exist_ok=True)
runtime = os.getenv("SERVICE_PYTHON", sys.executable)
baseport = {"gas": 18292, "equity": 18294, "retail": 18296}[app]


@contextmanager
def launch(static):
    port = baseport + int(static)
    url = f"http://127.0.0.1:{port}"
    args = (
        [
            runtime,
            "-m",
            "http.server",
            str(port),
            "--bind",
            "127.0.0.1",
            "--directory",
            "public" if app == "gas" else "dist",
        ]
        if static
        else [runtime, "serve.py", "--port", str(port)]
        if app == "equity"
        else [
            runtime,
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "qa.sqlite3")
        env = {
            **os.environ,
            "DATABASE_URL": "sqlite:///" + db,
            "GENESIS_TEST_DATA": tmp,
            "EQUITYLENS_ARCHIVE": db,
            "STOCKLAB_API_KEY": "",
            "TURBINEIQ_API_KEY": "",
        }
        for k in ["GENESIS_VECTOR_URL", "GENESIS_OLLAMA_MODEL"]:
            env.pop(k, None)
        token = ""
        if app == "equity" and not static:
            token = subprocess.check_output(
                [runtime, "accounts.py", "issue", "fixture", "--plan", "research"],
                env=env,
                text=True,
            ).strip()
        proc = subprocess.Popen(
            args, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("Server did not start")
                try:
                    with urlopen(url, timeout=1) as f:
                        if f.status == 200:
                            break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("Server did not become ready")
            yield url, token
        finally:
            proc.terminate()
            proc.wait(timeout=20)


def measure(url):
    route = {"gas": "/health", "retail": "/api/health", "equity": "/health"}[app]

    def get(_):
        t = time.perf_counter()
        with urlopen(url + route, timeout=8) as f:
            assert f.status == 200 and json.load(f)["status"] in ("ready", "ok")
        return (time.perf_counter() - t) * 1000

    get(0)
    t = time.perf_counter()
    with ThreadPoolExecutor(max_workers=3) as pool:
        times = sorted(pool.map(get, range(30)))
    print(
        app,
        route,
        "loopback 30 requests, concurrency 3, successes",
        len(times),
        "median ms",
        round(statistics.median(times), 2),
        "p95 ms",
        round(times[28], 2),
        "requests/sec",
        round(30 / (time.perf_counter() - t), 1),
    )


def run(b, url, token, width, static):
    t = b.new_page(viewport=dict(width=width, height=920), reduced_motion="reduce")
    t.set_default_timeout(12000)
    errors = []
    t.on("pageerror", lambda e: errors.append(str(e)))
    t.on(
        "response",
        lambda r: (
            print("HTTP", r.url.split("?")[0], r.status) if r.status >= 400 else None
        ),
    )
    t.goto(url)

    def shot(selector):
        t.locator(selector).first.scroll_into_view_if_needed()
        t.screenshot(
            path=str(report / f"{app}-{width}-{'static' if static else 'local'}.png")
        )

    if app == "retail":

        def page(q):
            t.get_by_role("button", name=q, exact=True).click()

        page("Policy replay")
        t.wait_for_selector("#policyPlot .scatterlayer")
        t.fill("#under", "45")
        page("Replay policy")
        assert t.locator("#policyResults table").first.locator("tbody tr").count() == 3
        shot("#policyResults")
        page("Product ledger")
        assert "Curd" in t.inner_text("#movementResult")
        if not static:
            t.set_input_files("#movementFile", "assets/movements.csv")
            page("Preview")
            t.get_by_text("Preview ·", exact=False).first.wait_for()
            if width == 1440:
                assert t.is_enabled("#saveMovements")
                page("Commit preview")
                t.get_by_text("Saved · 6 rows", exact=False).wait_for()
            t.click("#jump")
            t.get_by_text("Manage indexed documents").click()
            t.fill("#sourceName", f"policy{width}")
            t.set_input_files(
                "#sourceFile",
                dict(
                    name="Returns.txt",
                    mimeType="text/plain",
                    buffer=b"The damaged milk return policy requires a receipt within five days.",
                ),
            )
            page("Index document")
            t.get_by_text("Indexed 1 new chunks.", exact=False).wait_for()
            t.fill("#ask", "What is the damaged milk return policy?")
            page("Find evidence")
            t.get_by_text("requires a receipt", exact=False).first.wait_for()
            assert "five days" in t.inner_text("#answer")
    if app == "equity":
        t.locator('[data-a="go:research"]:visible').first.click()
        t.click("#runDesk")
        t.wait_for_function("!document.querySelector('#exportDesk').disabled")
        assert "operating margin" in t.inner_text("#deskAnswer")
        with t.expect_download() as d:
            t.click("#exportDesk")
        r = json.loads(d.value.path().read_text())
        assert set(r["plan"]) == {"fundamentals", "valuation", "risk", "filings"}
        assert r["trace"][-1]["step"] == "verify"
        assert (
            len(r["fundamentals"]["annual"]) == 20
            and len(r["fundamentals"]["trailing"]["dates"]) == 4
        )
        assert "No cited" in t.inner_text("#deskAnswer")
        shot("#researchConsole")
        if not static:
            t.get_by_text("Research archive", exact=True).click()
            t.fill("#archiveKey", token)
            t.click("#saveDesk")
            t.wait_for_selector("[data-read]")
            t.on("dialog", lambda d: d.accept())
            t.click("[data-remove]")
            t.get_by_text("0 saved", exact=False).first.wait_for()
            t.click("#exitDesk")
            assert not t.input_value("#archiveKey")
        t.fill("#researchQuestion", "Which stock should I buy?")
        t.click("#runDesk")
        assert t.is_disabled("#exportDesk") and "No trade" in t.inner_text(
            "#deskAnswer"
        )
    if app == "gas":
        t.wait_for_selector("#charts article")
        t.evaluate("location.hash='report'")
        t.select_option("#qualityGas", "NOX")
        assert "9.018" in t.inner_text("#qualityOutput")
        shot("#performanceAudit")
        if not static:
            data = json.loads(Path("public/model.json").read_text())
            csv = (
                ",".join(data["features"][:9] + ["CO", "NOX"])
                + "\n"
                + ",".join(map(str, data["samples"][0][:9] + [2, 60]))
            )
            t.set_input_files(
                "#observed",
                dict(name="Quality.csv", mimeType="text/csv", buffer=csv.encode()),
            )
            assert t.eval_on_selector(
                "#verifyObserved", "e => e.offsetWidth >= e.scrollWidth"
            )
            t.click("#verifyObserved")
            t.get_by_text("Uploaded observations", exact=False).wait_for()
            assert "insufficient" in t.inner_text("#qualityOutput")
            t.click("#savedShift")
            t.get_by_text("Saved scenarios · 0", exact=False).wait_for()
            t.click("#resetQuality")
        with t.expect_download() as dl:
            t.click("#downloadQuality")
        assert json.loads(dl.value.path().read_text())["rows"] == 7384
    assert t.evaluate("document.documentElement.scrollWidth") <= width
    assert not errors, errors
    print("PASS", app, "static" if static else "local", width)
    t.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        opts = (
            {
                "executable_path": os.environ["TIQ_BROWSER"],
                "args": ["--no-sandbox", "--disable-dev-shm-usage"],
            }
            if os.getenv("TIQ_BROWSER")
            else {}
        )
        browser = p.chromium.launch(**opts)
        for static in (True, False):
            with launch(static) as (url, token):
                if not static:
                    measure(url)
                for width in (1440, 375):
                    run(browser, url, token, width, static)
        browser.close()
