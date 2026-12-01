"""Sanity-check that the helper tools are present and runnable.

Run with `ytd --self-test` (or `YTD --self-test` on a packaged app). Exit code 0
means everything is fine. Used by build.py/CI to prove a freshly built app is
really self-contained, since a double-clicked app has no console to look at.
"""

from __future__ import annotations

import subprocess
import tempfile
import threading
from pathlib import Path

from yt_dlp import dependencies

from ytd.core.binaries import deno_path, ffmpeg_path
from ytd.core.downloader import Downloader, clean_error
from ytd.core.models import DownloadRequest, Mode
from ytd.gui.styles import CHECK, CHEVRON


def _runs(program: str | None, flag: str) -> bool:
    if not program or not Path(program).exists():
        return False
    try:
        result = subprocess.run(
            [program, flag],
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def find_problems() -> list[str]:
    """Return human-readable problems; an empty list means all good."""
    problems = []
    if not _runs(ffmpeg_path(), "-version"):
        problems.append("ffmpeg is missing or won't run (needed for merging and MP3).")
    if not _runs(deno_path(), "--version"):
        problems.append("deno is missing or won't run (needed for YouTube).")
    if dependencies.yt_dlp_ejs is None:
        problems.append("yt-dlp-ejs is missing (YouTube challenge solver).")
    for asset in (CHEVRON, CHECK):
        if not Path(asset).exists():
            problems.append(f"UI asset missing: {asset}")
    return problems


def try_download(url: str) -> str | None:
    """Really download `url` (360p) to a temp folder. Returns an error or None.

    Proves yt-dlp, ffmpeg and deno work together. Needs internet, so it's opt-in.
    """
    with tempfile.TemporaryDirectory() as folder:
        request = DownloadRequest(url, Path(folder), Mode.VIDEO, 360)
        try:
            result = Downloader().download(request, lambda _: None, lambda _: None, threading.Event())
        except Exception as exc:  # noqa: BLE001 - any failure is the answer
            return clean_error(exc)
        if not result.path.is_file() or result.path.stat().st_size == 0:
            return "download finished but no video file was produced"
    return None
