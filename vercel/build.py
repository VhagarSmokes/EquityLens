"""Build the hosted terminal with the same-origin market feed enabled."""
from pathlib import Path
from setup_assets import install

install()
page = Path(__file__).resolve().parent / "dist" / "index.html"
html = page.read_text(encoding="utf-8")
offline = '"provider":false,"auto":false'
online = '"provider":true,"auto":true'
if html.count(offline) != 1:
    raise RuntimeError("Expected one offline data-source configuration")
page.write_text(html.replace(offline, online), encoding="utf-8")
