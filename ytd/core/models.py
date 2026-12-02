"""Plain data types shared by the engine and the GUI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Mode(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class Stage(str, Enum):
    DOWNLOADING = "downloading"
    CONVERTING = "converting"  # a local file being converted (percent is known)
    PROCESSING = "processing"  # busy with no known percent (merging, unknown length)


#: Quality labels offered in the UI -> max video height (None = no limit).
VIDEO_QUALITIES: dict[str, int | None] = {
    "Best available": None,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
}


#: Subtitle languages offered in the UI -> yt-dlp language code.
SUBTITLE_LANGUAGES: dict[str, str] = {
    "English": "en",
    "Spanish": "es",
    "French": "fr",
    "German": "de",
    "Portuguese": "pt",
    "Hindi": "hi",
    "Japanese": "ja",
    "Arabic": "ar",
}


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    output_dir: Path
    mode: Mode = Mode.VIDEO
    max_height: int | None = None  # ignored for audio
    subtitle_lang: str | None = None  # e.g. "en"; ignored for audio


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    subtitle_error: str | None = None  # set when the video saved but subtitles didn't


@dataclass(frozen=True)
class VideoInfo:
    title: str
    thumbnail_url: str | None = None
    duration_s: int | None = None


@dataclass(frozen=True)
class PlaylistEntry:
    url: str
    title: str
    duration_s: int | None = None


@dataclass(frozen=True)
class PlaylistInfo:
    """A playlist expanded into single-video entries.

    A plain video link yields one entry and `title` is None.
    """

    title: str | None
    entries: tuple[PlaylistEntry, ...]


@dataclass(frozen=True)
class Progress:
    stage: Stage
    percent: float  # 0..100
    speed_bps: float | None = None
    eta_s: int | None = None
