"""Sanity-check that the helper tools are present and runnable.

Run with `ytd --self-test` (or `YTD --self-test` on a packaged app). Exit code 0
means everything is fine. Used by build.py/CI to prove a freshly built app is
really self-contained, since a double-clicked app has no console to look at.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path

from yt_dlp import dependencies

from ytd.core.binaries import NO_WINDOW, deno_path, ffmpeg_path
from ytd.core.converter import Converter, ConvertRequest
from ytd.core.downloader import Downloader, clean_error
from ytd.core.formats import FORMATS, required_encoders
from ytd.core.history import KIND_DOWNLOAD, HistoryStore, NewHistoryItem, locate_quick
from ytd.core.models import DownloadRequest, Mode
from ytd.gui.styles import CHECK, CHEVRON


def _run(program: str, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            [program, *args], capture_output=True, text=True, errors="replace",
            timeout=timeout, creationflags=NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None


def _runs(program: str | None, flag: str) -> bool:
    if not program or not Path(program).exists():
        return False
    result = _run(program, flag, timeout=30)
    return result is not None and result.returncode == 0


def parse_encoders(ffmpeg_encoders_output: str) -> set[str]:
    """Names from `ffmpeg -encoders`: lines like ' V....D libx264   H.264 ...'."""
    names = set()
    for line in ffmpeg_encoders_output.splitlines():
        parts = line.split()
        # 6-character capability flags, then the name. (The legend lines 'V..... = Video'
        # also start with 6 characters, so skip the '=' token.)
        if len(parts) >= 2 and len(parts[0]) == 6 and parts[1] != "=":
            names.add(parts[1])
    return names


def missing_encoders(ffmpeg: str) -> set[str]:
    """Encoders the Convert tab needs that this ffmpeg build lacks."""
    needed = set().union(*(required_encoders(fmt) for fmt in FORMATS.values()))
    result = _run(ffmpeg, "-hide_banner", "-encoders", timeout=30)
    return needed - parse_encoders(result.stdout if result else "")


def find_problems() -> list[str]:
    """Return human-readable problems; an empty list means all good."""
    problems = []
    ffmpeg = ffmpeg_path()
    if not _runs(ffmpeg, "-version"):
        problems.append("ffmpeg is missing or won't run (needed for merging, MP3 and converting).")
    elif missing := missing_encoders(ffmpeg):
        problems.append(f"this ffmpeg can't encode: {', '.join(sorted(missing))} (some Convert formats would fail).")
    if not _runs(deno_path(), "--version"):
        problems.append("deno is missing or won't run (needed for YouTube).")
    if dependencies.yt_dlp_ejs is None:
        problems.append("yt-dlp-ejs is missing (YouTube challenge solver).")
    for asset in (CHEVRON, CHECK):
        if not Path(asset).exists():
            problems.append(f"UI asset missing: {asset}")
    return problems


def try_convert() -> str | None:
    """Make a 1-second clip and really convert it. Returns an error or None.

    Offline and quick. Proves the Convert tab works inside the packaged app.
    """
    ffmpeg = ffmpeg_path() or "ffmpeg"
    with tempfile.TemporaryDirectory() as folder:
        clip = Path(folder) / "probe.mp4"
        made = _run(
            ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=1:size=128x96:rate=10",
            "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-shortest", str(clip),
        )  # fmt: skip
        if made is None or made.returncode != 0 or not clip.is_file():
            return "couldn't create a test clip with ffmpeg"
        try:
            output = Converter().convert(ConvertRequest(clip, FORMATS["MKV (video)"]), lambda _: None, threading.Event())
        except Exception as exc:  # noqa: BLE001 - any failure is the answer
            return str(exc)
        if not output.is_file() or output.stat().st_size == 0:
            return "conversion finished but produced no file"
    return None


def try_history() -> str | None:
    """Record a file in a scratch History, rename and move it, and find it again.

    Proves the database and the file-ID tracking work inside this build.
    """
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        video = root / "before" / "probe.mp4"
        video.parent.mkdir()
        video.write_bytes(os.urandom(200_000))
        try:
            store = HistoryStore(root / "data" / "history.db")
            entry = store.add(NewHistoryItem(KIND_DOWNLOAD, "probe", "https://example.com", "test"), video)
            (root / "after").mkdir()
            moved = video.rename(root / "after" / "renamed.mp4")
            found = locate_quick(entry)
        except Exception as exc:  # noqa: BLE001 - any failure is the answer
            return str(exc)
        if found is None or found.resolve() != moved.resolve():
            return "couldn't follow a renamed and moved file by its file ID (History would fall back to searching)"
    return None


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
