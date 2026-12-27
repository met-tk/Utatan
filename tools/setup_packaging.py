"""Download and verify project-local portable Inno Setup compiler into .tools/innosetup (zero OS pollution)."""

from __future__ import annotations

import hashlib
import os
import subprocess
import urllib.request
from pathlib import Path

INNO_ARCHIVE = "innosetup-portable-win64-7.1.0-7.7z"
INNO_URL = f"https://github.com/portapps/innosetup-portable/releases/download/7.1.0-6/{INNO_ARCHIVE}"
INNO_SHA256 = "179cb8d1610430e1b339915cc9ba0082d1493b88f20bd3503918ba666d64ac7e"


def ensure_portable_innosetup(root: Path) -> Path:
    dest = root / ".tools" / "innosetup"
    iscc = dest / "app" / "ISCC.exe"
    if iscc.is_file():
        return iscc

    downloads = root / ".tools" / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    archive_path = downloads / INNO_ARCHIVE

    if not archive_path.is_file() or hashlib.sha256(archive_path.read_bytes()).hexdigest() != INNO_SHA256:
        print(f"Downloading portable Inno Setup from {INNO_URL} ...")
        req = urllib.request.Request(INNO_URL, headers={"User-Agent": "KanaRoll-Packager/1.0"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = resp.read()
        digest = hashlib.sha256(data).hexdigest()
        if digest != INNO_SHA256:
            raise RuntimeError(f"Portable Inno Setup SHA-256 mismatch: got {digest}, expected {INNO_SHA256}")
        archive_path.write_bytes(data)

    dest.mkdir(parents=True, exist_ok=True)
    tar_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
    result = subprocess.run([str(tar_exe), "-xf", str(archive_path), "-C", str(dest)], check=False)
    if result.returncode != 0 or not iscc.is_file():
        raise RuntimeError(f"Failed to extract portable Inno Setup (exit={result.returncode})")

    archive_path.unlink(missing_ok=True)
    print(f"Portable Inno Setup ready: {iscc}")
    return iscc


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[1]
    ensure_portable_innosetup(project_root)
