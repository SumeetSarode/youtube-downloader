from pathlib import Path

from PySide6.QtCore import QSettings

from ytd.gui.settings import DEFAULT_DIR, Preferences, Settings


def make(tmp_path) -> Settings:
    return Settings(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))


def test_defaults_when_nothing_saved(tmp_path):
    prefs = make(tmp_path).load()
    assert prefs == Preferences()
    assert prefs.output_dir == DEFAULT_DIR


def test_round_trip(tmp_path):
    folder = tmp_path / "videos"
    folder.mkdir()
    saved = Preferences(folder, "720p", True, "French", "WebM (video)")
    make(tmp_path).save(saved)
    assert make(tmp_path).load() == saved  # a fresh Settings object = "next launch"


def test_missing_folder_falls_back_to_default(tmp_path):
    make(tmp_path).save(Preferences(output_dir=Path(tmp_path / "gone")))
    assert make(tmp_path).load().output_dir == DEFAULT_DIR
