"""Entry point: `python -m ytd` or the `ytd` console script."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from ytd.gui.main_window import MainWindow
from ytd.gui.styles import STYLESHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
