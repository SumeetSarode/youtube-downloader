"""Entry point: `python -m ytd`, the `ytd` console script, or the packaged app."""

from __future__ import annotations

import sys


def _say(text: str) -> None:
    if sys.stdout:  # a windowed Windows app has no stdout
        print(text)


def _self_test(args: list[str]) -> int:
    from ytd.selftest import find_problems, try_convert, try_download, try_history

    problems = find_problems()
    if error := try_convert():  # offline and quick: proves the Convert tab works in this build
        problems.append(f"test conversion failed: {error}")
    if error := try_history():  # ...and that History can record and follow a moved file
        problems.append(f"history check failed: {error}")
    if "--url" in args:  # optional real download: needs internet
        url = args[args.index("--url") + 1]
        if error := try_download(url):
            problems.append(f"test download failed: {error}")
    _say("\n".join(problems) if problems else "OK: tools found and everything works.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--self-test" in args:
        return _self_test(args)

    # Imported lazily so --self-test works without touching Qt.
    from PySide6.QtWidgets import QApplication

    from ytd.gui.main_window import MainWindow
    from ytd.gui.styles import STYLESHEET

    app = QApplication(sys.argv)
    app.setOrganizationName("YTD")  # names the per-user data folder where History is kept
    app.setApplicationName("YTD")
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
