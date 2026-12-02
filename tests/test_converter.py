import io
import subprocess
import threading
from pathlib import Path

import pytest

from ytd.core.binaries import ffmpeg_path
from ytd.core.converter import (
    ConversionCancelled,
    ConversionError,
    Converter,
    ConvertRequest,
    build_command,
    friendly_error,
    parse_duration,
    progress_from_block,
    unique_path,
)
from ytd.core.formats import DEFAULT_FORMAT, FORMATS, required_encoders
from ytd.core.models import Stage

MP4 = FORMATS["MP4 (video)"]


# --- pure helpers -----------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("  Duration: 00:00:02.00, start: 0.000000, bitrate: 121 kb/s", 2.0),
        ("Duration: 01:02:03.50, start", 3723.5),
        ("Duration: N/A, bitrate: N/A", None),
        ("no duration here", None),
    ],
)
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


def test_unique_path_never_overwrites(tmp_path):
    target = tmp_path / "clip.mp4"
    assert unique_path(target) == target  # free: unchanged
    target.touch()
    assert unique_path(target) == tmp_path / "clip (1).mp4"
    (tmp_path / "clip (1).mp4").touch()
    assert unique_path(target) == tmp_path / "clip (2).mp4"


def test_build_command_maps_streams_per_format_kind(tmp_path):
    def cmd(label):
        return build_command("ffmpeg", ConvertRequest(tmp_path / "in.mov", FORMATS[label]), tmp_path / "out.x")

    video = cmd("MP4 (video)")
    assert video[0] == "ffmpeg" and video[-1] == str(tmp_path / "out.x")
    assert "-nostdin" in video and "-n" in video  # never wait on stdin, never overwrite
    assert video[video.index("-i") + 1] == str(tmp_path / "in.mov")
    assert "0:v:0?" in video and "0:a:0?" in video  # optional: audio-only input still works

    assert "0:v:0" in cmd("GIF (animated)") and "0:a:0?" not in cmd("GIF (animated)")
    audio = cmd("MP3 (audio)")
    assert "0:a:0" in audio and "0:v:0" not in audio and "0:v:0?" not in audio


def test_required_encoders_read_from_the_format_options():
    assert required_encoders(MP4) == {"libx264", "aac"}
    assert required_encoders(FORMATS["MP3 (audio)"]) == {"libmp3lame"}
    assert required_encoders(FORMATS["GIF (animated)"]) == set()  # gif encoder is implied by .gif


def test_default_format_exists_and_labels_are_unique():
    assert DEFAULT_FORMAT in FORMATS
    assert len({f.ext for f in FORMATS.values()}) == len(FORMATS)


def test_progress_percent_and_eta():
    p = progress_from_block({"out_time_us": "5000000", "speed": "2.5x"}, duration_s=20)
    assert p.stage is Stage.CONVERTING
    assert p.percent == 25.0
    assert p.eta_s == 6  # 15s of media left at 2.5x


@pytest.mark.parametrize("block", [{}, {"out_time_us": "N/A"}, {"out_time_us": "abc", "speed": "N/A"}])
def test_progress_survives_missing_or_garbled_values(block):
    p = progress_from_block(block, duration_s=10)
    assert p.percent == 0.0 and p.eta_s is None


def test_progress_is_clamped_and_unknown_length_is_a_busy_bar():
    assert progress_from_block({"out_time_us": "99000000"}, duration_s=10).percent == 100.0
    assert progress_from_block({"out_time_us": "1"}, duration_s=None).stage is Stage.PROCESSING


def test_friendly_error():
    assert "doesn't contain" in friendly_error("Stream map '0:a:0' matches no streams.")
    # the helpful line is not always the last one: ffmpeg ends with a generic message
    assert "doesn't contain" in friendly_error(
        "Stream map '0:v:0' matches no streams.\nError opening output files: Invalid argument\n"
    )
    assert "media file" in friendly_error("x.txt: Invalid data found when processing input")
    assert friendly_error("a\nsomething odd\n") == "something odd"
    assert friendly_error("") == "ffmpeg failed without a message"


# --- the process loop, with a fake ffmpeg -----------------------------------
class FakeProcess:
    def __init__(self, lines, returncode=0, stderr=""):
        self.stdout = iter(lines)
        self.stderr = io.StringIO(stderr)
        self.returncode = returncode
        self.killed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def wait(self):
        return self.returncode

    def kill(self):
        self.killed = True


def fake_popen(process):
    def popen(command, **kwargs):
        Path(command[-1]).write_bytes(b"partial")  # ffmpeg creates the output file straight away
        return process

    return popen


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "clip.mkv"
    path.write_bytes(b"not really video")
    return path


def converter_with(process, monkeypatch):
    converter = Converter("ffmpeg", popen=fake_popen(process))
    monkeypatch.setattr(converter, "probe_duration", lambda _: 10.0)
    return converter


def test_convert_reports_progress_and_returns_the_output_path(source, monkeypatch):
    lines = ["out_time_us=5000000\n", "speed=1.0x\n", "progress=continue\n", "out_time_us=10000000\n", "progress=end\n"]
    seen = []
    result = converter_with(FakeProcess(lines), monkeypatch).convert(
        ConvertRequest(source, MP4), seen.append, threading.Event()
    )
    assert result == source.with_suffix(".mp4")
    assert [p.percent for p in seen] == [50.0, 100.0]


def test_convert_never_overwrites_the_original(source, monkeypatch):
    same_format = FORMATS["MKV (video)"]  # clip.mkv -> clip.mkv would clobber the input!
    result = converter_with(FakeProcess([]), monkeypatch).convert(
        ConvertRequest(source, same_format), lambda p: None, threading.Event()
    )
    assert result.name == "clip (1).mkv"
    assert source.read_bytes() == b"not really video"


def test_cancel_kills_ffmpeg_and_removes_the_partial_file(source, monkeypatch):
    cancel = threading.Event()
    process = FakeProcess(["out_time_us=1\n", "progress=continue\n", "out_time_us=2\n", "progress=continue\n"])
    converter = converter_with(process, monkeypatch)

    with pytest.raises(ConversionCancelled):
        converter.convert(ConvertRequest(source, MP4), lambda p: cancel.set(), cancel)

    assert process.killed
    assert not source.with_suffix(".mp4").exists()


def test_failure_raises_a_readable_error_and_removes_the_partial_file(source, monkeypatch):
    process = FakeProcess([], returncode=1, stderr="clip.mkv: Invalid data found when processing input\n")
    with pytest.raises(ConversionError, match="media file"):
        converter_with(process, monkeypatch).convert(ConvertRequest(source, MP4), lambda p: None, threading.Event())
    assert not source.with_suffix(".mp4").exists()


def test_missing_source_is_reported(tmp_path):
    with pytest.raises(ConversionError, match="not found"):
        Converter("ffmpeg").convert(ConvertRequest(tmp_path / "nope.mp4", MP4), lambda p: None, threading.Event())


# --- the real ffmpeg --------------------------------------------------------
def make_clip(path: Path, seconds: int = 1, size: str = "160x120", audio: bool = True) -> Path:
    command = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
               "-i", f"testsrc=duration={seconds}:size={size}:rate=15"]  # fmt: skip
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    command += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    command += ["-c:a", "aac", "-shortest", str(path)] if audio else [str(path)]
    subprocess.run(command, check=True, capture_output=True)
    return path


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    return make_clip(tmp_path_factory.mktemp("media") / "sample.mp4")


@pytest.mark.parametrize("label", list(FORMATS))
def test_real_conversion_to_every_format(label, clip, tmp_path):
    fmt = FORMATS[label]
    local = tmp_path / "sample.mp4"
    local.write_bytes(clip.read_bytes())
    seen = []
    converter = Converter()

    output = converter.convert(ConvertRequest(local, fmt), seen.append, threading.Event())

    assert output.suffix == f".{fmt.ext}"
    assert output.stat().st_size > 0
    assert converter.probe_duration(output) == pytest.approx(1.0, abs=0.3)
    assert seen and seen[-1].percent >= 95


def test_real_audio_only_formats_really_have_no_video(clip, tmp_path):
    local = tmp_path / "sample.mp4"
    local.write_bytes(clip.read_bytes())
    mp3 = Converter().convert(ConvertRequest(local, FORMATS["MP3 (audio)"]), lambda p: None, threading.Event())
    info = subprocess.run([ffmpeg_path(), "-hide_banner", "-i", str(mp3)], capture_output=True, text=True).stderr
    assert "Audio:" in info and "Video:" not in info


def test_real_audio_file_cannot_become_a_gif(clip, tmp_path):
    local = tmp_path / "sample.mp4"
    local.write_bytes(clip.read_bytes())
    converter = Converter()
    mp3 = converter.convert(ConvertRequest(local, FORMATS["MP3 (audio)"]), lambda p: None, threading.Event())
    with pytest.raises(ConversionError, match="doesn't contain"):
        converter.convert(ConvertRequest(mp3, FORMATS["GIF (animated)"]), lambda p: None, threading.Event())
    assert not mp3.with_suffix(".gif").exists()


def test_real_garbage_file_fails_with_a_readable_message(tmp_path):
    junk = tmp_path / "notes.mp4"
    junk.write_text("this is not a video")
    with pytest.raises(ConversionError):
        Converter().convert(ConvertRequest(junk, MP4), lambda p: None, threading.Event())
    assert not junk.with_suffix(".webm").exists()
    assert junk.read_text() == "this is not a video"


def test_real_thumbnail_is_a_png_for_video_and_empty_for_audio(clip, tmp_path):
    converter = Converter()
    assert converter.thumbnail(clip).startswith(b"\x89PNG")
    local = tmp_path / "sample.mp4"
    local.write_bytes(clip.read_bytes())
    mp3 = converter.convert(ConvertRequest(local, FORMATS["MP3 (audio)"]), lambda p: None, threading.Event())
    assert converter.thumbnail(mp3) == b""


def test_real_cancel_stops_a_long_conversion_and_cleans_up(tmp_path):
    long_clip = make_clip(tmp_path / "long.mp4", seconds=30, size="1280x720")
    cancel = threading.Event()
    with pytest.raises(ConversionCancelled):
        Converter().convert(
            ConvertRequest(long_clip, FORMATS["WebM (video)"]),  # slow encoder: plenty of time to cancel
            lambda p: cancel.set(),
            cancel,
        )
    assert not long_clip.with_suffix(".webm").exists()
