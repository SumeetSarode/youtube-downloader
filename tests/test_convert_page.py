import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication

from ytd.core.converter import ConversionCancelled
from ytd.core.formats import DEFAULT_FORMAT, FORMATS
from ytd.core.models import Progress, Stage
from ytd.gui.convert_page import ConvertPage
from ytd.gui.main_window import MainWindow
from ytd.gui.settings import Settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump_until(app, condition, seconds=5):
    deadline = time.time() + seconds
    while not condition() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    return condition()


class FakeConverter:
    """Instant 'conversions' that remember what they were asked to do."""

    def __init__(self):
        self.requests = []

    def thumbnail(self, source):
        return b""

    def convert(self, request, on_progress, cancel):
        self.requests.append(request)
        on_progress(Progress(Stage.CONVERTING, 50.0, eta_s=3))
        return request.source.with_suffix(f".{request.fmt.ext}")


class BlockingConverter(FakeConverter):
    """Converts 'forever' until cancelled, like a long ffmpeg run."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.saw_cancel = threading.Event()

    def convert(self, request, on_progress, cancel):
        self.started.set()
        if cancel.wait(timeout=10):
            self.saw_cancel.set()
            raise ConversionCancelled("Cancelled by user")
        return request.source


@pytest.fixture
def files(tmp_path):
    made = []
    for name in ("a.mov", "b.mkv", "c.wav"):
        path = tmp_path / name
        path.write_bytes(b"x")
        made.append(path)
    return made


@pytest.fixture
def page(app):
    converter = FakeConverter()
    widget = ConvertPage(converter)
    widget.converter = converter  # handy for assertions
    yield widget
    widget.shutdown()


def titles(page):
    return [card._title.text() for card in page._jobs.cards()]


def test_defaults_to_mp4_and_lists_every_format(page):
    assert page.format_label() == DEFAULT_FORMAT
    assert [page._format.itemText(i) for i in range(page._format.count())] == list(FORMATS)


def test_unknown_remembered_format_falls_back_to_the_first(app):
    assert ConvertPage(FakeConverter(), initial_format="Betamax (video)").format_label() == next(iter(FORMATS))


def test_files_are_queued_in_order_with_the_selected_format(app, page, files):
    page._format.setCurrentText("MP3 (audio)")
    page.add_files(files)

    assert titles(page) == ["a.mov", "b.mkv", "c.wav"]  # first file on top
    assert [c._thumb.text() for c in page._jobs.cards()] == ["MOV", "MKV", "WAV"]  # file-type placeholders
    assert pump_until(app, lambda: len(page.converter.requests) == 3)
    assert {r.fmt.ext for r in page.converter.requests} == {"mp3"}
    # converted in the order given (not reversed just because the cards are shown newest-on-top)
    assert [r.source for r in page.converter.requests] == files


def test_a_finished_conversion_shows_done_and_can_be_revealed(app, page, files):
    page.add_files(files[:1])
    card = page._jobs.cards()[0]
    assert pump_until(app, lambda: card._status.text() == "Done")
    assert card._file_path == files[0].with_suffix(".mp4")
    assert card._open.isVisibleTo(card) and not card._action.isVisibleTo(card)  # Show in folder replaces Cancel


def test_changing_format_is_announced_so_it_can_be_remembered(page):
    seen = []
    page.format_changed.connect(seen.append)
    page._format.setCurrentText("GIF (animated)")
    assert seen == ["GIF (animated)"]
    assert page.current_format().ext == "gif"


# --- dropping files -----------------------------------------------------------
def drop(page, urls):
    mime = QMimeData()
    mime.setUrls(urls)
    event = QDropEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    page.dropEvent(event)


def test_dropping_files_queues_them(app, page, files):
    drop(page, [QUrl.fromLocalFile(str(p)) for p in files[:2]])
    assert titles(page) == ["a.mov", "b.mkv"]
    assert pump_until(app, lambda: len(page.converter.requests) == 2)


def test_drops_ignore_folders_web_links_and_missing_files(app, page, files, tmp_path):
    drop(
        page,
        [
            QUrl.fromLocalFile(str(tmp_path)),  # a folder
            QUrl("https://example.com/video.mp4"),  # not a local file
            QUrl.fromLocalFile(str(tmp_path / "ghost.mp4")),  # does not exist
            QUrl.fromLocalFile(str(files[0])),  # the only real one
        ],
    )
    assert titles(page) == ["a.mov"]


def test_drag_highlight_turns_on_and_off(page):
    page._show_drag_highlight(True)
    assert page._drop_zone.property("dragging") is True
    page._show_drag_highlight(False)
    assert page._drop_zone.property("dragging") is False


# --- inside the real window ------------------------------------------------------
@pytest.fixture
def make_window(app, tmp_path):
    windows = []

    def factory(converter, name="prefs.ini"):
        store = QSettings(str(tmp_path / name), QSettings.Format.IniFormat)
        window = MainWindow(settings=Settings(store), converter=converter)
        windows.append(window)
        return window

    yield factory
    for window in windows:
        window.close()


def test_window_has_download_convert_and_history_tabs(make_window):
    tabs = make_window(FakeConverter()).centralWidget()
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Download", "Convert", "History"]


def test_convert_format_is_remembered_between_launches(make_window):
    first = make_window(FakeConverter())
    first._convert_page._format.setCurrentText("FLAC (audio, lossless)")
    second = make_window(FakeConverter())  # same prefs file = "next launch"
    assert second._convert_page.format_label() == "FLAC (audio, lossless)"


def test_closing_the_window_cancels_a_running_conversion(app, make_window, files):
    converter = BlockingConverter()
    window = make_window(converter)
    window._convert_page.add_files(files[:1])
    assert converter.started.wait(timeout=5)

    started = time.time()
    window.close()

    assert converter.saw_cancel.is_set()
    assert time.time() - started < 5  # it did not sit out the 10s the fake conversion wanted
