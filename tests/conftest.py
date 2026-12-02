"""Make Qt run without a display so GUI tests work on CI and in terminals."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def pump():
    """pump(condition, seconds=5): run the Qt event loop until `condition()` is true."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    def run(condition, seconds: float = 5) -> bool:
        deadline = time.time() + seconds
        while not condition() and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        return bool(condition())

    return run


@pytest.fixture(autouse=True)
def isolated_history(tmp_path_factory, monkeypatch):
    """No test may ever touch the real History database in the user's app-data folder."""
    database = tmp_path_factory.mktemp("history") / "history.db"
    monkeypatch.setattr("ytd.gui.main_window.default_history_path", lambda: database)
