import threading
from pathlib import Path

import shiboken6
from PySide6.QtWidgets import QApplication
from yt_dlp.utils import DownloadCancelled

from ytd.core.models import DownloadRequest, PlaylistEntry, PlaylistInfo
from ytd.gui.worker import DownloadWorker, PlaylistWorker

QApplication.instance() or QApplication([])  # signals need a Qt application


class Boom:
    """Downloader whose every call raises `error`, like a download that gets cancelled."""

    def __init__(self, error):
        self.error = error

    def download(self, *args, **kwargs):
        raise self.error

    def list_playlist(self, url):
        return PlaylistInfo("t", (PlaylistEntry(url, "x"),))


REQUEST = DownloadRequest("http://x", Path("/tmp"))


def test_download_worker_exits_quietly_when_its_window_is_gone():
    worker = DownloadWorker(REQUEST, Boom(DownloadCancelled("Cancelled by user")))
    shiboken6.delete(worker.signals)  # what Qt does when the window is destroyed
    worker.run()  # must not raise "Signal source has been deleted"


def test_download_worker_error_path_also_survives_a_gone_window():
    worker = DownloadWorker(REQUEST, Boom(ValueError("nope")))
    shiboken6.delete(worker.signals)
    worker.run()


def test_playlist_worker_exits_quietly_when_its_window_is_gone():
    worker = PlaylistWorker(REQUEST, Boom(ValueError("nope")))
    shiboken6.delete(worker.signals)
    worker.run()


def test_queued_worker_cancelled_before_start_reports_cancelled():
    seen = []
    worker = DownloadWorker(REQUEST, Boom(AssertionError("must never start")))
    worker.signals.cancelled.connect(lambda: seen.append("cancelled"))
    worker.cancel()
    worker.run()
    assert seen == ["cancelled"]
