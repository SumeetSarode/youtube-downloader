"""Build a double-clickable YTD app for the OS you are running on.

    uv pip install -e ".[build]"
    python build.py

PyInstaller cannot cross-compile: run this on a Mac to get YTD.app, and on
Windows to get YTD.exe. (CI does both: see .github/workflows/build.yml.)
Output: dist/YTD-<os>-<arch>.zip
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import PyInstaller.__main__

from ytd.core.binaries import BUNDLED_DENO_DIR, deno_path

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
IS_MAC = sys.platform == "darwin"
OS_NAME = "macOS" if IS_MAC else "Windows" if sys.platform == "win32" else "Linux"


def pyinstaller_args(deno: str) -> list[str]:
    sep = os.pathsep  # ':' on macOS/Linux, ';' on Windows
    args = [
        str(ROOT / "packaging" / "launcher.py"),
        "--name", "YTD",
        "--windowed",  # no console window
        "--noconfirm",
        "--clean",
        "--paths", str(ROOT),
        "--collect-all", "imageio_ffmpeg",  # the bundled ffmpeg binary
        "--collect-all", "yt_dlp_ejs",  # YouTube challenge-solver scripts
        "--add-data", f"{ROOT / 'ytd' / 'gui' / 'assets'}{sep}ytd/gui/assets",
        "--add-binary", f"{deno}{sep}{BUNDLED_DENO_DIR}",
    ]
    if IS_MAC:
        args += ["--osx-bundle-identifier", "com.ytd.downloader"]
    return args


def zip_app() -> Path:
    archive = DIST / f"YTD-{OS_NAME}-{platform.machine().lower()}.zip"
    archive.unlink(missing_ok=True)
    if IS_MAC:
        # `ditto` keeps the symlinks/permissions a .app bundle needs; zipfile doesn't.
        subprocess.run(
            ["ditto", "-c", "-k", "--keepParent", str(DIST / "YTD.app"), str(archive)], check=True
        )
    else:
        shutil.make_archive(str(archive.with_suffix("")), "zip", DIST, "YTD")
    return archive


def main() -> int:
    deno = deno_path()
    if not deno:
        print("deno not found. Install deps first: uv pip install -e '.[build]'", file=sys.stderr)
        return 1
    PyInstaller.__main__.run(pyinstaller_args(deno))
    print(f"\nBuilt: {zip_app()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
