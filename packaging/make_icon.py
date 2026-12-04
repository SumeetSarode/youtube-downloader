"""Draws windows/ytd.ico (the Desktop shortcut's icon) in the app's own colours.

Run from the repo root:  python packaging/make_icon.py
"""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPolygonF

from ytd.gui.styles import GREEN

SIZE = 256


def draw() -> QImage:
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    painter.setBrush(QColor(GREEN))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(8, 8, SIZE - 16, SIZE - 16), 48, 48)

    painter.setBrush(QColor("white"))  # a "download" arrow
    painter.drawRect(QRectF(104, 40, 48, 70))
    painter.drawPolygon(QPolygonF([QPointF(68, 104), QPointF(188, 104), QPointF(128, 168)]))

    font = QFont()
    font.setBold(True)
    font.setPixelSize(58)
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(QRectF(8, 172, SIZE - 16, 66), Qt.AlignmentFlag.AlignCenter, "YTD")
    painter.end()
    return image


def to_ico(image: QImage) -> bytes:
    """An .ico holding one PNG-compressed 256px image (Windows Vista and newer read it natively).

    Qt's own ICO writer stores the same picture uncompressed: 270 KB instead of a few.
    """
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    png = bytes(buffer.data())
    header = struct.pack("<HHH", 0, 1, 1)  # reserved, type 1 = icon, one image
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 6 + 16)  # 0 x 0 means 256 x 256
    return header + entry + png


def main() -> None:
    QGuiApplication(sys.argv)
    target = Path(__file__).resolve().parent.parent / "windows" / "ytd.ico"
    target.write_bytes(to_ico(draw()))
    print(f"wrote {target} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
