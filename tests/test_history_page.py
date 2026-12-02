"""The History tab, with the user's scenarios driven through the real page and real files."""

import random
import shutil
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QPushButton

from ytd.core.history import KIND_CONVERT, KIND_DOWNLOAD, HistoryStore, NewHistoryItem
from ytd.core.models import DownloadResult
from ytd.gui.history_page import HistoryPage
from ytd.gui.main_window import MainWindow
from ytd.gui.settings import Settings

needs_file_ids = pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="file IDs: macOS and Windows only")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def make_video(path: Path, seed: int = 1, size: int = 300_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(random.Random(seed).randbytes(size))
    return path


def item(title="Holiday", kind=KIND_DOWNLOAD, source="https://youtu.be/abc", detail="720p"):
    return NewHistoryItem(kind, title, source, detail)


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "app-data" / "history.db")


@pytest.fixture
def downloads(tmp_path):
    return tmp_path / "Downloads"


@pytest.fixture
def page(app, store, tmp_path):
    widget = HistoryPage(store, roots=lambda: [tmp_path])  # only ever search inside the test folder
    yield widget
    widget.shutdown()


def location_text(page, entry):
    return page._rows[entry.id].location_label.text()


def buttons(row):
    return [button.text() for button in row.findChildren(QPushButton)]


def same(text: str, path: Path) -> bool:
    """Does the displayed location (which may start with '~') point at this file?"""
    return Path(text).expanduser().resolve() == path.resolve()


# --- basics ---------------------------------------------------------------------------
def test_empty_history_shows_a_hint(page):
    page.refresh()
    assert not page._list._empty.isHidden()
    assert page._count.text() == "0 items"


def test_rows_are_listed_newest_first_with_kind_detail_and_location(page, store, downloads):
    old = store.add(item("Old one"), make_video(downloads / "old.mp4", 1), now=100.0)
    new = store.add(item("New one", KIND_CONVERT, "/x/new.mov", "MP3 (audio)"), make_video(downloads / "new.mp3", 2), now=200.0)
    page.refresh()

    rows = [w for w in page._list.widgets()]
    assert [r.entry.title for r in rows] == ["New one", "Old one"]
    assert same(location_text(page, old), downloads / "old.mp4")
    assert page._count.text() == "2 items"


def test_download_rows_can_copy_the_link_but_conversion_rows_cannot(page, store, downloads):
    d = store.add(item("Vid"), make_video(downloads / "a.mp4", 1))
    c = store.add(item("Conv", KIND_CONVERT, "/x/y.mov", "MKV (video)"), make_video(downloads / "b.mkv", 2))
    page.refresh()

    assert buttons(page._rows[d.id]) == ["Open", "Show in folder", "Copy link", "Remove"]
    assert buttons(page._rows[c.id]) == ["Open", "Show in folder", "Remove"]


def test_copy_link_puts_the_video_link_on_the_clipboard(page, store, downloads):
    entry = store.add(item(source="https://youtu.be/XYZ"), make_video(downloads / "a.mp4"))
    page.refresh()
    page._rows[entry.id]._copy_link()
    assert QApplication.clipboard().text() == "https://youtu.be/XYZ"


# --- scenario 1: rename, same place -----------------------------------------------------
@needs_file_ids
def test_scenario_1_rename_in_the_same_folder(page, store, downloads):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)

    renamed = video.rename(downloads / "holiday FINAL.mp4")
    page.refresh()

    assert same(location_text(page, entry), renamed)
    assert page._search is None  # instant: no searching needed
    assert same(store.get(entry.id).path, renamed)  # remembered for next time


# --- scenario 2: rename and move ----------------------------------------------------------
@needs_file_ids
def test_scenario_2_rename_and_move_elsewhere(page, store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)

    (tmp_path / "Desktop").mkdir()
    moved = Path(shutil.move(video, tmp_path / "Desktop" / "my trip.mp4"))
    page.refresh()

    assert same(location_text(page, entry), moved)
    assert "Desktop" in location_text(page, entry)
    assert page._search is None


# --- scenario 3: copy, paste, delete old, rename the copy -----------------------------------
def test_scenario_3_copy_delete_old_rename_new(page, store, downloads, tmp_path, pump):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)

    copy = tmp_path / "Projects" / "trip" / "raw.mp4"
    copy.parent.mkdir(parents=True)
    shutil.copy2(video, copy)
    video.unlink()
    renamed = copy.rename(copy.with_name("final cut.mp4"))

    page.refresh()
    assert location_text(page, entry) == "Searching for it\u2026"  # IDs can't follow a copy: searching
    assert not page._banner.isHidden()

    assert pump(lambda: same(location_text(page, entry), renamed) if entry.id in page._rows and "Searching" not in location_text(page, entry) else False)
    assert page._banner.isHidden()
    assert same(store.get(entry.id).path, renamed)


@needs_file_ids
def test_after_a_search_the_moved_file_is_tracked_by_id_again(page, store, downloads, tmp_path, pump):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    copy = make_video(tmp_path / "elsewhere" / "copy.mp4", 1)
    video.unlink()
    page.refresh()
    assert pump(lambda: page._search is None and "Searching" not in location_text(page, entry))

    final = copy.rename(tmp_path / "Desktop-final.mp4")  # moved AGAIN after being found
    page.refresh()

    assert same(location_text(page, entry), final)
    assert page._search is None  # no second search: the ID follows it now


# --- deleted -----------------------------------------------------------------------------
def test_deleted_file_ends_up_as_not_found(page, store, downloads, pump):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    video.unlink()

    page.refresh()
    assert pump(lambda: "Not found" in location_text(page, entry))
    assert buttons(page._rows[entry.id]) == ["Locate\u2026", "Search again", "Remove"]


def test_a_missing_file_is_searched_for_only_once(page, store, downloads, pump, monkeypatch):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    video.unlink()
    page.refresh()
    assert pump(lambda: "Not found" in location_text(page, entry))

    monkeypatch.setattr(page, "_start_search", lambda entries: pytest.fail("must not re-scan on every visit"))
    page.refresh()
    page.refresh()
    assert "Not found" in location_text(page, entry)


def test_search_again_finds_a_file_that_came_back(page, store, downloads, tmp_path, pump):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    video.unlink()
    page.refresh()
    assert pump(lambda: "Not found" in location_text(page, entry))

    back = make_video(tmp_path / "restored" / "Holiday.mp4")  # same content as the original (seed 1)
    page._search_again(entry)

    assert pump(lambda: entry.id in page._rows and same(location_text(page, entry), back) if "Not found" not in location_text(page, entry) and "Searching" not in location_text(page, entry) else False)


def test_locate_lets_you_point_at_the_file_yourself(page, store, downloads, tmp_path, pump, monkeypatch):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item("My Title"), video)
    video.unlink()
    page.refresh()
    assert pump(lambda: "Not found" in location_text(page, entry))

    elsewhere = make_video(tmp_path / "usb" / "different name.mp4", seed=7, size=123_456)  # any file the user picks
    monkeypatch.setattr(page, "_choose_file", lambda e: elsewhere)
    page._locate(entry)

    assert same(location_text(page, entry), elsewhere)
    after = store.get(entry.id)
    assert after.title == "My Title" and after.size == 123_456  # same history item, re-attached to the new file


def test_cancelling_locate_changes_nothing(page, store, downloads, pump, monkeypatch):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    video.unlink()
    page.refresh()
    assert pump(lambda: "Not found" in location_text(page, entry))

    monkeypatch.setattr(page, "_choose_file", lambda e: None)
    page._locate(entry)
    assert "Not found" in location_text(page, entry)


# --- removing / clearing / filtering ------------------------------------------------------------
def test_remove_deletes_the_history_item_but_never_the_file(page, store, downloads):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(item(), video)
    page.refresh()
    page._remove(entry)

    assert store.all() == [] and entry.id not in page._rows
    assert video.exists()


@pytest.mark.parametrize(("answer", "left"), [(True, 0), (False, 2)])
def test_clear_history_asks_first(page, store, downloads, monkeypatch, answer, left):
    store.add(item("a"), make_video(downloads / "a.mp4", 1))
    store.add(item("b"), make_video(downloads / "b.mp4", 2))
    page.refresh()
    monkeypatch.setattr(page, "_confirm_clear", lambda: answer)

    page._clear_clicked()

    assert len(store.all()) == left
    assert (downloads / "a.mp4").exists() and (downloads / "b.mp4").exists()


def test_filter_hides_rows_and_updates_the_count(page, store, downloads):
    store.add(item("Cat video"), make_video(downloads / "a.mp4", 1))
    store.add(item("Dog video"), make_video(downloads / "b.mp4", 2))
    store.add(item("Another CAT"), make_video(downloads / "c.mp4", 3))
    page.refresh()

    page._filter.setText("cat")
    assert sorted(r.entry.title for r in page._rows.values() if not r.isHidden()) == ["Another CAT", "Cat video"]
    assert page._count.text() == "2 of 3"

    page._filter.clear()
    assert page._count.text() == "3 items"


def test_shutdown_with_nothing_running_is_fine(page):
    page.shutdown()


# --- recording from the real window -------------------------------------------------------------
class FinishedDownloader:
    """'Downloads' instantly into a real file, like a successful yt-dlp run."""

    def __init__(self, folder: Path, result_is_folder=False):
        self.folder, self.result_is_folder, self.requests = folder, result_is_folder, []

    def list_playlist(self, url):
        raise AssertionError("not a playlist")

    def download(self, request, on_progress, on_info, cancel):
        from ytd.core.models import VideoInfo

        self.requests.append(request)
        on_info(VideoInfo(title="Real Title From The Site"))
        if self.result_is_folder:
            return DownloadResult(self.folder)
        return DownloadResult(make_video(self.folder / "Real Title From The Site.mp4", seed=11))


@pytest.fixture
def make_window(app, tmp_path, store):
    windows = []

    def factory(downloader=None, converter=None):
        settings = Settings(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))
        window = MainWindow(downloader=downloader, settings=settings, converter=converter, history=store)
        windows.append(window)
        return window

    yield factory
    for window in windows:
        window.close()


def test_a_finished_download_is_recorded_with_its_real_title_and_where_it_went(make_window, store, tmp_path, pump):
    window = make_window(FinishedDownloader(tmp_path / "Downloads"))
    window._quality.setCurrentText("720p")
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()

    assert pump(lambda: len(store.all()) == 1)
    entry = store.all()[0]
    assert (entry.kind, entry.title, entry.detail) == ("download", "Real Title From The Site", "720p")
    assert entry.source == "https://www.youtube.com/watch?v=abc"
    assert same(entry.path, tmp_path / "Downloads" / "Real Title From The Site.mp4")


def test_audio_downloads_are_described_as_mp3(make_window, store, tmp_path, pump):
    window = make_window(FinishedDownloader(tmp_path / "Downloads"))
    window._quality.setCurrentText("Audio only (MP3)")
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()
    assert pump(lambda: len(store.all()) == 1)
    assert store.all()[0].detail == "MP3 audio"


def test_a_download_that_produced_no_file_is_not_recorded(make_window, store, tmp_path, pump):
    window = make_window(FinishedDownloader(tmp_path / "Downloads", result_is_folder=True))
    (tmp_path / "Downloads").mkdir()
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()
    assert pump(lambda: window._jobs.cards()[0]._status.text() == "Done")
    assert store.all() == []


def test_failed_downloads_are_not_recorded(make_window, store, tmp_path, pump):
    class Failing(FinishedDownloader):
        def download(self, *args, **kwargs):
            raise RuntimeError("boom")

    window = make_window(Failing(tmp_path))
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()
    assert pump(lambda: "Failed" in window._jobs.cards()[0]._status.text())
    assert store.all() == []


def test_a_finished_conversion_is_recorded(make_window, store, tmp_path, pump):
    class RealConverter:
        def thumbnail(self, source):
            return b""

        def convert(self, request, on_progress, cancel):
            return make_video(request.source.with_suffix(".mp3"), seed=5)

    source = make_video(tmp_path / "clip.mov", seed=4)
    window = make_window(converter=RealConverter())
    window._convert_page._format.setCurrentText("MP3 (audio)")
    window._convert_page.add_files([source])

    assert pump(lambda: len(store.all()) == 1)
    entry = store.all()[0]
    assert (entry.kind, entry.title, entry.detail) == ("convert", "clip.mov", "MP3 (audio)")
    assert same(entry.source, source) and entry.path.endswith("clip.mp3")


def test_opening_the_history_tab_shows_what_was_recorded(make_window, store, tmp_path, pump):
    window = make_window(FinishedDownloader(tmp_path / "Downloads"))
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()
    assert pump(lambda: len(store.all()) == 1)

    window._tabs.setCurrentWidget(window._history_page)

    assert [r.entry.title for r in window._history_page._list.widgets()] == ["Real Title From The Site"]


def test_a_broken_history_database_never_breaks_a_download(make_window, store, tmp_path, pump, monkeypatch):
    monkeypatch.setattr(store, "add", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    window = make_window(FinishedDownloader(tmp_path / "Downloads"))
    window._url.setText("https://www.youtube.com/watch?v=abc")
    window._start_download()

    assert pump(lambda: window._jobs.cards()[0]._status.text() == "Done")  # the download itself is unaffected
    assert "Couldn't save this to History" in window.statusBar().currentMessage()


# --- how locations are shown ---------------------------------------------------------------------
def test_locations_under_home_are_shown_with_a_tilde(tmp_path, monkeypatch):
    from ytd.gui.formatting import display_path

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Windows reads this one
    shown = display_path(tmp_path / "Desktop" / "summer 2026 - beach.mp4")
    assert shown.startswith("~") and shown.endswith("beach.mp4") and "Desktop" in shown
    assert str(tmp_path) not in shown


def test_locations_outside_home_are_shown_in_full(tmp_path, monkeypatch):
    from ytd.gui.formatting import display_path

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    elsewhere = tmp_path / "USB" / "clip.mp4"
    assert display_path(elsewhere) == str(elsewhere)


def test_the_row_shows_the_short_form_and_keeps_the_full_path_in_a_tooltip(page, store, downloads):
    entry = store.add(item(), make_video(downloads / "a.mp4"))
    page.refresh()
    label = page._rows[entry.id].location_label
    assert same(label.toolTip(), downloads / "a.mp4")  # the tooltip is the full, unabbreviated path
