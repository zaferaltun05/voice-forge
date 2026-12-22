"""Unpack the built ZIP into an empty folder, start it there and edit a recording. Needs scripts/package.py first."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from package import ZIP_PATH


def main() -> None:
    with tempfile.TemporaryDirectory(dir=os.environ.get("VOICEFORGE_SMOKE_DIR")) as folder:
        with zipfile.ZipFile(ZIP_PATH) as zf:
            zf.extractall(folder)
        readme = (Path(folder) / "README.md").read_text("utf-8")
        for link in re.findall(r'(?:\]\(|src=")(?!http)([^)"#]+)', readme):
            assert (Path(folder) / link).exists(), f"README.md links to a file that is not in the package: {link}"

        env = {**os.environ, "VOICEFORGE_DATA_DIR": str(Path(folder) / "data"), "PYTHONPATH": ""}
        server = subprocess.Popen(
            [sys.executable, "-m", "voiceforge.server", "--port", "0"],
            cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        try:
            url = re.search(r"http://\S+", server.stdout.readline()).group(0)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for path in ("/", "/app.js", "/common.js", "/editor.js", "/recorder.js", "/styles.css", "/logo.svg", "/locales/tr.json"):
                assert opener.open(url + path, timeout=20).status == 200, path
            request = urllib.request.Request(url + "/api/clips/demo", b"{}", {"Content-Type": "application/json"})
            assert json.load(opener.open(request, timeout=60))["stats"]["duration_sec"] == 2.0
        finally:
            server.terminate()
            server.wait(timeout=20)
            server.stdout.close()
    print(f"{ZIP_PATH.name} starts from an empty folder and opens a recording.")


if __name__ == "__main__":
    main()
