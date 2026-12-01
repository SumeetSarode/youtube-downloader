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
    result = Downloader(FakeYDL).download(
        DownloadRequest("http://x", tmp_path), progresses.append, infos.append, threading.Event()
    )
    assert result.path == Path("/tmp/Hello.mp4")
    assert result.subtitle_error is None
    assert infos[0].title == "Hello"
    assert progresses[0].percent == 50.0


def test_download_cancel_raises(tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(DownloadCancelled):
        Downloader(FakeYDL).download(DownloadRequest("http://x", tmp_path), lambda p: None, lambda i: None, cancel)


# --- subtitles, playlists, logger -------------------------------------------
from ytd.core.downloader import safe_folder_name  # noqa: E402


def _opts(**request_kwargs):
    request = DownloadRequest("u", Path("/tmp"), **request_kwargs)
    return Downloader().build_options(request, [], [])


def test_subtitles_requested_for_video():
    opts = _opts(mode=Mode.VIDEO, subtitle_lang="es")
    assert opts["writesubtitles"] and opts["writeautomaticsub"]
    assert opts["subtitleslangs"] == ["es"]
    assert opts["postprocessors"][0]["key"] == "FFmpegSubtitlesConvertor"


def test_no_subtitles_by_default_and_never_for_audio():
    assert "writesubtitles" not in _opts(mode=Mode.VIDEO)
    audio = _opts(mode=Mode.AUDIO, subtitle_lang="en")
    assert "writesubtitles" not in audio
    assert [p["key"] for p in audio["postprocessors"]] == ["FFmpegExtractAudio"]


def test_logger_is_silent_so_windowed_apps_never_touch_stdio():
    logger = _opts()["logger"]
    logger.debug("x"), logger.warning("x"), logger.error("x")  # must not raise


class FakeFlatYDL(FakeYDL):
    info: dict = {}

    def extract_info(self, url, download=False):
        assert self.opts["extract_flat"] == "in_playlist"
        assert self.opts["noplaylist"] is False
        return self.info


def test_list_playlist_expands_entries_and_skips_dead_ones():
    class Playlist(FakeFlatYDL):
        info = {
            "title": "Mix",
            "entries": [
                {"url": "http://v/1", "title": "One"},
                None,  # deleted/private videos show up as None
                {"title": "No url"},
                {"webpage_url": "http://v/4"},
            ],
        }

    result = Downloader(Playlist).list_playlist("http://playlist")
    assert result.title == "Mix"
    assert [(e.url, e.title) for e in result.entries] == [("http://v/1", "One"), ("http://v/4", "http://v/4")]


def test_list_playlist_single_video_becomes_one_entry():
    class Single(FakeFlatYDL):
        info = {"title": "Solo"}

    result = Downloader(Single).list_playlist("http://video")
    assert result.title is None
    assert [(e.url, e.title) for e in result.entries] == [("http://video", "Solo")]


def test_safe_folder_name():
    assert "/" not in safe_folder_name("a/b")
    assert safe_folder_name(None) == "Playlist"
    assert safe_folder_name("...") == "Playlist"


def test_subtitle_failure_still_delivers_the_video(tmp_path):
    from yt_dlp.utils import DownloadError

    class SubtitlesRateLimited(FakeYDL):
        def process_ie_result(self, info, download=True):
            if self.opts.get("writesubtitles"):
                raise DownloadError("ERROR: Unable to download video subtitles for 'es': HTTP Error 429")
            return super().process_ie_result(info, download)

    infos = []
    result = Downloader(SubtitlesRateLimited).download(
        DownloadRequest("http://x", tmp_path, subtitle_lang="es"), lambda p: None, infos.append, threading.Event()
    )
    assert result.path == Path("/tmp/Hello.mp4")
    assert "429" in result.subtitle_error
    assert len(infos) == 1  # the retry must not re-announce the video


def test_other_errors_are_not_swallowed(tmp_path):
    from yt_dlp.utils import DownloadError

    class Broken(FakeYDL):
        def process_ie_result(self, info, download=True):
            raise DownloadError("ERROR: Video unavailable")

    with pytest.raises(DownloadError):
        Downloader(Broken).download(
            DownloadRequest("http://x", tmp_path, subtitle_lang="es"), lambda p: None, lambda i: None, threading.Event()
        )


def test_list_playlist_keeps_durations():
    class Timed(FakeFlatYDL):
        info = {"title": "T", "entries": [{"url": "http://v/1", "title": "A", "duration": 125.0}, {"url": "http://v/2"}]}

    entries = Downloader(Timed).list_playlist("http://p").entries
    assert [e.duration_s for e in entries] == [125, None]
