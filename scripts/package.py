"""Build portable VoiceForge zip package + SHA256SUMS.txt under releases/."""
from __future__ import annotations

import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.0.0"
RELEASE_DIR = ROOT / "releases" / f"v{VERSION}"
ZIP_PATH = RELEASE_DIR / f"VoiceForge-v{VERSION}-portable.zip"

INCLUDE_DIRS = ["voiceforge", "assets"]
INCLUDE_FILES = [
    "pyproject.toml",
    "requirements.txt",
    "LICENSE",
    "README.md",
    "README.tr.md",
    "THIRD_PARTY_NOTICES.md",
]


def main() -> None:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for d in INCLUDE_DIRS:
            base = ROOT / d
            for file in base.rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                    zf.write(file, arcname=file.relative_to(ROOT).as_posix())
        for f in INCLUDE_FILES:
            p = ROOT / f
            if p.exists():
                zf.write(p, arcname=f)
        zf.writestr("start-voiceforge.cmd", "@echo off\r\npython -m voiceforge.server\r\n")

    data = ZIP_PATH.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    (RELEASE_DIR / "SHA256SUMS.txt").write_text(f"{sha}  {ZIP_PATH.name}\n", encoding="utf-8")
    print(f"Created {ZIP_PATH} ({len(data) / 1024:.1f} KB)")
    print(f"SHA-256: {sha}")


if __name__ == "__main__":
    main()
