"""Locate the helper programs yt-dlp needs (ffmpeg, a JS runtime).

When packaged with PyInstaller they are bundled inside the app, so people can
double-click it without installing anything. In development we use whatever
the venv or PATH provides.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

#: Folder inside the packaged app where build.py places the deno binary.
BUNDLED_DENO_DIR = "deno"

#: Stops a console window flashing up when a windowed Windows app runs ffmpeg etc.
#: (0 = no flags, on macOS/Linux.)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _exe(name: str) -> str:
    return f"{name}.exe" if sys.platform == "win32" else name


def ffmpeg_path() -> str | None:
    """Path to a static ffmpeg shipped by `imageio-ffmpeg` (None = use PATH)."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - missing/unsupported platform: fall back to PATH
        return None


def deno_path() -> str | None:
    """Path to deno, which yt-dlp needs to solve YouTube's JS challenges."""
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        bundled = Path(frozen_root) / BUNDLED_DENO_DIR / _exe("deno")
        return str(bundled) if bundled.exists() else None
    try:
        import deno

        return str(deno.find_deno_bin())
    except Exception:  # noqa: BLE001
        return shutil.which("deno")
