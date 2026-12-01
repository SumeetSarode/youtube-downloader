"""Main window: URL bar, options, and the list of downloads."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ytd.core.downloader import Downloader
from ytd.core.models import VIDEO_QUALITIES, DownloadRequest, Mode

from .download_card import DownloadCard
from .worker import DownloadWorker

DEFAULT_DIR = Path.home() / "Downloads"
AUDIO_LABEL = "Audio only (MP3)"


class MainWindow(QMainWindow):
    def __init__(self, downloader: Downloader | None = None) -> None:
        super().__init__()
        self.setWindowTitle("YTD – Free Video Downloader")
        self.resize(860, 640)
        self._downloader = downloader or Downloader()
        self._pool = QThreadPool.globalInstance()
        self._output_dir = DEFAULT_DIR

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_list(), stretch=1)
        self.setCentralWidget(central)

    # --- UI construction --------------------------------------------------
    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(20, 16, 20, 16)

        logo = QLabel("YTD")
        logo.setObjectName("logo")
        tagline = QLabel("Paste a link from YouTube or 1000+ other sites")
        tagline.setObjectName("tagline")
        title_row = QHBoxLayout()
        title_row.addWidget(logo)
        title_row.addWidget(tagline)
        title_row.addStretch()

        self._url = QLineEdit()
        self._url.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self._url.setAccessibleName("Video URL")
        self._url.returnPressed.connect(self._start_download)
        paste = QPushButton("Paste")
        paste.clicked.connect(self._paste)
        go = QPushButton("Download")
        go.setObjectName("primary")
        go.setDefault(True)
        go.clicked.connect(self._start_download)
        url_row = QHBoxLayout()
        url_row.addWidget(self._url, stretch=1)
        url_row.addWidget(paste)
        url_row.addWidget(go)

        self._quality = QComboBox()
        self._quality.setAccessibleName("Quality")
        self._quality.addItems([*VIDEO_QUALITIES, AUDIO_LABEL])
        self._folder_label = QLabel()
        self._folder_label.setObjectName("muted")
        self._refresh_folder_label()
        browse = QPushButton("Change folder…")
        browse.clicked.connect(self._choose_folder)
        options_row = QHBoxLayout()
        options_row.addWidget(QLabel("Quality:"))
        options_row.addWidget(self._quality)
        options_row.addSpacing(16)
        options_row.addWidget(QLabel("Save to:"))
        options_row.addWidget(self._folder_label, stretch=1)
        options_row.addWidget(browse)

        layout.addLayout(title_row)
        layout.addLayout(url_row)
        layout.addLayout(options_row)
        return header

    def _build_list(self) -> QScrollArea:
        self._list_layout = QVBoxLayout()
        self._list_layout.setContentsMargins(20, 16, 20, 16)
        self._list_layout.setSpacing(10)

        self._empty = QLabel("No downloads yet. Paste a link above to get started.")
        self._empty.setObjectName("empty")
        self._list_layout.addWidget(self._empty)
        self._list_layout.addStretch()

        container = QWidget()
        container.setObjectName("list")
        container.setLayout(self._list_layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(container)
        return scroll

    # --- actions ----------------------------------------------------------
    def _paste(self) -> None:
        self._url.setText(QApplication.clipboard().text().strip())
        self._url.setFocus()

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save downloads to", str(self._output_dir))
        if chosen:
            self._output_dir = Path(chosen)
            self._refresh_folder_label()

    def _refresh_folder_label(self) -> None:
        self._folder_label.setText(str(self._output_dir))

    def _current_request(self, url: str) -> DownloadRequest:
        label = self._quality.currentText()
        if label == AUDIO_LABEL:
            return DownloadRequest(url, self._output_dir, Mode.AUDIO)
        return DownloadRequest(url, self._output_dir, Mode.VIDEO, VIDEO_QUALITIES[label])

    def _start_download(self) -> None:
        url = self._url.text().strip()
        if not url.lower().startswith(("http://", "https://")):
            self._url.setFocus()
            self._url.setPlaceholderText("Please paste a full link starting with https://")
            return

        worker = DownloadWorker(self._current_request(url), self._downloader)
        card = DownloadCard(url, worker)
        card.removed.connect(self._remove_card)

        self._empty.hide()
        self._list_layout.insertWidget(0, card)
        self._url.clear()
        self._pool.start(worker)

    def _remove_card(self, card: DownloadCard) -> None:
        self._list_layout.removeWidget(card)
        card.deleteLater()
        if self._list_layout.count() == 2:  # only the empty label + stretch remain
            self._empty.show()
