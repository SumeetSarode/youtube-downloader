"""Dialogs shown when a pasted link turns out to be a playlist."""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytd.core.models import PlaylistEntry, PlaylistInfo

from .formatting import format_duration

DOWNLOAD_BUTTON_MIN_WIDTH = 190  # fits "Download 999 videos"


class PlaylistChoice(Enum):
    THIS_VIDEO = "this_video"
    ALL = "all"
    PICK = "pick"
    CANCEL = "cancel"


def _videos(count: int) -> str:
    return f"{count} video{'s' if count != 1 else ''}"


def ask_playlist_choice(parent: QWidget, info: PlaylistInfo, has_video: bool) -> PlaylistChoice:
    """Ask what to download. `has_video`: the link also names one specific video."""
    box = QMessageBox(parent)
    box.setWindowTitle("Playlist found")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText("This link is part of a playlist." if has_video else "This link is a playlist.")
    box.setInformativeText(
        f"\u201c{info.title or 'Untitled playlist'}\u201d has {_videos(len(info.entries))}. "
        "What would you like to download?"
    )

    choices: dict[QPushButton, PlaylistChoice] = {}
    if has_video:
        choices[box.addButton("Just this video", QMessageBox.ButtonRole.ActionRole)] = PlaylistChoice.THIS_VIDEO
    choices[
        box.addButton(f"Entire playlist ({len(info.entries)})", QMessageBox.ButtonRole.ActionRole)
    ] = PlaylistChoice.ALL
    choices[box.addButton("Choose videos\u2026", QMessageBox.ButtonRole.ActionRole)] = PlaylistChoice.PICK
    box.addButton(QMessageBox.StandardButton.Cancel)  # also what Esc / closing the box does

    box.setDefaultButton(next(iter(choices)))  # the safest option comes first
    box.exec()
    return choices.get(box.clickedButton(), PlaylistChoice.CANCEL)


class PlaylistPicker(QDialog):
    """Full-size window to tick the videos you want from a playlist."""

    def __init__(self, info: PlaylistInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Choose videos \u2013 {info.title or 'Playlist'}")
        self.resize(900, 640)  # size when un-maximized
        self.setWindowState(Qt.WindowState.WindowMaximized)
        self._entries = info.entries

        heading = QLabel(info.title or "Playlist")
        heading.setObjectName("heading")
        subtitle = QLabel(f"{_videos(len(self._entries))} \u2013 tick the ones you want")
        subtitle.setObjectName("muted")

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter by title\u2026")
        self._filter.setAccessibleName("Filter videos by title")
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._apply_filter)
        select_all = QPushButton("Select all")
        select_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        select_none = QPushButton("Select none")
        select_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        tools = QHBoxLayout()
        tools.addWidget(self._filter, stretch=1)
        tools.addWidget(select_all)
        tools.addWidget(select_none)

        self._list = QListWidget()
        self._list.setAccessibleName("Playlist videos")
        self._list.setWordWrap(True)  # long titles wrap instead of being cut off
        self._list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        for number, entry in enumerate(self._entries, start=1):
            duration = format_duration(entry.duration_s)
            item = QListWidgetItem(f"{number}.  {entry.title}" + (f"    ({duration})" if duration else ""))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self._list.addItem(item)
        self._list.itemChanged.connect(self._update_count)

        self._count = QLabel()
        self._count.setObjectName("muted")
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self._download = QPushButton()
        self._download.setObjectName("primary")
        self._download.setMinimumWidth(DOWNLOAD_BUTTON_MIN_WIDTH)  # don't jump as the label changes
        self._download.setDefault(True)
        self._download.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addWidget(self._count, stretch=1)
        footer.addWidget(cancel)
        footer.addWidget(self._download)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(heading)
        layout.addWidget(subtitle)
        layout.addLayout(tools)
        layout.addWidget(self._list, stretch=1)
        layout.addLayout(footer)
        self._update_count()

    # --- public ----------------------------------------------------------
    def selected_entries(self) -> list[PlaylistEntry]:
        """Ticked videos, in playlist order."""
        return [
            entry
            for row, entry in enumerate(self._entries)
            if self._list.item(row).checkState() == Qt.CheckState.Checked
        ]

    # --- internals -------------------------------------------------------
    def _apply_filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for row, entry in enumerate(self._entries):
            self._list.item(row).setHidden(needle not in entry.title.casefold())

    def _set_all(self, state: Qt.CheckState) -> None:
        """Tick/untick every video currently shown (so it respects the filter)."""
        self._list.blockSignals(True)  # update the counter once, not per item
        for row in range(self._list.count()):
            item = self._list.item(row)
            if not item.isHidden():
                item.setCheckState(state)
        self._list.blockSignals(False)
        self._update_count()

    def _update_count(self) -> None:
        picked = len(self.selected_entries())
        self._count.setText(f"{picked} of {len(self._entries)} selected")
        self._download.setText(f"Download {_videos(picked)}" if picked else "Download")
        self._download.setEnabled(picked > 0)
