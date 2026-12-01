"""Main window: URL bar, options, and the list of downloads."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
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

from ytd.core.downloader import Downloader, safe_folder_name
from ytd.core.models import (
    SUBTITLE_LANGUAGES,
    VIDEO_QUALITIES,
    DownloadRequest,
    Mode,
    PlaylistInfo,
)

from .download_card import DownloadCard
from .settings import Preferences, Settings
from .worker import DownloadWorker, PlaylistWorker

AUDIO_LABEL = "Audio only (MP3)"
MAX_PARALLEL_DOWNLOADS = 3


class MainWindow(QMainWindow):
    def __init__(self, downloader: Downloader | None = None, settings: Settings | None = None) -> None:
        super().__init__()
        self.setWindowTitle("YTD – Free Video Downloader")
        self.resize(860, 640)
        self._downloader = downloader or Downloader()
        self._settings = settings or Settings()
        self._pool = QThreadPool()  # our own pool, so closing the window can stop it
        self._pool.setMaxThreadCount(MAX_PARALLEL_DOWNLOADS)
        self._playlist_jobs: set[PlaylistWorker] = set()
        self._output_dir = Path()

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_list(), stretch=1)
        self.setCentralWidget(central)

        self._apply_preferences(self._settings.load())
        self._connect_preference_signals()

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
        self._subtitles = QCheckBox("Subtitles")
        self._subtitle_lang = QComboBox()
        self._subtitle_lang.setAccessibleName("Subtitle language")
        self._subtitle_lang.addItems(SUBTITLE_LANGUAGES)
        self._playlist = QCheckBox("Download whole playlist")
        options_row = QHBoxLayout()
        options_row.addWidget(QLabel("Quality:"))
        options_row.addWidget(self._quality)
        options_row.addSpacing(16)
        options_row.addWidget(self._subtitles)
        options_row.addSpacing(6)
        options_row.addWidget(self._subtitle_lang)
        options_row.addSpacing(16)
        options_row.addWidget(self._playlist)
        options_row.addStretch()

        self._folder_label = QLabel()
        self._folder_label.setObjectName("muted")
        browse = QPushButton("Change folder…")
        browse.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Save to:"))
        folder_row.addWidget(self._folder_label, stretch=1)
        folder_row.addWidget(browse)

        layout.addLayout(title_row)
        layout.addLayout(url_row)
        layout.addLayout(options_row)
        layout.addLayout(folder_row)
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

    # --- preferences ------------------------------------------------------
    def _apply_preferences(self, prefs: Preferences) -> None:
        self._output_dir = prefs.output_dir
        self._folder_label.setText(str(prefs.output_dir))
        # setCurrentText ignores unknown labels, so stale saved values are harmless.
        self._quality.setCurrentText(prefs.quality)
        self._subtitles.setChecked(prefs.subtitles)
        self._subtitle_lang.setCurrentText(prefs.subtitle_lang)
        self._playlist.setChecked(prefs.playlist)
        self._sync_subtitle_controls()

    def _connect_preference_signals(self) -> None:
        self._quality.currentTextChanged.connect(self._sync_subtitle_controls)
        self._subtitles.toggled.connect(self._sync_subtitle_controls)
        for signal in (
            self._quality.currentTextChanged,
            self._subtitles.toggled,
            self._subtitle_lang.currentTextChanged,
            self._playlist.toggled,
        ):
            signal.connect(self._save_preferences)

    def _save_preferences(self) -> None:
        self._settings.save(
            Preferences(
                output_dir=self._output_dir,
                quality=self._quality.currentText(),
                subtitles=self._subtitles.isChecked(),
                subtitle_lang=self._subtitle_lang.currentText(),
                playlist=self._playlist.isChecked(),
            )
        )

    def _sync_subtitle_controls(self) -> None:
        """Subtitles only make sense next to a video, not an MP3."""
        is_video = self._quality.currentText() != AUDIO_LABEL
        self._subtitles.setEnabled(is_video)
        self._subtitle_lang.setEnabled(is_video and self._subtitles.isChecked())

    # --- actions ----------------------------------------------------------
    def _paste(self) -> None:
        self._url.setText(QApplication.clipboard().text().strip())
        self._url.setFocus()

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save downloads to", str(self._output_dir))
        if chosen:
            self._output_dir = Path(chosen)
            self._folder_label.setText(chosen)
            self._save_preferences()

    def _current_request(self, url: str) -> DownloadRequest:
        label = self._quality.currentText()
        if label == AUDIO_LABEL:
            return DownloadRequest(url, self._output_dir, Mode.AUDIO)
        lang = SUBTITLE_LANGUAGES[self._subtitle_lang.currentText()] if self._subtitles.isChecked() else None
        return DownloadRequest(url, self._output_dir, Mode.VIDEO, VIDEO_QUALITIES[label], lang)

    def _start_download(self) -> None:
        url = self._url.text().strip()
        if not url.lower().startswith(("http://", "https://")):
            self._url.setFocus()
            self._url.setPlaceholderText("Please paste a full link starting with https://")
            return

        request = self._current_request(url)
        self._url.clear()
        if self._playlist.isChecked():
            self._expand_playlist(request)
        else:
            self._add_card(url, request)

    def _expand_playlist(self, request: DownloadRequest) -> None:
        self.statusBar().showMessage("Reading playlist…")
        job = PlaylistWorker(request, self._downloader)
        self._playlist_jobs.add(job)
        job.signals.ready.connect(self._on_playlist_ready)
        job.signals.failed.connect(self._on_playlist_failed)
        self._pool.start(job)

    def _on_playlist_ready(self, job: PlaylistWorker, info: PlaylistInfo) -> None:
        self._playlist_jobs.discard(job)
        request = job.request
        folder = request.output_dir / safe_folder_name(info.title) if info.title else request.output_dir
        count = len(info.entries)
        self.statusBar().showMessage(f"Queued {count} video{'s' if count != 1 else ''}", 5000)
        # Insert in reverse so the first video ends up at the top of the list.
        for entry in reversed(info.entries):
            self._add_card(entry.title, replace(request, url=entry.url, output_dir=folder))

    def _on_playlist_failed(self, job: PlaylistWorker, message: str) -> None:
        self._playlist_jobs.discard(job)
        self.statusBar().showMessage(f"Couldn't read that link: {message}")

    def _add_card(self, label: str, request: DownloadRequest) -> None:
        worker = DownloadWorker(request, self._downloader)
        card = DownloadCard(label, worker)
        card.removed.connect(self._remove_card)
        self._empty.hide()
        self._list_layout.insertWidget(0, card)
        self._pool.start(worker)

    def _remove_card(self, card: DownloadCard) -> None:
        self._list_layout.removeWidget(card)
        card.deleteLater()
        if self._list_layout.count() == 2:  # only the empty label + stretch remain
            self._empty.show()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Stop everything so the app really exits instead of lingering."""
        self._pool.clear()  # drop queued work that hasn't started
        for i in range(self._list_layout.count()):
            widget = self._list_layout.itemAt(i).widget()
            if isinstance(widget, DownloadCard):
                widget.cancel()
        self._pool.waitForDone(5000)
        event.accept()
