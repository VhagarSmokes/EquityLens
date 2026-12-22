"""Exercise the shipping SDK with a synthetic microphone and a local HTTP rejection.
All requests are intercepted before they leave the test browser.
"""

from playwright.sync_api import sync_playwright
import os
from test_voice import server, port, main, app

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
    t = b.new_page(viewport={"width": 1250, "height": 910})
    t.set_default_timeout(8000)
    captures, errors = [], []
    t.on("pageerror", lambda e: errors.append(str(e)))

    def local(route):
        req = route.request
        if req.url.startswith(("http://127.0.0.1:", "data:", "blob:")):
            return route.continue_()
        if req.url.startswith("https://api.vapi.ai/") and req.method == "POST":
            captures.append(req.post_data_json)
            return route.fulfill(
                status=401,
                json={"message": "Offline test rejection"},
                headers={"access-control-allow-origin": "*"},
            )
        return route.abort()

    t.route("**/*", local)
    t.add_init_script("""navigator.mediaDevices.getUserMedia=async()=> {
      const ctx = new AudioContext()
      window.testStream=ctx.createMediaStreamDestination().stream
      return window.testStream
    }""")
    t.goto(f"http://127.0.0.1:{port}/")
    t.wait_for_selector(main)
    t.click("#voiceLaunch")
    t.click("#vv-details summary")
    t.fill("#vv-key", "test-public-key-placeholder")
    t.check("#vv-consent")
    t.click("#vv-start")
    t.wait_for_selector("#vv-start")
    print(app, "captured", len(captures), "requests", t.inner_text("#vv-status"))
    assert len(captures) == 1, (errors, t.inner_text("#vv-status"))
    c = captures[0]["assistant"]
    assert c["model"]["tools"][0]["function"]["name"] == "inspectDashboard"
    assert c["maxDurationSeconds"] == 300 and not c["artifactPlan"]["recordingEnabled"]
    t.wait_for_function("testStream.getTracks().every(t=>t.readyState==='ended')")
    assert not errors, errors
    print(app, "PASS bundled Vapi SDK, local rejection, microphone release")
    b.close()
