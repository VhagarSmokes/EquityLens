"""Restore the checked-in browser assets and verify model files."""
import hashlib
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
VENDOR = (ROOT / "vercel" if (ROOT / "vercel" / "vendor").is_dir() else ROOT) / "vendor"
PACKS = {
    "app.zip": "06e8db4ee08a17978b29e40369f6b6f9dc88527b3a2bb422abee9077608c53e8"
}
MODEL = ROOT / "filings/encoder/model_quantized.onnx"
URL = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/onnx/model_quantized.onnx"
MODEL_SHA = "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1"


def install_encoder():
    if MODEL.exists():
        data = MODEL.read_bytes()
    else:
        with urlopen(URL, timeout=120) as response:
            data = response.read(32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != MODEL_SHA:
        raise SystemExit("Unexpected MiniLM model checksum")
    if not MODEL.exists():
        MODEL.write_bytes(data)


def install():
    for name, digest in PACKS.items():
        path = VENDOR / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Checksum mismatch for {name}")
        with zipfile.ZipFile(path) as archive:
            for item in archive.namelist():
                target = (ROOT / item).resolve()
                target.relative_to(ROOT)
                if not target.exists():
                    archive.extract(item, ROOT)


if __name__ == "__main__":
    install()
    if "--web" not in sys.argv:
        install_encoder()
