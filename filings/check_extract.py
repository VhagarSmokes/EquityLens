"""Use a generated two-page statement to check OCR and table provenance."""

from tempfile import TemporaryDirectory
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
import pdfplumber
from extract import extract

with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    original = folder / "drawing.pdf"
    c = Canvas(str(original), pagesize=(500, 200))
    c.setFont("Helvetica", 25)
    c.drawString(20, 110, "Annual revenue 456 INR")
    c.save()
    p = folder / "statement.pdf"
    c = Canvas(str(p), pagesize=(500, 200))
    c.grid([10, 160, 320], [50, 90, 130])
    for j, row in enumerate([("Metric", "Amount"), ("Profit", "123")]):
        for k, cell in enumerate(row):
            c.drawString(20 + 150 * k, 105 - 40 * j, cell)
    c.showPage()
    with pdfplumber.open(original) as pdf:
        img = pdf.pages[0].to_image(resolution=180).original
        c.drawImage(ImageReader(img), 0, 0, width=500, height=200)
    c.save()
    out = folder / "source.txt"
    audit = extract(p, out, True)
    first, second = out.read_text().split("\f")
    assert "Profit | 123" in first and audit["pages"][0]["rows"] == 2
    assert "456" in second and audit["pages"][1]["method"] == "OCR"
    assert audit["sha256"] != audit["index_sha256"]
    print(
        "PASS ruled financial table, English OCR, page mapping, SHA-256 source manifest"
    )
