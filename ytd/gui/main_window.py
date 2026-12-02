"""Main window: URL bar, options, and the list of downloads."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ytd.core.converter import Converter
from ytd.core.downloader import Downloader, safe_folder_name
from ytd.core.history import KIND_DOWNLOAD, HistoryStore, NewHistoryItem
from ytd.core.links import link_hint
from ytd.core.models import (
    SUBTITLE_LANGUAGES,
    VIDEO_QUALITIES,
    DownloadRequest,
    Mode,
    PlaylistEntry,
    PlaylistInfo,
)

from .convert_page import ConvertPage
from .history_page import HistoryPage
from .job_card import JobCard
from .job_list import JobList
from .playlist_dialogs import PlaylistChoice, PlaylistPicker, ask_playlist_choice
from .settings import Preferences, Settings, default_history_path
from .worker import DownloadWorker, PlaylistWorker

AUDIO_LABEL = "Audio only (MP3)"
MAX_PARALLEL_DOWNLOADS = 3


class MainWindow(QMainWindow):
    def __init__(
        self,
        downloader: Downloader | None = None,
        settings: Settings | None = None,
        converter: Converter | None = None,
        history: HistoryStore | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("YTD – Video Downloader & Converter")
        self.resize(860, 640)
        self._downloader = downloader or Downloader()
        self._settings = settings or Settings()
        self._pool = QThreadPool()  # our own pool, so closing the window can stop it
        self._pool.setMaxThreadCount(MAX_PARALLEL_DOWNLOADS)
        self._playlist_jobs: set[PlaylistWorker] = set()
        self._output_dir = Path()
        prefs = self._settings.load()

        download_tab = QWidget()
        download_layout = QVBoxLayout(download_tab)
        download_layout.setContentsMargins(0, 0, 0, 0)
        download_layout.setSpacing(0)
        download_layout.addWidget(self._build_header())
        self._jobs = JobList("No downloads yet. Paste a link above to get started.")
        download_layout.addWidget(self._jobs, stretch=1)

        self._convert_page = ConvertPage(converter, initial_format=prefs.convert_format)
        self._history = history or HistoryStore(default_history_path())
        self._history_page = HistoryPage(self._history)

        self._tabs = QTabWidget()
        tabs = self._tabs
        tabs.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)  # lets the stylesheet paint the whole strip
        tabs.addTab(download_tab, "Download")
        tabs.addTab(self._convert_page, "Convert")
        tabs.addTab(self._history_page, "History")
        tabs.currentChanged.connect(self._on_tab_changed)
        self._jobs.completed.connect(self._record_history)
        self._convert_page.job_completed.connect(self._record_history)
        logo = QLabel("YTD")
        logo.setObjectName("logo")
        logo.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        tabs.setCornerWidget(logo, Qt.Corner.TopLeftCorner)  # brand sits left of the tabs
        self.setCentralWidget(tabs)

        self._apply_preferences(prefs)
        self._connect_preference_signals()

    # --- UI construction --------------------------------------------------
    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(20, 16, 20, 16)

        tagline = QLabel("Paste a link from YouTube or 1000+ other sites")
        tagline.setObjectName("tagline")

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
        options_row = QHBoxLayout()
        options_row.addWidget(QLabel("Quality:"))
        options_row.addWidget(self._quality)
        options_row.addSpacing(16)
        options_row.addWidget(self._subtitles)
        options_row.addSpacing(6)
        options_row.addWidget(self._subtitle_lang)
        options_row.addStretch()

        self._folder_label = QLabel()
        self._folder_label.setObjectName("muted")
        browse = QPushButton("Change folder…")
        browse.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Save to:"))
        folder_row.addWidget(self._folder_label, stretch=1)
        folder_row.addWidget(browse)

        layout.addWidget(tagline)
        layout.addLayout(url_row)
        layout.addLayout(options_row)
        layout.addLayout(folder_row)
        return header

    # --- preferences ------------------------------------------------------
    def _apply_preferences(self, prefs: Preferences) -> None:
        self._output_dir = prefs.output_dir
        self._folder_label.setText(str(prefs.output_dir))
        # setCurrentText ignores unknown labels, so stale saved values are harmless.
        self._quality.setCurrentText(prefs.quality)
        self._subtitles.setChecked(prefs.subtitles)
        self._subtitle_lang.setCurrentText(prefs.subtitle_lang)
        self._sync_subtitle_controls()

    def _connect_preference_signals(self) -> None:
        self._quality.currentTextChanged.connect(self._sync_subtitle_controls)
        self._subtitles.toggled.connect(self._sync_subtitle_controls)
        for signal in (
            self._quality.currentTextChanged,
            self._subtitles.toggled,
            self._subtitle_lang.currentTextChanged,
            self._convert_page.format_changed,
        ):
            signal.connect(self._save_preferences)

    def _save_preferences(self) -> None:
        self._settings.save(
            Preferences(
                output_dir=self._output_dir,
                quality=self._quality.currentText(),
                subtitles=self._subtitles.isChecked(),
                subtitle_lang=self._subtitle_lang.currentText(),
                convert_format=self._convert_page.format_label(),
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
        if link_hint(url).is_playlist:
            self._read_playlist(request)  # we ask what to do once we know what's inside
        else:
            self._url.clear()
            self._add_cards([(url, request)])

    def _read_playlist(self, request: DownloadRequest) -> None:
        if self._playlist_jobs:
            self.statusBar().showMessage("Still reading the previous playlist…", 3000)
            return
        self.statusBar().showMessage("Reading playlist…")
        job = PlaylistWorker(request, self._downloader)
        self._playlist_jobs.add(job)
        job.signals.ready.connect(self._on_playlist_ready)
        job.signals.failed.connect(self._on_playlist_failed)
        self._pool.start(job)

    def _on_playlist_ready(self, job: PlaylistWorker, info: PlaylistInfo) -> None:
        self._playlist_jobs.discard(job)
        self.statusBar().clearMessage()
        request = job.request
        if not info.entries:
            self.statusBar().showMessage("That playlist is empty or private.")
            return

        playlist_folder = request.output_dir / safe_folder_name(info.title) if info.title else request.output_dir
        if len(info.entries) == 1:  # nothing to choose between
            entries, folder = list(info.entries), request.output_dir
        else:
            choice = ask_playlist_choice(self, info, link_hint(request.url).has_video)
            if choice is PlaylistChoice.THIS_VIDEO:
                self._url.clear()
                self._add_cards([(request.url, request)])  # noplaylist is on: just that video
                return
            if choice is PlaylistChoice.ALL:
                entries, folder = list(info.entries), playlist_folder
            elif choice is PlaylistChoice.PICK:
                picker = PlaylistPicker(info, self)
                if picker.exec() != QDialog.DialogCode.Accepted:
                    return
                entries, folder = picker.selected_entries(), playlist_folder
            else:  # cancelled: leave the link in the box so nothing is lost
                return

        self._url.clear()
        self._queue_entries(entries, request, folder)

    def _queue_entries(self, entries: list[PlaylistEntry], request: DownloadRequest, folder: Path) -> None:
        count = len(entries)
        self.statusBar().showMessage(f"Queued {count} video{'s' if count != 1 else ''}", 5000)
        self._add_cards(
            [(entry.title, replace(request, url=entry.url, output_dir=folder)) for entry in entries]
        )

    def _on_playlist_failed(self, job: PlaylistWorker, message: str) -> None:
        self._playlist_jobs.discard(job)
        self.statusBar().showMessage(f"Couldn't read that link: {message}")

    def _add_cards(self, items: list[tuple[str, DownloadRequest]]) -> None:
        """Show a card per (label, request), and download them in the order given."""
        workers = [DownloadWorker(request, self._downloader) for _, request in items]
        cards = [
            JobCard(label, worker, context=NewHistoryItem(KIND_DOWNLOAD, label, request.url, self._describe(request)))
            for (label, request), worker in zip(items, workers)
        ]
        self._jobs.add_all(cards)
        for worker in workers:
            self._pool.start(worker)

    @staticmethod
    def _describe(request: DownloadRequest) -> str:
        """The quality that was asked for, as shown in History."""
        if request.mode is Mode.AUDIO:
            return "MP3 audio"
        return f"{request.max_height}p" if request.max_height else "Best quality"

    def _on_tab_changed(self, index: int) -> None:
        if self._tabs.widget(index) is self._history_page:
            self._history_page.refresh()  # also follows files that moved since last time

    def _record_history(self, card: JobCard, path: str) -> None:
        item = card.context
        if not isinstance(item, NewHistoryItem) or not Path(path).is_file():  # e.g. yt-dlp gave us a folder
            return
        try:
            self._history.add(replace(item, title=card.title), path, card.thumbnail)
        except Exception as exc:  # noqa: BLE001 - a History problem must never hurt a finished download
            self.statusBar().showMessage(f"Couldn't save this to History: {exc}")

    def closeEvent(self, event: QCloseEvent) -> None:
        """Stop everything so the app really exits instead of lingering."""
        self._pool.clear()  # drop queued work that hasn't started
        self._jobs.cancel_all()
        self._convert_page.shutdown()  # cancels its jobs and waits for them to stop
        self._history_page.shutdown()  # ...and any search for moved files
        self._pool.waitForDone(5000)
        event.accept()
