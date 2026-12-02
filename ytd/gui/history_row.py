"""One row in the History tab: what it was, and where the file is now."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ytd.core.history import KIND_DOWNLOAD, HistoryEntry

from .formatting import display_path, format_when
from .job_card import THUMB_H, THUMB_W
from .reveal import reveal

_KIND_LABEL = {"download": "Downloaded", "convert": "Converted"}


class HistoryRow(QFrame):
    remove_clicked = Signal(object)  # the HistoryEntry
    locate_clicked = Signal(object)
    search_clicked = Signal(object)

    def __init__(self, entry: HistoryEntry, location: Path | None, searching: bool = False) -> None:
        """`location`: where the file is now (None = can't find it)."""
        super().__init__()
        self.setObjectName("card")
        self.entry = entry
        self._location = location

        thumb = QLabel(Path(entry.path).suffix.lstrip(".").upper())  # placeholder until/unless there's a picture
        thumb.setObjectName("thumb")
        thumb.setFixedSize(THUMB_W, THUMB_H)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap()
        if entry.thumbnail and pixmap.loadFromData(entry.thumbnail):
            thumb.setPixmap(
                pixmap.scaled(THUMB_W, THUMB_H, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )

        title = QLabel(entry.title)
        title.setObjectName("cardTitle")
        title.setWordWrap(True)
        meta = QLabel(f"{_KIND_LABEL.get(entry.kind, entry.kind)}  \u00b7  {entry.detail}  \u00b7  {format_when(entry.created_at)}")
        meta.setObjectName("muted")

        self.location_label = QLabel()
        self.location_label.setWordWrap(True)
        self.location_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if searching:
            self.location_label.setObjectName("muted")
            self.location_label.setText("Searching for it\u2026")
        elif location is None:
            self.location_label.setObjectName("error")
            self.location_label.setText("Not found: it was moved or deleted.")
        else:
            self.location_label.setObjectName("muted")
            self.location_label.setText(display_path(location))
            self.location_label.setToolTip(str(location))  # the full path, for when '~' isn't enough

        text = QVBoxLayout()
        text.addWidget(title)
        text.addWidget(meta)
        text.addWidget(self.location_label)

        buttons = QHBoxLayout()
        if location is not None and not searching:
            self.open_button = self._button("Open", f"Open {entry.title}", self._open)
            self.show_button = self._button("Show in folder", f"Show {entry.title} in its folder", lambda: reveal(location))
            for button in (self.open_button, self.show_button):
                buttons.addWidget(button)
            if entry.kind == KIND_DOWNLOAD:
                buttons.addWidget(self._button("Copy link", f"Copy the link for {entry.title}", self._copy_link))
        elif not searching:
            buttons.addWidget(self._button("Locate\u2026", f"Locate {entry.title} on disk", lambda: self.locate_clicked.emit(entry)))
            buttons.addWidget(self._button("Search again", f"Search again for {entry.title}", lambda: self.search_clicked.emit(entry)))
        buttons.addWidget(self._button("Remove", f"Remove {entry.title} from history", lambda: self.remove_clicked.emit(entry)))

        row = QHBoxLayout(self)
        row.addWidget(thumb)
        row.addLayout(text, stretch=1)
        row.addLayout(buttons)

    @staticmethod
    def _button(text: str, accessible_name: str, on_click) -> QPushButton:
        button = QPushButton(text)
        button.setAccessibleName(accessible_name)
        button.clicked.connect(on_click)
        return button

    def _open(self) -> None:
        if self._location is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._location)))

    def _copy_link(self) -> None:
        QApplication.clipboard().setText(self.entry.source)
