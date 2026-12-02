"""Convert a local audio/video file to another format with ffmpeg."""

from __future__ import annotations

import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .binaries import NO_WINDOW, ffmpeg_path
from .formats import STREAM_MAPS, ConvertFormat
from .models import Progress, Stage

ProgressCallback = Callable[[Progress], None]

_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


class ConversionCancelled(Exception):
    pass


class ConversionError(Exception):
    """A failed conversion; the message is meant for the user."""


@dataclass(frozen=True)
class ConvertRequest:
    source: Path
    fmt: ConvertFormat


def parse_duration(ffmpeg_info: str) -> float | None:
    """Seconds from the 'Duration: 00:03:45.12' line of `ffmpeg -i` output."""
    match = _DURATION.search(ffmpeg_info)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def unique_path(path: Path) -> Path:
    """`path`, or 'name (1).ext', 'name (2).ext'... if it is taken. Never overwrites."""
    candidate, number = path, 0
    while candidate.exists():
        number += 1
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
    return candidate


def build_command(ffmpeg: str, request: ConvertRequest, output: Path) -> list[str]:
    return [
        ffmpeg, "-hide_banner", "-nostdin", "-n", "-loglevel", "error",
        "-progress", "pipe:1", "-nostats",
        "-i", str(request.source),
        *STREAM_MAPS[request.fmt.streams],
        *request.fmt.args,
        str(output),
    ]  # fmt: skip


def progress_from_block(block: dict[str, str], duration_s: float | None) -> Progress:
    """Turn one `-progress` block (key=value lines) into a Progress."""
    if not duration_s:  # e.g. a stream with no known length: show a busy bar
        return Progress(Stage.PROCESSING, 100.0)
    try:
        done_s = int(block["out_time_us"]) / 1_000_000
    except (KeyError, ValueError):  # "N/A" before the first frame is written
        done_s = 0.0
    done_s = max(0.0, min(done_s, duration_s))

    eta = None
    try:
        speed = float(block.get("speed", "").rstrip("x"))
        if speed > 0:
            eta = round((duration_s - done_s) / speed)
    except ValueError:
        pass
    return Progress(Stage.CONVERTING, done_s / duration_s * 100, eta_s=eta)


def friendly_error(stderr: str) -> str:
    """Plain words for the common failures; otherwise ffmpeg's last line.

    The useful line is often not the last one (ffmpeg ends with a generic
    "Error opening output files"), so known causes are searched for anywhere.
    """
    if "matches no streams" in stderr:
        return "That file doesn't contain the kind of stream this format needs (e.g. no video for a GIF)."
    if "Invalid data found" in stderr:
        return "That doesn't look like a media file ffmpeg can read."
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return lines[-1] if lines else "ffmpeg failed without a message"


class Converter:
    def __init__(self, ffmpeg: str | None = None, popen: Callable[..., Any] = subprocess.Popen) -> None:
        self._ffmpeg = ffmpeg or ffmpeg_path() or "ffmpeg"  # last resort: whatever is on PATH
        self._popen = popen

    def probe_duration(self, source: Path) -> float | None:
        result = subprocess.run(  # `ffmpeg -i` with no output exits non-zero but prints the info
            [self._ffmpeg, "-hide_banner", "-nostdin", "-i", str(source)],
            capture_output=True, text=True, errors="replace", timeout=30, creationflags=NO_WINDOW,
        )  # fmt: skip
        return parse_duration(result.stderr)

    def thumbnail(self, source: Path) -> bytes:
        """A small PNG still from the video ('' for audio-only files or on any problem)."""
        for seek in ("1", "0"):  # 1s in avoids black first frames; fall back for very short clips
            try:
                result = subprocess.run(
                    [self._ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
                     "-ss", seek, "-i", str(source), "-frames:v", "1",
                     "-vf", "scale=256:-2", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                    capture_output=True, timeout=30, creationflags=NO_WINDOW,
                )  # fmt: skip
            except (OSError, subprocess.SubprocessError):
                return b""
            if result.returncode == 0 and result.stdout:
                return result.stdout
        return b""

    def convert(self, request: ConvertRequest, on_progress: ProgressCallback, cancel: threading.Event) -> Path:
        """Convert next to the original. Raises ConversionCancelled / ConversionError."""
        if not request.source.is_file():
            raise ConversionError(f"File not found: {request.source}")

        duration = self.probe_duration(request.source)
        output = unique_path(request.source.with_suffix(f".{request.fmt.ext}"))
        command = build_command(self._ffmpeg, request, output)

        with self._popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, errors="replace", creationflags=NO_WINDOW,
        ) as process:  # fmt: skip
            try:
                block: dict[str, str] = {}
                for line in process.stdout:
                    if cancel.is_set():
                        raise ConversionCancelled("Cancelled by user")
                    key, _, value = line.strip().partition("=")
                    block[key] = value
                    if key == "progress":  # last line of each block
                        on_progress(progress_from_block(block, duration))
                        block = {}
                if process.wait() != 0:
                    raise ConversionError(friendly_error(process.stderr.read()))
            except BaseException:
                process.kill()  # harmless if it already exited
                process.wait()
                output.unlink(missing_ok=True)  # never leave a half-written file behind
                raise
        return output
