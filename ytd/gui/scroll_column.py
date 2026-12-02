"""A vertical, scrolling column of widgets with an 'empty' hint, shared by every list."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget


class ScrollColumn(QScrollArea):
    def __init__(self, empty_text: str) -> None:
        super().__init__()
        self._layout = QVBoxLayout()
        self._layout.setContentsMargins(20, 16, 20, 16)
        self._layout.setSpacing(10)

        self._empty = QLabel(empty_text)
        self._empty.setObjectName("empty")
        self._empty.setWordWrap(True)
        self._layout.addWidget(self._empty)
        self._layout.addStretch()

        container = QWidget()
        container.setObjectName("list")
        container.setLayout(self._layout)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidget(container)

    def insert_widget(self, widget: QWidget, index: int = 0) -> None:
        self._empty.hide()
        self._layout.insertWidget(index, widget)

    def add_widget(self, widget: QWidget) -> None:
        """Append at the bottom."""
        self.insert_widget(widget, len(self.widgets()))

    def widgets(self) -> list[QWidget]:
        """Everything in the column (not the hint or the spacer), top to bottom."""
        items = (self._layout.itemAt(i).widget() for i in range(self._layout.count()))
        return [widget for widget in items if widget is not None and widget is not self._empty]

    def remove_widget(self, widget: QWidget) -> None:
        self._layout.removeWidget(widget)
        widget.deleteLater()
        self._empty.setVisible(not self.widgets())

    def clear(self) -> None:
        for widget in self.widgets():
            self._layout.removeWidget(widget)
            widget.deleteLater()
        self._empty.show()
