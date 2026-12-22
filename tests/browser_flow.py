"""Application-level regression tests on disposable profiles. Run from the project root."""

import os, time, sys, subprocess
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from pathlib import Path

shots = Path(os.getenv("QA_OUTPUT", "qa-output"))
shots.mkdir(exist_ok=True)


def equity(t):
    t.goto("http://127.0.0.1:18503")
    t.wait_for_selector("h1")
    t.wait_for_timeout(350)
    t.screenshot(path=shots / f"overview-{t.viewport_size['width']}.png")

    def hit(a):
        t.locator(
            ("dialog " if t.locator("dialog[open]").count() else "")
            + '[data-a="'
            + a
            + '"]:visible'
        ).first.click()

    print(
        "equity",
        t.inner_text("h1"),
        t.evaluate(
            "[demo,backend.ai,symbol,core.length,universe.length,asset().bars.length]"
        ),
    )
    print("width", t.evaluate("document.documentElement.scrollWidth"))
    for name in ["Financials", "Peers", "Risk", "News", "Valuation"]:
        hit("tab:" + name)
        assert (
            t.evaluate("document.documentElement.scrollWidth")
            <= t.viewport_size["width"]
        )
        print(
            "tab",
            t.evaluate("tab"),
            t.evaluate("document.documentElement.scrollWidth"),
            t.locator("#main h2").first.inner_text(),
        )
        if name == "Financials":
            with t.expect_download() as dl:
                hit("exportStatement")
            print(
                "statement file,lines",
                dl.value.suggested_filename,
                len(dl.value.path().read_bytes().splitlines()),
            )
        if name == "Valuation":
            print(
                "valuation",
                t.inner_text("#main")[:370],
                t.evaluate("Object.keys(asset().book).slice(-2)"),
            )
            assert t.locator(".lens-cases strong").count() == 3
            before = t.inner_text("#waterfall")
            t.fill('[data-driver="wacc"]', "3")
            assert "WACC must exceed" in t.inner_text("#waterfall")
            t.fill('[data-driver="wacc"]', "11")
            assert t.inner_text("#waterfall") != before
            with t.expect_download() as dl:
                hit("exportDriver")
            assert b"Enterprise" in dl.value.path().read_bytes()
            hit("resetDriver")
            assert before == t.inner_text("#waterfall")
            t.screenshot(path=shots / f"value{t.viewport_size['width']}.png")
        if name == "Risk":
            hit("horizon:63D")
            assert t.evaluate("horizon") == 63
    v = t.evaluate(
        """()=>{let i={fcf:100,cash:20,debt:10,shares:10};return [dcf(i,0,10,0),dcf(i,7,5,5),dcf({...i,cash:null},3,8,4),dcf(i,5,12,3),stats(Array.from({length:31},(_,i)=>({c:i===0?100:80}))).maxdd,stats(Array(30).fill({c:100})),ratio(2,0)]}"""
    )
    print("DCF, drawdown, short history, denominator", v)
    assert (
        abs(v[0] - 101) < 1e-8
        and v[1:3] == [None, None]
        and abs(v[4] + 20) < 1e-8
        and v[5:] == [{}, None]
    )
    flows = [100 * 1.05**y / 1.12**y for y in range(1, 6)]
    assert abs((sum(flows) + flows[-1] * 1.03 / 0.09 + 10) / 10 - v[3]) < 1e-8
    t.fill("#dcf1", "5")
    t.fill("#dcf2", "5")
    assert "Scenario unavailable" in t.inner_text("#dcf")
    hit("dcfReset")
    assert "Value per share" in t.inner_text("#dcf")
    s = t.evaluate("symbol")
    hit("star:" + s)
    assert not t.evaluate("session.watch.includes(symbol)")
    hit("star:" + s)
    hit("alerts")
    hit("alert:" + s)
    t.fill("#level", "1")
    hit("saveAlert")
    print("triggered", t.evaluate("hits().length"))
    t.keyboard.press("Escape")
    hit("go:portfolio")
    for q, c in [(2, 100), (1, 160)]:
        hit("addHold")
        t.fill("#quantity", str(q))
        t.fill("#cost", str(c))
        hit("commitHold:")
    print("holding", t.evaluate("session.holdings"))
    assert t.evaluate("session.holdings[0].cost") == 120
    with t.expect_download() as dl:
        hit("holdCSV")
    print("holdings export", dl.value.suggested_filename)
    hit("go:research")
    hit("note")
    t.fill("#noteText", "Inspect the cash flows")
    hit("saveNote")
    t.reload()
    print(
        "saved state",
        t.evaluate(
            "[session.holdings.length,session.notes[symbol],session.alerts.length]"
        ),
    )
    assert t.evaluate("session.notes[symbol]") == "Inspect the cash flows"
    hit("go:screen")
    print("screen rows", t.locator("#main tbody tr").count())
    hit("go:terminal")
    t.keyboard.press("Control+k")
    t.fill("#search", "INFY")
    t.locator("#matches button").first.click()
    print("search", t.evaluate("symbol"))
    print(
        "fixture stale merge",
        t.evaluate(
            """()=>{let s="TEST.NS";mergeItems([{s,bars:[{d:"2025-01-01",c:1}],book:{"2024-03-31":{rev:100}},info:{fcf:10}}],"full");mergeItems([{s,bars:[{d:"2025-04-01",c:2}],foreignStatements:true,info:{fcf:null}}],"full");let r=data.get(s);return [r.foreignStatements,r.book,r.depth]}"""
        ),
    )
    assert t.evaluate("Object.keys(data.get('TEST.NS').book).length") == 0
    print("all demo checks passed")


def run():
    with subprocess.Popen(
        [sys.executable, *["serve.py", "--port", "18503"]],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            for i in range(90):
                if process.poll() is not None:
                    raise RuntimeError(
                        "Test server exited. Check dependencies and port availability."
                    )
                try:
                    with urlopen("http://127.0.0.1:18503/", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.3)
            opts = (
                dict(
                    executable_path=os.environ["TIQ_BROWSER"],
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                )
                if os.getenv("TIQ_BROWSER")
                else {}
            )
            with sync_playwright() as pw:
                b = pw.chromium.launch(**opts)
                for width in (1440, 375):
                    t = b.new_page(
                        viewport={"width": width, "height": 970},
                        reduced_motion="reduce",
                    )
                    t.set_default_timeout(12000)
                    errors = []
                    t.on("pageerror", lambda err: errors.append(str(err)))
                    print("Testing", width)
                    equity(t)
                    assert not errors, errors
                    t.close()
                    print("PASS", width)
                b.close()
        finally:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    run()
