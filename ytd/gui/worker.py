"""Runs one download on a Qt thread-pool thread and reports via signals."""

from __future__ import annotations

import threading
import urllib.request

from PySide6.QtCore import QObject, QRunnable, Signal
from yt_dlp.utils import DownloadCancelled

from ytd.core.downloader import Downloader, clean_error
from ytd.core.models import DownloadRequest, Progress, VideoInfo


class WorkerSignals(QObject):
    info = Signal(object, bytes)  # VideoInfo, thumbnail bytes (may be empty)
    progress = Signal(object)  # Progress
    finished = Signal(str)  # final file path
    failed = Signal(str)  # human-readable error
    cancelled = Signal()


def _fetch_bytes(url: str | None, timeout: float = 10) -> bytes:
    if not url:
        return b""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310
            return resp.read()
    except Exception:  # a missing thumbnail must never break a download
        return b""


class DownloadWorker(QRunnable):
    def __init__(self, request: DownloadRequest, downloader: Downloader) -> None:
        super().__init__()
        self.setAutoDelete(False)  # the card owns us (and our signals)
        self.signals = WorkerSignals()
        self._request = request
        self._downloader = downloader
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def _on_info(self, info: VideoInfo) -> None:
        self.signals.info.emit(info, _fetch_bytes(info.thumbnail_url))

    def run(self) -> None:
        try:
            path = self._downloader.download(
                self._request,
                on_progress=self.signals.progress.emit,
                on_info=self._on_info,
                cancel=self._cancel,
            )
            self.signals.finished.emit(str(path))
        except DownloadCancelled:
            self.signals.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - surface anything to the user
            self.signals.failed.emit(clean_error(exc))
