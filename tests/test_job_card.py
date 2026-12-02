import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from ytd.core.models import Progress, Stage, VideoInfo
from ytd.gui.job_card import JobCard
from ytd.gui.worker import JobWorker


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def png_bytes() -> bytes:
    pixmap = QPixmap(40, 20)
    pixmap.fill()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(data)


def test_a_queued_card_has_an_empty_bar_not_a_busy_one(app):
    card = JobCard("clip.mp4", JobWorker())
    assert (card._bar.minimum(), card._bar.maximum(), card._bar.value()) == (0, 100, 0)
    assert card._status.text() == "Queued…"


def test_starting_makes_the_bar_busy_and_says_what_is_happening(app):
    worker = JobWorker()
    card = JobCard("clip.mp4", worker, start_text="Preparing…")
    worker.signals.started.emit()
    app.processEvents()
    assert card._bar.maximum() == 0  # Qt's busy indicator
    assert card._status.text() == "Preparing…"


def test_real_progress_makes_the_bar_determinate(app):
    worker = JobWorker()
    card = JobCard("clip.mp4", worker)
    worker.signals.started.emit()
    worker.signals.progress.emit(Progress(Stage.CONVERTING, 42.0, eta_s=61))
    app.processEvents()
    assert (card._bar.maximum(), card._bar.value()) == (100, 42)
    assert card._status.text() == "42%  ·  1m 01s left"


def test_placeholder_shows_until_a_real_thumbnail_replaces_it(app):
    worker = JobWorker()
    card = JobCard("song.wav", worker, placeholder="WAV")
    assert card._thumb.text() == "WAV"

    worker.signals.info.emit(VideoInfo(title="song.wav"), png_bytes())
    app.processEvents()
    assert card._thumb.text() == ""  # the picture took over
    assert card._thumb.pixmap() is not None and not card._thumb.pixmap().isNull()


def test_audio_files_keep_their_placeholder_when_no_thumbnail_exists(app):
    worker = JobWorker()
    card = JobCard("song.wav", worker, placeholder="WAV")
    worker.signals.info.emit(VideoInfo(title="song.wav"), b"")  # no cover art / no video stream
    app.processEvents()
    assert card._thumb.text() == "WAV"
