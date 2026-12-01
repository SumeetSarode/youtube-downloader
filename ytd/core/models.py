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
    PROCESSING = "processing"  # merging / converting via ffmpeg


#: Quality labels offered in the UI -> max video height (None = no limit).
VIDEO_QUALITIES: dict[str, int | None] = {
    "Best available": None,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
}


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    output_dir: Path
    mode: Mode = Mode.VIDEO
    max_height: int | None = None  # ignored for audio


@dataclass(frozen=True)
class VideoInfo:
    title: str
    thumbnail_url: str | None = None
    duration_s: int | None = None


@dataclass(frozen=True)
class Progress:
    stage: Stage
    percent: float  # 0..100
    speed_bps: float | None = None
    eta_s: int | None = None
