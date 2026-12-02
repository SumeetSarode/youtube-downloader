import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

from ytd.core.models import DownloadResult, Mode, PlaylistEntry, PlaylistInfo
from ytd.gui import main_window as mw
from ytd.gui.main_window import AUDIO_LABEL, MainWindow
from ytd.gui.playlist_dialogs import PlaylistChoice
from ytd.gui.settings import Settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    store = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    win = MainWindow(settings=Settings(store))
    yield win
    win.close()


def test_subtitle_language_follows_the_subtitles_checkbox(window):
    assert not window._subtitle_lang.isEnabled()  # off by default
    window._subtitles.setChecked(True)
    assert window._subtitle_lang.isEnabled()
    window._subtitles.setChecked(False)
    assert not window._subtitle_lang.isEnabled()


def test_audio_mode_disables_subtitles(window):
    window._subtitles.setChecked(True)
    window._quality.setCurrentText(AUDIO_LABEL)
    assert not window._subtitles.isEnabled()
    assert not window._subtitle_lang.isEnabled()
    window._quality.setCurrentText("720p")
    assert window._subtitles.isEnabled()
    assert window._subtitle_lang.isEnabled()  # still ticked, so language is back


def test_request_carries_the_chosen_options(window):
    window._quality.setCurrentText("720p")
    window._subtitles.setChecked(True)
    window._subtitle_lang.setCurrentText("French")
    req = window._current_request("https://x")
    assert (req.mode, req.max_height, req.subtitle_lang) == (Mode.VIDEO, 720, "fr")

    window._subtitles.setChecked(False)
    assert window._current_request("https://x").subtitle_lang is None

    window._quality.setCurrentText(AUDIO_LABEL)
    assert window._current_request("https://x").mode is Mode.AUDIO


def test_bad_url_is_rejected_without_starting_anything(window):
    window._url.setText("not a link")
    window._start_download()
    assert window._jobs.cards() == []  # still no cards
    assert "https://" in window._url.placeholderText()


# --- playlist prompt flow ---------------------------------------------------
PLAYLIST_URL = "https://www.youtube.com/watch?v=v2&list=PL1"
ENTRIES = tuple(PlaylistEntry(f"http://v/{i}", f"Video {i}") for i in range(1, 5))


class FakeDownloader:
    """Canned playlist; 'downloads' instantly and remembers what it was asked for."""

    def __init__(self, entries=ENTRIES, title="My List"):
        self.info = PlaylistInfo(title, entries)
        self.requests = []

    def list_playlist(self, url):
        return self.info

    def download(self, request, on_progress, on_info, cancel):
        self.requests.append(request)
        return DownloadResult(Path("/tmp/x.mp4"))


@pytest.fixture
def make_window(app, tmp_path):
    windows = []

    def factory(downloader):
        store = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
        win = MainWindow(downloader=downloader, settings=Settings(store))
        win._output_dir = tmp_path
        windows.append(win)
        return win

    yield factory
    for win in windows:
        win.close()


def run_flow(app, win, url=PLAYLIST_URL):
    """Click Download and wait for the background playlist lookup to finish."""
    win._url.setText(url)
    win._start_download()
    deadline = time.time() + 5
    while win._playlist_jobs and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def cards(win):
    return win._jobs.cards()


def titles(win):
    return [c._title.text() for c in cards(win)]


def test_playlist_link_asks_and_entire_playlist_queues_everything(app, make_window, monkeypatch):
    seen = {}

    def fake_ask(parent, info, has_video):
        seen.update(count=len(info.entries), has_video=has_video)
        return PlaylistChoice.ALL

    monkeypatch.setattr(mw, "ask_playlist_choice", fake_ask)
    fake = FakeDownloader()
    win = make_window(fake)
    run_flow(app, win)

    assert seen == {"count": 4, "has_video": True}  # video+list link offers "just this video"
    assert titles(win) == ["Video 1", "Video 2", "Video 3", "Video 4"]  # playlist order
    assert win._url.text() == ""


def test_just_this_video_downloads_only_the_linked_video(app, make_window, monkeypatch):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.THIS_VIDEO)
    win = make_window(FakeDownloader())
    run_flow(app, win)

    assert titles(win) == [PLAYLIST_URL]  # one card, for the exact link pasted
    assert win._url.text() == ""


def test_choose_videos_queues_only_the_ticked_ones(app, make_window, monkeypatch):
    class StubPicker:
        def __init__(self, info, parent=None):
            self.info = info

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_entries(self):
            return [self.info.entries[1], self.info.entries[3]]

    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.PICK)
    monkeypatch.setattr(mw, "PlaylistPicker", StubPicker)
    fake = FakeDownloader()
    win = make_window(fake)
    run_flow(app, win)

    assert titles(win) == ["Video 2", "Video 4"]


def test_selected_videos_go_into_the_playlist_folder(app, make_window, monkeypatch, tmp_path):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.ALL)
    fake = FakeDownloader()
    win = make_window(fake)
    run_flow(app, win)
    deadline = time.time() + 5
    while len(fake.requests) < 4 and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert {r.output_dir for r in fake.requests} == {tmp_path / "My List"}


def test_closing_the_picker_cancels_and_keeps_the_link(app, make_window, monkeypatch):
    class RejectingPicker:
        def __init__(self, info, parent=None): ...
        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.PICK)
    monkeypatch.setattr(mw, "PlaylistPicker", RejectingPicker)
    win = make_window(FakeDownloader())
    run_flow(app, win)

    assert cards(win) == []
    assert win._url.text() == PLAYLIST_URL  # nothing lost


def test_cancelling_the_prompt_keeps_the_link(app, make_window, monkeypatch):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.CANCEL)
    win = make_window(FakeDownloader())
    run_flow(app, win)

    assert cards(win) == []
    assert win._url.text() == PLAYLIST_URL


def test_bare_playlist_link_does_not_offer_just_this_video(app, make_window, monkeypatch):
    seen = {}

    def fake_ask(parent, info, has_video):
        seen["has_video"] = has_video
        return PlaylistChoice.CANCEL

    monkeypatch.setattr(mw, "ask_playlist_choice", fake_ask)
    win = make_window(FakeDownloader())
    run_flow(app, win, "https://www.youtube.com/playlist?list=PL1")
    assert seen == {"has_video": False}


def test_one_video_playlist_skips_the_prompt(app, make_window, monkeypatch):
    def must_not_ask(*a):
        raise AssertionError("nothing to choose between, should not prompt")

    monkeypatch.setattr(mw, "ask_playlist_choice", must_not_ask)
    win = make_window(FakeDownloader(entries=ENTRIES[:1]))
    run_flow(app, win)
    assert titles(win) == ["Video 1"]


def test_empty_playlist_says_so(app, make_window, monkeypatch):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: pytest.fail("should not prompt"))
    win = make_window(FakeDownloader(entries=()))
    run_flow(app, win)
    assert cards(win) == []
    assert "empty or private" in win.statusBar().currentMessage()


def test_normal_video_link_never_prompts_or_looks_up_a_playlist(app, make_window, monkeypatch):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: pytest.fail("should not prompt"))

    class NoLookups(FakeDownloader):
        def list_playlist(self, url):
            raise AssertionError("a plain video must not trigger a slow playlist lookup")

    win = make_window(NoLookups())
    run_flow(app, win, "https://www.youtube.com/watch?v=abc")
    assert titles(win) == ["https://www.youtube.com/watch?v=abc"]


def test_playlist_downloads_start_in_playlist_order(app, make_window, monkeypatch):
    monkeypatch.setattr(mw, "ask_playlist_choice", lambda *a: PlaylistChoice.ALL)
    fake = FakeDownloader()
    win = make_window(fake)
    win._pool.setMaxThreadCount(1)  # one at a time: start order is then fully deterministic
    run_flow(app, win)
    deadline = time.time() + 5
    while len(fake.requests) < 4 and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert [r.url for r in fake.requests] == [e.url for e in ENTRIES]  # video 1 first, not video 4
    assert titles(win) == [e.title for e in ENTRIES]  # ...and shown in the same order
