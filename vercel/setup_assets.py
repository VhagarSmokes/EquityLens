"""Install versioned model and browser assets. Run before the first local start."""
import hashlib
import io
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DIGEST = "a15d3edf3cca8d7698d270c81e75662b6b29ae58ea309b1a7db87cd6a94c1732"
URL = "https://equitylens-mg-2a7e6.fluffypaver5.chatgpt.site/assets-a15d3edf3c.zip"


def install():
    if len(sys.argv) > 1:
        data = Path(sys.argv[1]).read_bytes()
    else:
        print("Fetching", URL)
        with urlopen(URL, timeout=120) as response:
            data = response.read(32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise SystemExit("Asset checksum failed. No files were written.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            target = (ROOT / name).resolve()
            target.relative_to(ROOT)
            content = archive.read(name)
            if target.exists() and target.read_bytes() != content:
                raise SystemExit(f"Move your modified file aside before installing: {name}")
        for name in archive.namelist():
            if not (ROOT / name).exists():
                archive.extract(name, ROOT)
    print("Assets verified.")


if __name__ == "__main__":
    install()
