"""The History tab: what you downloaded or converted, and where each file is NOW."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytd.core.history import HistoryEntry, HistoryStore, locate_quick
from ytd.core.relocate import default_roots

from .history_row import HistoryRow
from .scroll_column import ScrollColumn
from .worker import SearchWorker


class HistoryPage(QWidget):
    def __init__(self, store: HistoryStore, roots: Callable[[], list[Path]] = default_roots) -> None:
        super().__init__()
        self._store = store
        self._roots = roots  # asked fresh for each search, so it follows the user's folders
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(1)
        self._search: SearchWorker | None = None  # at most one search at a time
        self._searching: set[int] = set()  # entry ids being searched for right now
        self._rows: dict[int, HistoryRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        self._list = ScrollColumn("Nothing here yet. Downloads and conversions you finish will show up here.")
        root.addWidget(self._list, stretch=1)

    # --- public ----------------------------------------------------------------
    def refresh(self) -> None:
        """Re-read History and check where every file is now.

        Renames, moves and renamed folders are followed instantly. Files that can't be
        followed (e.g. copied elsewhere, original deleted) get ONE background search.
        """
        entries = self._store.all()
        locations = {entry.id: self._current_location(entry) for entry in entries}
        to_search = [e for e in entries if locations[e.id] is None and e.searched_at is None]
        start_search = bool(to_search) and self._search is None
        if start_search:
            self._searching = {entry.id for entry in to_search}

        self._rebuild(entries, locations)
        if start_search:
            self._start_search(to_search)

    def shutdown(self) -> None:
        """Stop any search so the app really exits instead of lingering."""
        if self._search is not None:
            self._search.cancel()
        self._pool.clear()
        self._pool.waitForDone(5000)

    # --- UI --------------------------------------------------------------------
    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        tagline = QLabel("Everything you've downloaded or converted, and where it is now")
        tagline.setObjectName("tagline")

        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter by title\u2026")
        self._filter.setAccessibleName("Filter history by title")
        self._filter.setClearButtonEnabled(True)
        self._filter.textChanged.connect(self._apply_filter)
        self._count = QLabel()
        self._count.setObjectName("muted")
        clear = QPushButton("Clear history")
        clear.clicked.connect(self._clear_clicked)
        tools = QHBoxLayout()
        tools.addWidget(self._filter, stretch=1)
        tools.addWidget(self._count)
        tools.addWidget(clear)

        self._banner = QLabel()
        self._banner.setObjectName("muted")
        self._banner.hide()

        layout.addWidget(tagline)
        layout.addLayout(tools)
        layout.addWidget(self._banner)
        return header

    def _rebuild(self, entries: list[HistoryEntry], locations: dict[int, Path | None]) -> None:
        self._list.clear()
        self._rows = {}
        for entry in entries:
            row = HistoryRow(entry, locations[entry.id], searching=entry.id in self._searching)
            row.remove_clicked.connect(self._remove)
            row.locate_clicked.connect(self._locate)
            row.search_clicked.connect(self._search_again)
            self._list.add_widget(row)
            self._rows[entry.id] = row
        self._apply_filter()

    def _apply_filter(self) -> None:
        needle = self._filter.text().strip().casefold()
        shown = 0
        for row in self._rows.values():
            visible = needle in row.entry.title.casefold()
            row.setHidden(not visible)
            shown += visible
        total = len(self._rows)
        self._count.setText(f"{shown} of {total}" if needle else f"{total} item{'s' if total != 1 else ''}")

    # --- finding files -----------------------------------------------------------
    def _current_location(self, entry: HistoryEntry) -> Path | None:
        found = locate_quick(entry)
        if found is not None and found != Path(entry.path):  # it moved: remember where it is now
            self._store.update_path(entry.id, found)
        return found

    def _start_search(self, entries: list[HistoryEntry]) -> None:
        count = len(entries)
        self._banner.setText(f"Looking for {count} file{'s' if count != 1 else ''} that moved\u2026")
        self._banner.show()
        self._search = SearchWorker(entries, self._roots())
        self._search.signals.done.connect(self._on_search_done)
        self._pool.start(self._search)

    def _on_search_done(self, worker: SearchWorker, found: dict[int, Path]) -> None:
        self._search = None
        self._searching = set()
        self._banner.hide()
        if worker.cancelled:  # the app is closing: don't record a half-finished search
            return
        for entry_id, path in found.items():
            self._store.relink(entry_id, path)
        self._store.mark_searched([e.id for e in worker.entries if e.id not in found])  # don't re-scan on every visit
        self.refresh()

    # --- row actions -------------------------------------------------------------
    def _remove(self, entry: HistoryEntry) -> None:
        self._store.remove(entry.id)
        self.refresh()

    def _search_again(self, entry: HistoryEntry) -> None:
        self._store.forget_search(entry.id)
        self.refresh()

    def _locate(self, entry: HistoryEntry) -> None:
        chosen = self._choose_file(entry)
        if chosen is not None:
            self._store.relink(entry.id, chosen)
            self.refresh()

    def _choose_file(self, entry: HistoryEntry) -> Path | None:
        start = Path(entry.path).parent
        name, _ = QFileDialog.getOpenFileName(
            self, f"Locate {entry.title}", str(start if start.is_dir() else Path.home())
        )
        return Path(name) if name else None

    def _clear_clicked(self) -> None:
        if self._confirm_clear():
            self._store.clear()
            self.refresh()

    def _confirm_clear(self) -> bool:
        answer = QMessageBox.question(
            self,
            "Clear history",
            "Remove everything from History?\n\nYour downloaded and converted files are not deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
