"""Remembered user preferences (stored by Qt in the OS-native location).

macOS: ~/Library/Preferences, Windows: registry. No file formats to maintain.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

DEFAULT_DIR = Path.home() / "Downloads"


def default_history_path() -> Path:
    """Where History lives: the OS's per-user app-data folder. Nothing is uploaded anywhere."""
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)) / "history.db"


@dataclass(frozen=True)
class Preferences:
    output_dir: Path = DEFAULT_DIR
    quality: str = ""  # combo-box label; "" = keep the UI default
    subtitles: bool = False
    subtitle_lang: str = ""  # combo-box label; "" = keep the UI default
    convert_format: str = ""  # Convert tab's format label; "" = keep the UI default


class Settings:
    def __init__(self, store: QSettings | None = None) -> None:
        self._store = store or QSettings("YTD", "YTD")

    def load(self) -> Preferences:
        saved_dir = Path(str(self._store.value("output_dir", str(DEFAULT_DIR))))
        return Preferences(
            output_dir=saved_dir if saved_dir.is_dir() else DEFAULT_DIR,
            quality=str(self._store.value("quality", "")),
            subtitles=self._store.value("subtitles", False, type=bool),
            subtitle_lang=str(self._store.value("subtitle_lang", "")),
            convert_format=str(self._store.value("convert_format", "")),
        )

    def save(self, prefs: Preferences) -> None:
        self._store.setValue("output_dir", str(prefs.output_dir))
        self._store.setValue("quality", prefs.quality)
        self._store.setValue("subtitles", prefs.subtitles)
        self._store.setValue("subtitle_lang", prefs.subtitle_lang)
        self._store.setValue("convert_format", prefs.convert_format)
        self._store.sync()
