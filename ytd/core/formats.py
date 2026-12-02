"""The output formats the Convert tab offers, as ffmpeg option lists.

Quality is deliberately fixed to sensible "balanced" settings (x264 CRF 23,
192k audio): fewer knobs, and good results for nearly everyone.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ConvertFormat:
    label: str  # shown in the UI; also what we remember as the user's choice
    ext: str
    args: tuple[str, ...]  # ffmpeg output options (codecs etc.)
    streams: str = "av"  # "av" = video + audio, "a" = audio only, "v" = video only


# H.264 needs even width/height, so odd-sized videos are nudged by one pixel.
_X264 = (
    "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
    "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "192k",
)  # fmt: skip

_GIF_FILTER = (
    "fps=12,scale='min(480,iw)':-2:flags=lanczos,"
    "split[a][b];[a]palettegen[p];[b][p]paletteuse"
)

_ALL = (
    ConvertFormat("MP4 (video)", "mp4", (*_X264, "-movflags", "+faststart")),
    ConvertFormat("MKV (video)", "mkv", _X264),
    ConvertFormat("MOV (video)", "mov", _X264),
    ConvertFormat(
        "WebM (video)",
        "webm",
        (
            "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
            "-cpu-used", "4", "-pix_fmt", "yuv420p",
            "-c:a", "libopus", "-b:a", "128k",
        ),  # fmt: skip
    ),
    ConvertFormat(
        "AVI (video)",
        "avi",
        ("-c:v", "mpeg4", "-q:v", "5", "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-b:a", "192k"),
    ),
    ConvertFormat("GIF (animated)", "gif", ("-vf", _GIF_FILTER, "-loop", "0"), streams="v"),
    ConvertFormat("MP3 (audio)", "mp3", ("-c:a", "libmp3lame", "-b:a", "192k"), streams="a"),
    ConvertFormat("M4A (audio)", "m4a", ("-c:a", "aac", "-b:a", "192k"), streams="a"),
    ConvertFormat("WAV (audio, lossless)", "wav", ("-c:a", "pcm_s16le"), streams="a"),
    ConvertFormat("FLAC (audio, lossless)", "flac", ("-c:a", "flac"), streams="a"),
    ConvertFormat("OGG (audio)", "ogg", ("-c:a", "libvorbis", "-q:a", "5"), streams="a"),
)

#: label -> format, in the order shown in the UI.
FORMATS: dict[str, ConvertFormat] = {fmt.label: fmt for fmt in _ALL}
DEFAULT_FORMAT = "MP4 (video)"

#: ffmpeg -map options per `streams` kind. "?" = optional (don't fail if absent).
STREAM_MAPS: dict[str, tuple[str, ...]] = {
    "av": ("-map", "0:v:0?", "-map", "0:a:0?"),
    "a": ("-map", "0:a:0"),
    "v": ("-map", "0:v:0"),
}


def required_encoders(fmt: ConvertFormat) -> set[str]:
    """Encoders this format needs from ffmpeg (read from its -c:v / -c:a options)."""
    return {value for flag, value in zip(fmt.args, fmt.args[1:]) if flag in ("-c:v", "-c:a")}
