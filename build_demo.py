"""Self-contained synthetic terminal, suitable for file:// or static hosting."""

from pathlib import Path

out = Path("dist")
out.mkdir(exist_ok=True)
s = Path("index.html").read_text(encoding="utf-8")
s = s.replace('"provider":location.protocol!=="file:"', '"provider":false')
for name in ("finance.js", "terminal.js", "research.js", "orchestrator.js", "voice.bundle.js"):
    src = Path(name).read_text(encoding="utf-8")
    s = s.replace(f'<script src="{name}"></script>', "<script>" + src.replace("</script", "<\\/script") + "</script>")
s = s.replace(
    '<link rel="stylesheet" href="terminal.css">',
    "<style>" + Path("terminal.css").read_text(encoding="utf8") + "</style>",
)
assert (
    "const FinanceEngine" in s
    and "function calculateDrivers" in s
    and ".lens-source" in s
    and '"provider":false' in s
)
(out / "index.html").write_text(s, encoding="utf-8")

import shutil
for file in ['pdf.min.mjs','pdf.worker.min.mjs','PDFJS-LICENSE.txt','PDFJS-VERSION.txt']:
    shutil.copy(file,out/file)
