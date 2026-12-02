"""Background workers: run slow work off the UI thread and report via signals."""

from __future__ import annotations

import functools
import threading
import urllib.request
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, Signal
from yt_dlp.utils import DownloadCancelled

from ytd.core.converter import ConversionCancelled, Converter, ConvertRequest
from ytd.core.downloader import Downloader, clean_error
from ytd.core.history import HistoryEntry
from ytd.core.models import DownloadRequest, VideoInfo
from ytd.core.relocate import find_moved


class WorkerSignals(QObject):
    started = Signal()  # left the queue, now running
    info = Signal(object, bytes)  # VideoInfo, thumbnail bytes (may be empty)
    progress = Signal(object)  # Progress
    finished = Signal(str, str)  # final file path, note ("" or why subtitles failed)
    failed = Signal(str)  # human-readable error
    cancelled = Signal()


def _tolerate_closed_window(run: Callable[[object], None]) -> Callable[[object], None]:
    """Let a worker exit quietly if its window closed while it was still running.

    Qt then deletes the worker's signals and emit() raises RuntimeError. Nobody
    is listening any more, so there is nothing useful to report.
    """

    @functools.wraps(run)
    def wrapper(self: object) -> None:
        try:
            run(self)
        except RuntimeError:
            pass

    return wrapper


def _fetch_bytes(url: str | None, timeout: float = 10) -> bytes:
    if not url:
        return b""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310
            return resp.read()
    except Exception:  # a missing thumbnail must never break a download
        return b""


class JobWorker(QRunnable):
    """A cancellable background job that reports through `signals`.

    Subclasses implement `_execute`: do the work, emit `progress`/`info` as they
    go, and finish by emitting `finished`. Queueing, cancelling and error
    reporting are handled here once, for every kind of job.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setAutoDelete(False)  # the card owns us (and our signals)
        self.signals = WorkerSignals()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def _execute(self) -> None:
        raise NotImplementedError

    @_tolerate_closed_window
    def run(self) -> None:
        if self._cancel.is_set():  # cancelled while still waiting in the queue
            self.signals.cancelled.emit()
            return
        self.signals.started.emit()
        try:
            self._execute()
        except (DownloadCancelled, ConversionCancelled):
            self.signals.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - surface anything to the user
            self.signals.failed.emit(clean_error(exc))


class DownloadWorker(JobWorker):
    def __init__(self, request: DownloadRequest, downloader: Downloader) -> None:
        super().__init__()
        self._request = request
        self._downloader = downloader

    def _on_info(self, info: VideoInfo) -> None:
        self.signals.info.emit(info, _fetch_bytes(info.thumbnail_url))

    def _execute(self) -> None:
        result = self._downloader.download(
            self._request,
            on_progress=self.signals.progress.emit,
            on_info=self._on_info,
            cancel=self._cancel,
        )
        self.signals.finished.emit(str(result.path), result.subtitle_error or "")


class ConvertWorker(JobWorker):
    def __init__(self, request: ConvertRequest, converter: Converter) -> None:
        super().__init__()
        self._request = request
        self._converter = converter

    def _execute(self) -> None:
        source = self._request.source
        self.signals.info.emit(VideoInfo(title=source.name), self._converter.thumbnail(source))
        output = self._converter.convert(self._request, self.signals.progress.emit, self._cancel)
        self.signals.finished.emit(str(output), "")


class SearchSignals(QObject):
    done = Signal(object, object)  # SearchWorker, {history entry id: where its file is now}


class SearchWorker(QRunnable):
    """Searches the disk for files that moved in a way their file ID can't follow."""

    def __init__(self, entries: list[HistoryEntry], roots: list[Path]) -> None:
        super().__init__()
        self.setAutoDelete(False)  # HistoryPage keeps us alive until we report
        self.signals = SearchSignals()
        self.entries = entries
        self.cancelled = False
        self._roots = roots
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self.cancelled = True
        self._cancel.set()

    @_tolerate_closed_window
    def run(self) -> None:
        try:
            found = find_moved(self.entries, self._roots, self._cancel)
        except Exception:  # noqa: BLE001 - a failed search must not take the app down
            found = {}
        self.signals.done.emit(self, found)


class PlaylistSignals(QObject):
    # Both carry the worker so the (GUI-thread) slot knows which job reported.
    ready = Signal(object, object)  # PlaylistWorker, PlaylistInfo
    failed = Signal(object, str)  # PlaylistWorker, message


class PlaylistWorker(QRunnable):
    """Expands a playlist link into its videos."""

    def __init__(self, request: DownloadRequest, downloader: Downloader) -> None:
        super().__init__()
        self.setAutoDelete(False)  # MainWindow keeps us alive until we report
        self.signals = PlaylistSignals()
        self.request = request
        self._downloader = downloader

    @_tolerate_closed_window
    def run(self) -> None:
        try:
            self.signals.ready.emit(self, self._downloader.list_playlist(self.request.url))
        except Exception as exc:  # noqa: BLE001
            self.signals.failed.emit(self, clean_error(exc))
