"""The Convert tab: pick an output format, then drop or choose local files."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, QThreadPool, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ytd.core.converter import Converter, ConvertRequest
from ytd.core.formats import DEFAULT_FORMAT, FORMATS, ConvertFormat
from ytd.core.history import KIND_CONVERT, NewHistoryItem

from .job_card import JobCard
from .job_list import JobList
from .worker import ConvertWorker

_MEDIA_EXTENSIONS = (
    "mp4 mkv mov avi webm flv wmv m4v mpg mpeg 3gp ts mp3 m4a wav flac ogg opus aac wma"
).split()
FILE_FILTER = f"Media files ({' '.join(f'*.{ext}' for ext in _MEDIA_EXTENSIONS)});;All files (*)"


class ConvertPage(QWidget):
    format_changed = Signal(str)  # the new format's label
    job_completed = Signal(object, str)  # (card, path of the converted file)

    def __init__(self, converter: Converter | None = None, initial_format: str = DEFAULT_FORMAT) -> None:
        super().__init__()
        self.setAcceptDrops(True)  # files can be dropped anywhere on the tab
        self._converter = converter or Converter()
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(1)  # ffmpeg already uses every core: one file at a time

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header(initial_format))
        self._jobs = JobList("No conversions yet. Pick a format, then add some files.")
        self._jobs.completed.connect(self.job_completed)
        root.addWidget(self._jobs, stretch=1)

    # --- public ----------------------------------------------------------
    def format_label(self) -> str:
        return self._format.currentText()

    def current_format(self) -> ConvertFormat:
        return FORMATS[self.format_label()]

    def add_files(self, paths: list[Path]) -> None:
        """Queue each file for conversion to the currently selected format."""
        fmt = self.current_format()
        workers = [ConvertWorker(ConvertRequest(path, fmt), self._converter) for path in paths]
        cards = [
            JobCard(
                path.name,
                worker,
                start_text="Preparing…",
                placeholder=path.suffix.lstrip(".").upper(),
                context=NewHistoryItem(KIND_CONVERT, path.name, str(path), fmt.label),
            )
            for path, worker in zip(paths, workers)
        ]
        self._jobs.add_all(cards)
        for worker in workers:  # start in the order given (cards are shown first-on-top)
            self._pool.start(worker)

    def shutdown(self) -> None:
        """Stop everything so the app really exits instead of lingering."""
        self._pool.clear()  # drop queued work that hasn't started
        self._jobs.cancel_all()
        self._pool.waitForDone(5000)

    # --- UI ----------------------------------------------------------------
    def _build_header(self, initial_format: str) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        tagline = QLabel("Convert video or audio files to another format")
        tagline.setObjectName("tagline")

        self._format = QComboBox()
        self._format.setAccessibleName("Convert to")
        self._format.addItems(FORMATS)
        self._format.setCurrentText(initial_format)  # unknown labels are ignored: first item stays
        self._format.currentTextChanged.connect(self.format_changed)
        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("Convert to:"))
        format_row.addWidget(self._format)
        format_row.addStretch()

        layout.addWidget(tagline)
        layout.addLayout(format_row)
        layout.addWidget(self._build_drop_zone())
        return header

    def _build_drop_zone(self) -> QFrame:
        self._drop_zone = QFrame()
        self._drop_zone.setObjectName("dropzone")
        title = QLabel("Drag and drop files here")
        title.setObjectName("dropTitle")
        or_label = QLabel("or")
        or_label.setObjectName("muted")
        choose = QPushButton("Choose files…")
        choose.clicked.connect(self._choose_files)

        box = QVBoxLayout(self._drop_zone)
        box.setContentsMargins(20, 22, 20, 22)
        box.setSpacing(6)
        for widget in (title, or_label, choose):
            box.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        return self._drop_zone

    # --- picking files -------------------------------------------------------
    def _choose_files(self) -> None:
        chosen, _ = QFileDialog.getOpenFileNames(self, "Choose files to convert", str(Path.home()), FILE_FILTER)
        self.add_files([Path(name) for name in chosen])

    @staticmethod
    def _local_files(mime: QMimeData) -> list[Path]:
        """Existing local files in a drag (folders and web links are ignored)."""
        paths = (Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile())
        return [path for path in paths if path.is_file()]

    def _show_drag_highlight(self, on: bool) -> None:
        self._drop_zone.setProperty("dragging", on)
        self._drop_zone.style().unpolish(self._drop_zone)  # re-apply the stylesheet for the new state
        self._drop_zone.style().polish(self._drop_zone)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._local_files(event.mimeData()):
            event.acceptProposedAction()
            self._show_drag_highlight(True)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._show_drag_highlight(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._show_drag_highlight(False)
        self.add_files(self._local_files(event.mimeData()))
        event.acceptProposedAction()
