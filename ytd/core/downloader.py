"""Thin, testable wrapper around yt-dlp."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadCancelled

from .models import DownloadRequest, Mode, Progress, Stage, VideoInfo

ProgressCallback = Callable[[Progress], None]
InfoCallback = Callable[[VideoInfo], None]

AUDIO_CODEC = "mp3"
AUDIO_BITRATE = "192"
OUTPUT_TEMPLATE = "%(title).150B.%(ext)s"

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def build_format_selector(mode: Mode, max_height: int | None) -> str:
    """Return a yt-dlp format string. Prefers mp4/m4a so files play everywhere."""
    if mode is Mode.AUDIO:
        return "bestaudio/best"
    cap = f"[height<={max_height}]" if max_height else ""
    return (
        f"bv*{cap}[ext=mp4]+ba[ext=m4a]"
        f"/bv*{cap}+ba"
        f"/b{cap}"
    )


def progress_from_hook(data: dict[str, Any]) -> Progress | None:
    """Translate a yt-dlp progress-hook dict into our Progress (None = ignore)."""
    if data.get("status") != "downloading":
        return None
    total = data.get("total_bytes") or data.get("total_bytes_estimate")
    done = data.get("downloaded_bytes") or 0
    percent = min(100.0, done / total * 100) if total else 0.0
    eta = data.get("eta")
    return Progress(
        stage=Stage.DOWNLOADING,
        percent=percent,
        speed_bps=data.get("speed"),
        eta_s=int(eta) if eta is not None else None,
    )


def clean_error(exc: BaseException) -> str:
    """Strip ANSI codes and the noisy 'ERROR:' prefix from yt-dlp errors."""
    text = _ANSI.sub("", str(exc)).strip()
    return re.sub(r"^ERROR:\s*", "", text) or exc.__class__.__name__


class Downloader:
    def __init__(self, ydl_factory: Callable[[dict], Any] = yt_dlp.YoutubeDL) -> None:
        self._ydl_factory = ydl_factory

    def build_options(
        self,
        request: DownloadRequest,
        hooks: list[Callable[[dict], None]],
        post_hooks: list[Callable[[dict], None]],
    ) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "format": build_format_selector(request.mode, request.max_height),
            "outtmpl": str(request.output_dir / OUTPUT_TEMPLATE),
            "noplaylist": True,
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "no_color": True,
            "progress_hooks": hooks,
            "postprocessor_hooks": post_hooks,
        }
        if request.mode is Mode.AUDIO:
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": AUDIO_CODEC,
                    "preferredquality": AUDIO_BITRATE,
                }
            ]
        else:
            opts["merge_output_format"] = "mp4"
        return opts

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        on_info: InfoCallback,
        cancel: threading.Event,
    ) -> Path:
        """Download one URL. Raises DownloadCancelled if `cancel` gets set."""

        def progress_hook(data: dict) -> None:
            if cancel.is_set():
                raise DownloadCancelled("Cancelled by user")
            progress = progress_from_hook(data)
            if progress:
                on_progress(progress)

        def post_hook(data: dict) -> None:
            if data.get("status") == "started":
                on_progress(Progress(Stage.PROCESSING, 100.0))

        request.output_dir.mkdir(parents=True, exist_ok=True)
        opts = self.build_options(request, [progress_hook], [post_hook])

        with self._ydl_factory(opts) as ydl:
            info = ydl.extract_info(request.url, download=False)
            on_info(
                VideoInfo(
                    title=info.get("title") or request.url,
                    thumbnail_url=info.get("thumbnail"),
                    duration_s=info.get("duration"),
                )
            )
            result = ydl.process_ie_result(info, download=True)

        return _final_path(result, fallback=request.output_dir)


def _final_path(result: dict, fallback: Path) -> Path:
    downloads = result.get("requested_downloads") or []
    if downloads and downloads[0].get("filepath"):
        return Path(downloads[0]["filepath"])
    return fallback
