import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ytd.core.models import Mode
from ytd.gui.main_window import AUDIO_LABEL, MainWindow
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
    assert window._empty.isVisibleTo(window)  # still no cards
    assert "https://" in window._url.placeholderText()
