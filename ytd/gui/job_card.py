"""One row in a job list (a download or a conversion): thumbnail, title, progress, actions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ytd.core.models import Progress, VideoInfo

from .formatting import format_status
from .reveal import reveal
from .worker import JobWorker

THUMB_W, THUMB_H = 128, 72


class JobCard(QFrame):
    """Shows any JobWorker: it only needs the worker's `signals` and `cancel()`."""

    removed = Signal(object)  # emits self
    completed = Signal(object, str)  # emits (self, path of the finished file)

    def __init__(
        self,
        title: str,
        worker: JobWorker,
        start_text: str = "Fetching video info…",
        placeholder: str = "",
        context: object = None,
    ) -> None:
        super().__init__()
        self.setObjectName("card")
        self.context = context  # opaque: for whoever listens to `completed` (e.g. the History recorder)
        self._worker = worker
        self._start_text = start_text  # what to say once the job leaves the queue
        self._file_path: Path | None = None
        self._thumb_bytes = b""

        self._thumb = QLabel(placeholder)  # shown until a real thumbnail arrives (e.g. "WAV")
        self._thumb.setObjectName("thumb")
        self._thumb.setFixedSize(THUMB_W, THUMB_H)
        self._thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel(title)
        self._title.setObjectName("cardTitle")
        self._title.setWordWrap(True)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)  # empty while queued; goes busy once the job starts
        self._bar.setValue(0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(8)

        self._status = QLabel("Queued…")
        self._status.setObjectName("muted")
        self._status.setWordWrap(True)

        self._action = QPushButton("Cancel")
        self._action.setObjectName("danger")
        self._action.clicked.connect(self._on_action)
        self._open = QPushButton("Show in folder")
        self._open.clicked.connect(self._show_in_folder)
        self._open.hide()
        self._remove = QPushButton("Remove")
        self._remove.clicked.connect(lambda: self.removed.emit(self))
        self._remove.hide()

        buttons = QHBoxLayout()
        for btn in (self._action, self._open, self._remove):
            buttons.addWidget(btn)

        text = QVBoxLayout()
        text.addWidget(self._title)
        text.addWidget(self._bar)
        text.addWidget(self._status)

        row = QHBoxLayout(self)
        row.addWidget(self._thumb)
        row.addLayout(text, stretch=1)
        row.addLayout(buttons)

        signals = worker.signals
        signals.started.connect(self._on_started)
        signals.info.connect(self._on_info)
        signals.progress.connect(self._on_progress)
        signals.finished.connect(self._on_finished)
        signals.failed.connect(self._on_failed)
        signals.cancelled.connect(self._on_cancelled)

    # --- slots -----------------------------------------------------------
    def _on_started(self) -> None:
        self._bar.setRange(0, 0)  # busy: working, but no percentage yet
        self._status.setText(self._start_text)

    def _on_info(self, info: VideoInfo, thumb: bytes) -> None:
        self._title.setText(info.title)
        self._thumb_bytes = thumb
        pixmap = QPixmap()
        if thumb and pixmap.loadFromData(thumb):
            self._thumb.setPixmap(
                pixmap.scaled(
                    THUMB_W,
                    THUMB_H,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        self._status.setText("Starting…")

    def _on_progress(self, progress: Progress) -> None:
        if progress.stage.value == "processing":
            self._bar.setRange(0, 0)
        else:
            self._bar.setRange(0, 100)
            self._bar.setValue(int(progress.percent))
        self._status.setText(format_status(progress))

    def _on_finished(self, path: str, subtitle_error: str) -> None:
        self._file_path = Path(path)
        self._bar.setRange(0, 100)
        self._bar.setValue(100)
        note = f" – but subtitles failed: {subtitle_error}" if subtitle_error else ""
        self._status.setText(f"Done{note}")
        self._done_ui(show_folder=True)
        self.completed.emit(self, path)

    def _on_failed(self, message: str) -> None:
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._status.setObjectName("error")
        self._status.setStyleSheet("")  # force re-polish with the new object name
        self._status.setText(f"Failed: {message}")
        self._done_ui()

    def _on_cancelled(self) -> None:
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._status.setText("Cancelled")
        self._done_ui()

    # --- what a listener needs to know -------------------------------------
    @property
    def title(self) -> str:
        return self._title.text()

    @property
    def thumbnail(self) -> bytes:
        """The thumbnail image data as received (empty if there is none)."""
        return self._thumb_bytes

    # --- actions ---------------------------------------------------------
    def cancel(self) -> None:
        """Stop this download (no-op once it has finished)."""
        self._worker.cancel()

    def _on_action(self) -> None:
        self._action.setEnabled(False)
        self._status.setText("Cancelling…")
        self.cancel()

    def _show_in_folder(self) -> None:
        if self._file_path:
            reveal(self._file_path)

    def _done_ui(self, show_folder: bool = False) -> None:
        self._action.hide()
        self._open.setVisible(show_folder)
        self._remove.show()
