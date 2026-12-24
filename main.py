"""Bootstrap the official LangBot release for Bothost."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
APP = ROOT / ".langbot"
VERSION = "v4.12.4"
MARKER = APP / ".release-ready"


def main():
    if not MARKER.exists():
        url = f"https://api.github.com/repos/langbot-app/LangBot/releases/tags/{VERSION}"
        req = urllib.request.Request(url, headers={"User-Agent": "Aizen-RP-Bots"})
        with urllib.request.urlopen(req, timeout=60) as response:
            release = json.load(response)
        assets = [a for a in release["assets"] if a["name"].endswith("-all.zip")]
        if not assets:
            raise RuntimeError("LangBot release has no *-all.zip asset")
        archive = ROOT / ".langbot-release.zip"
        urllib.request.urlretrieve(assets[0]["browser_download_url"], archive)
        staging = ROOT / ".langbot-unpack"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        with zipfile.ZipFile(archive) as z:
            z.extractall(staging)
        candidates = [p.parent for p in staging.rglob("main.py")
                      if (p.parent / "pyproject.toml").exists()]
        if not candidates:
            raise RuntimeError("Cannot locate LangBot main.py and pyproject.toml")
        source = min(candidates, key=lambda p: len(p.parts))
        if APP.exists():
            raise RuntimeError("Incomplete .langbot directory; inspect it before retrying")
        shutil.copytree(source, APP)
        subprocess.run([sys.executable, "-m", "uv", "sync"], cwd=APP, check=True)
        MARKER.write_text(VERSION, encoding="utf-8")
        shutil.rmtree(staging)
        archive.unlink()
    os.chdir(APP)
    subprocess.run([sys.executable, "-m", "uv", "run", "main.py"], check=True)


if __name__ == "__main__":
    main()
