from pathlib import Path

import pytest
from yt_dlp.utils import DownloadCancelled

import threading

from ytd.core.downloader import (
    Downloader,
    build_format_selector,
    clean_error,
    progress_from_hook,
)
from ytd.core.models import DownloadRequest, Mode, Stage


def test_video_selector_caps_height_and_prefers_mp4():
    sel = build_format_selector(Mode.VIDEO, 720)
    assert "[height<=720]" in sel
    assert sel.startswith("bv*[height<=720][ext=mp4]+ba[ext=m4a]")


def test_video_selector_uncapped():
    assert "height" not in build_format_selector(Mode.VIDEO, None)


def test_audio_selector():
    assert build_format_selector(Mode.AUDIO, 720) == "bestaudio/best"


def test_progress_from_hook_percent_speed_eta():
    p = progress_from_hook(
        {"status": "downloading", "downloaded_bytes": 50, "total_bytes": 200, "speed": 10.0, "eta": 15}
    )
    assert p.stage is Stage.DOWNLOADING
    assert p.percent == 25.0
    assert (p.speed_bps, p.eta_s) == (10.0, 15)


def test_progress_uses_estimate_and_handles_unknown_total():
    est = progress_from_hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes_estimate": 4})
    assert est.percent == 25.0
    unknown = progress_from_hook({"status": "downloading", "downloaded_bytes": 1})
    assert unknown.percent == 0.0


def test_progress_ignores_non_downloading():
    assert progress_from_hook({"status": "finished"}) is None


def test_clean_error_strips_ansi_and_prefix():
    assert clean_error(Exception("\x1b[0;31mERROR:\x1b[0m Video unavailable")) == "Video unavailable"


def test_audio_options_add_mp3_postprocessor():
    opts = Downloader().build_options(DownloadRequest("u", Path("/tmp"), Mode.AUDIO), [], [])
    assert opts["postprocessors"][0]["preferredcodec"] == "mp3"
    assert "merge_output_format" not in opts


def test_video_options_merge_to_mp4():
    opts = Downloader().build_options(DownloadRequest("u", Path("/tmp"), Mode.VIDEO, 480), [], [])
    assert opts["merge_output_format"] == "mp4"
    assert opts["noplaylist"] is True


class FakeYDL:
    """Stands in for yt_dlp.YoutubeDL; replays one progress event then finishes."""

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        return {"title": "Hello", "thumbnail": "http://t/x.jpg", "duration": 3}

    def process_ie_result(self, info, download=True):
        for hook in self.opts["progress_hooks"]:
            hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
        return {"requested_downloads": [{"filepath": "/tmp/Hello.mp4"}]}


def test_download_reports_info_progress_and_path(tmp_path):
    infos, progresses = [], []
    path = Downloader(FakeYDL).download(
        DownloadRequest("http://x", tmp_path), progresses.append, infos.append, threading.Event()
    )
    assert path == Path("/tmp/Hello.mp4")
    assert infos[0].title == "Hello"
    assert progresses[0].percent == 50.0


def test_download_cancel_raises(tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(DownloadCancelled):
        Downloader(FakeYDL).download(DownloadRequest("http://x", tmp_path), lambda p: None, lambda i: None, cancel)
