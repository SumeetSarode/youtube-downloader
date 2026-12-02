"""Show a file in Finder / Explorer, with the file itself selected."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices


def reveal(path: str | Path) -> None:
    """Open the file's folder with the file highlighted (plain folder if that isn't possible)."""
    file = Path(path)
    if file.exists():
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(file)])
                return
            if sys.platform == "win32":
                # Explorer wants the whole thing as one command line: /select,"C:\path with spaces"
                subprocess.Popen(f'explorer /select,"{file}"')
                return
        except OSError:
            pass  # fall through to just opening the folder
    folder = file if file.is_dir() else file.parent
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
