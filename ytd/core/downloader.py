"""Thin, testable wrapper around yt-dlp."""

from __future__ import annotations

import re
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadCancelled, DownloadError, sanitize_filename

from .binaries import deno_path, ffmpeg_path
from .models import (
    DownloadRequest,
    DownloadResult,
    Mode,
    PlaylistEntry,
    PlaylistInfo,
    Progress,
    Stage,
    VideoInfo,
)

ProgressCallback = Callable[[Progress], None]
InfoCallback = Callable[[VideoInfo], None]

AUDIO_CODEC = "mp3"
AUDIO_BITRATE = "192"
OUTPUT_TEMPLATE = "%(title).150B.%(ext)s"

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class _SilentLogger:
    """Swallow yt-dlp's console output.

    A windowed (double-clicked) Windows app has no stdout/stderr, and yt-dlp
    writing to a missing stream would crash. Errors still raise as exceptions.
    """

    def debug(self, msg: str) -> None: ...
    def warning(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...


def _base_options() -> dict[str, Any]:
    """Options shared by every yt-dlp call we make."""
    opts: dict[str, Any] = {
        "logger": _SilentLogger(),
        "quiet": True,
        "noprogress": True,
        "no_color": True,
    }
    if ffmpeg := ffmpeg_path():
        opts["ffmpeg_location"] = ffmpeg
    if deno := deno_path():
        opts["js_runtimes"] = {"deno": {"path": deno}}
    return opts


def safe_folder_name(title: str | None) -> str:
    """A filesystem-safe folder name for a playlist title."""
    return sanitize_filename(title or "").strip(". ") or "Playlist"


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
            **_base_options(),
            "format": build_format_selector(request.mode, request.max_height),
            "outtmpl": str(request.output_dir / OUTPUT_TEMPLATE),
            "noplaylist": True,
            "progress_hooks": hooks,
            "postprocessor_hooks": post_hooks,
        }
        postprocessors: list[dict[str, Any]] = []
        if request.mode is Mode.AUDIO:
            postprocessors.append(
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": AUDIO_CODEC,
                    "preferredquality": AUDIO_BITRATE,
                }
            )
        else:
            opts["merge_output_format"] = "mp4"
            if request.subtitle_lang:
                # Sidecar .srt next to the video: works in every player.
                # Manual subs are preferred; auto-captions are the fallback.
                opts.update(
                    writesubtitles=True,
                    writeautomaticsub=True,
                    subtitleslangs=[request.subtitle_lang],
                    subtitlesformat="srt/best",
                )
                postprocessors.append(
                    {"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"}
                )
        if postprocessors:
            opts["postprocessors"] = postprocessors
        return opts

    def list_playlist(self, url: str) -> PlaylistInfo:
        """Expand a playlist link into its videos (cheap: no per-video lookup).

        A plain video link comes back as a single entry.
        """
        opts = {**_base_options(), "extract_flat": "in_playlist", "noplaylist": False}
        with self._ydl_factory(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        if info.get("entries") is None:
            return PlaylistInfo(None, (PlaylistEntry(url, info.get("title") or url),))

        entries = []
        for entry in info["entries"]:
            entry_url = (entry or {}).get("url") or (entry or {}).get("webpage_url")
            if entry_url:
                duration = entry.get("duration")
                entries.append(
                    PlaylistEntry(
                        entry_url,
                        entry.get("title") or entry_url,
                        int(duration) if duration else None,
                    )
                )
        return PlaylistInfo(info.get("title"), tuple(entries))

    def download(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        on_info: InfoCallback,
        cancel: threading.Event,
    ) -> DownloadResult:
        """Download one URL. Raises DownloadCancelled if `cancel` gets set.

        Subtitles are a nice-to-have: if only they fail (YouTube rate-limits
        them often), we still deliver the video and report why in the result.
        """
        try:
            return DownloadResult(self._download_once(request, on_progress, on_info, cancel))
        except DownloadError as exc:
            if not (request.subtitle_lang and "subtitles" in str(exc).lower()):
                raise
            path = self._download_once(replace(request, subtitle_lang=None), on_progress, _ignore, cancel)
            return DownloadResult(path, subtitle_error=clean_error(exc))

    def _download_once(
        self,
        request: DownloadRequest,
        on_progress: ProgressCallback,
        on_info: InfoCallback,
        cancel: threading.Event,
    ) -> Path:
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


def _ignore(_: object) -> None:
    pass


def _final_path(result: dict, fallback: Path) -> Path:
    downloads = result.get("requested_downloads") or []
    if downloads and downloads[0].get("filepath"):
        return Path(downloads[0]["filepath"])
    return fallback
