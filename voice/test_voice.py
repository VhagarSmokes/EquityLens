"""Run in each application with python voice/test_voice.py. No paid call is placed."""

from pathlib import Path
import os, subprocess, sys, tempfile, time, json
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from contextlib import contextmanager

root = Path.cwd()
app = (
    "TurbineIQ"
    if (root / "standalone.py").exists()
    else "StockLab"
    if (root / "retail.py").exists()
    else "EquityLens"
)
folder = {"TurbineIQ": "public", "StockLab": "dist", "EquityLens": "dist"}[app]
port = {"TurbineIQ": 18621, "StockLab": 18622, "EquityLens": 18623}[app]
out = root / "qa-output"
out.mkdir(exist_ok=True)
main = {"TurbineIQ": "#charts article", "StockLab": "nav button", "EquityLens": "h1"}[
    app
]
topic = {"TurbineIQ": "emissions", "StockLab": "ranking", "EquityLens": "overview"}[app]


@contextmanager
def server():
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "http.server",
            str(port),
            "--bind",
            "127.0.0.1",
            "--directory",
            folder,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            if p.poll() != None:
                raise RuntimeError("Port unavailable")
            try:
                with urlopen(f"http://127.0.0.1:{port}/") as resp:
                    if resp.status == 200:
                        break
            except OSError:
                time.sleep(0.15)
        yield
    finally:
        p.terminate()
        p.wait()


def check(b, w, fixture):
    t = b.new_page(viewport={"width": w, "height": 910}, reduced_motion="reduce")
    t.set_default_timeout(8000)
    errors = []
    external = []
    t.on("pageerror", lambda e: errors.append(str(e)))

    def local(route):
        u = route.request.url
        if u.startswith(("http://127.0.0.1:", "blob:", "data:")):
            return route.continue_()
        external.append(u.split("/")[2])
        return route.abort()

    t.route("**/*", local)
    if fixture:
        # Inject a fake transport only in the automated test response, never in the release.
        src = (root / "voice/voice.js").read_text()
        src = src.replace(
            "key=>new (require('@vapi-ai/web').default)(key)", "key=>window.stub"
        )
        src = src.replace(
            "require('./voice.css')", json.dumps((root / "voice/voice.css").read_text())
        )
        src = src.replace(
            "require('./voice.html')",
            json.dumps((root / "voice/voice.html").read_text()),
        )
        proj = (root / "voice/project.js").read_text()
        src = src.replace(
            "require('./project.js')",
            "(function(){let module={};" + proj + "\nreturn module.exports})()",
        )
        fake = "window.stub={handlers:{},said:[],on(k,f){this.handlers[k]=f},async start(c){this.options=c;this.handlers['call-start']();return {}},say(t){this.said.push(t)},setMuted(b){this.muted=b},end(){this.ended=true},stop(){this.ended=true}};"
        t.add_init_script(fake)
        code = "(function(){" + src + "\n})()"
        if app == "EquityLens":
            html = (root / folder / "index.html").read_text()
            original = (
                (root / "voice.bundle.js").read_text().replace("</script", "<\\/script")
            )
            assert original in html
            t.route(
                f"http://127.0.0.1:{port}/",
                lambda r: r.fulfill(
                    body=html.replace(original, code), content_type="text/html"
                ),
            )
        else:
            t.route(
                "**/voice.bundle.js",
                lambda r: r.fulfill(body=code, content_type="text/javascript"),
            )
    t.goto(f"http://127.0.0.1:{port}/")
    t.wait_for_selector(main)
    t.click("#voiceLaunch")
    t.wait_for_selector("#vv-panel")
    assert t.locator("#vv-panel").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    t.click("#vv-start")
    assert "public key" in t.inner_text("#vv-status")
    if fixture:
        t.fill("#vv-key", "test-public-placeholder")
        t.check("#vv-consent")
        t.click("#vv-start")
        t.wait_for_selector("#vv-stop")
        assert (
            t.evaluate("stub.options.model.tools[0].function.name")
            == "inspectDashboard"
        )
        t.click("#vv-mute")
        assert t.evaluate("stub.muted")
        t.click("#vv-mute")
        assert not t.evaluate("stub.muted")
        t.evaluate(
            """topic=>{const send=stub.handlers.message
            send({type:'transcript',role:'user',transcriptType:'final',transcript:'<b>my question</b>'})
            for(const id of ['A','A'])send({type:'tool-calls',toolCallList:[{id,function:{name:'inspectDashboard',arguments:JSON.stringify({topic})}}]})
            send({type:'tool-calls',toolCallList:[{id:'B',function:{name:'delete',arguments:{}}}]})}""",
            topic,
        )
        assert t.input_value("#vv-text") == "<b>my question</b>"
        assert t.evaluate("stub.said.length") == 1
        t.evaluate(
            "stub.handlers.message({type:'tool-calls',toolCallList:[{id:'C',function:{name:'inspectDashboard',arguments:{topic:'unknown'}}}]})"
        )
        assert "supported" in t.inner_text("#vv-answer")
        t.click("#vv-stop")
        assert t.evaluate("stub.ended")
        t.click("#vv-close")
        assert t.input_value("#vv-key") == ""
        assert not t.evaluate(
            "JSON.stringify(localStorage).includes('test-public-placeholder')"
        )
        print(
            app,
            w,
            "PASS simulated Vapi event flow, deduplication, controls and privacy",
        )
    else:
        t.locator("#vv-details summary").click()
        tests = t.locator("#vv-examples button")
        for j in range(tests.count()):
            awaitable = tests.nth(j)
            awaitable.click()
            value = t.inner_text("#vv-answer")
            print(app, w, awaitable.inner_text(), value[:65])
            if "Portfolio concentration" not in awaitable.inner_text():
                assert t.inner_text("#vv-origin") != "No result" and len(value) > 15
        tests.first.click()
        if w == 375:
            t.screenshot(path=str(out / "voice-mobile.png"))
        t.click("#vv-view")
        if app == "StockLab":
            assert t.input_value("#store") == "3"
            t.click("#voiceLaunch")
            tests.nth(2).click()
            t.click("#vv-view")
            assert t.input_value("#scope") == "8"
            t.click("#voiceLaunch")
            t.fill("#vv-text", "Compare stores 3 and 11")
            t.click("#vv-form button")
            t.click("#vv-view")
            t.wait_for_selector("#compareGraph")
            assert (
                t.input_value("#firstStore") == "3"
                and t.input_value("#nextStore") == "11"
            )
            t.select_option("#compareDays", "14")
            assert "Days 166" in t.inner_text("#allStores")
            assert t.locator("#allStores tbody tr").count() == 12
        if app == "TurbineIQ":
            t.evaluate("location.hash='thermo'")
            t.wait_for_selector("#powerCSV")
            t.fill("#power-floor", "999")
            assert t.is_disabled("#powerApply")
            t.click("#powerReset")
            t.click("#powerApply")
            with t.expect_download() as dl:
                t.click("#powerCSV")
            assert len(dl.value.path().read_bytes().splitlines()) > 100
        if app == "EquityLens":
            t.locator('[data-a="go:research"]:visible').first.click()
            t.fill("#filedOn", "2025-05-01")
            t.set_input_files(
                "#filingFile",
                {
                    "name": "Test.txt",
                    "mimeType": "text/plain",
                    "buffer": b"Net revenue grew.\fThe manufacturing facility added capacity.",
                },
            )
            t.click('[data-a="attachFiling"]')
            t.get_by_text("Indexed 2 pages.", exact=False).wait_for()
            t.fill("#filingQuery", "manufacturing capacity")
            t.fill("#asOf", "2025-04-01")
            t.click('[data-a="findFiling"]')
            assert "Insufficient" in t.inner_text("#fileResults")
            t.fill("#asOf", "2025-05-01")
            t.click('[data-a="findFiling"]')
            assert "page 2" in t.inner_text("#fileResults")
            with t.expect_download() as dl:
                t.click('[data-a="packJSON"]')
            assert len(json.loads(dl.value.path().read_text())["ratios"]) == 20
            if w == 1440:
                import fitz

                doc = fitz.open()
                doc.new_page().insert_text(
                    (72, 120), "Machine spindle investment approved."
                )
                t.set_input_files(
                    "#filingFile",
                    {
                        "name": "Report.pdf",
                        "mimeType": "application/pdf",
                        "buffer": doc.tobytes(),
                    },
                )
                t.fill("#filedOn", "2025-06-01")
                t.click('[data-a="attachFiling"]')
                t.get_by_text("Indexed 1 pages.", exact=False).wait_for(timeout=15000)
                t.fill("#filingQuery", "spindle")
                t.click('[data-a="findFiling"]')
                assert "Report.pdf" in t.inner_text("#fileResults")
            t.locator('[data-a="go:portfolio"]:visible').first.click()
            for qty, price in [(2, 100), (3, 200)]:
                t.locator('[data-a="addHold"]:visible').first.click()
                t.fill("#quantity", str(qty))
                t.fill("#cost", str(price))
                t.get_by_role("button", name="Save position", exact=True).click()
            assert t.evaluate("session.positionEvents.length") == 2
            assert t.evaluate("session.holdings[0].cost") == 160
            assert "Concentration and historical risk" in t.inner_text("body")
            with t.expect_download() as dl:
                t.click('[data-a="auditCSV"]')
            assert len(dl.value.path().read_bytes().splitlines()) == 3
            t.click("#voiceLaunch")
            tests.last.click()
            assert "100.0 percent" in t.inner_text("#vv-answer")
            t.click("#vv-close")
        assert t.evaluate("document.documentElement.scrollWidth") <= w
        print(app, w, "PASS client tools and local calculations")
    assert not errors, errors
    assert not external, external
    t.close()


if __name__ == "__main__":
    with server(), sync_playwright() as pw:
        opts = (
            dict(
                executable_path=os.environ["TIQ_BROWSER"],
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            if os.getenv("TIQ_BROWSER")
            else {}
        )
        b = pw.chromium.launch(**opts)
        for w, fixture in [(375, False), (1440, True), (1440, False)]:
            check(b, w, fixture)
        b.close()
