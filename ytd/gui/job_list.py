"""A scrolling list of JobCards, newest on top, with an empty-state message."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from .job_card import JobCard


class JobList(QScrollArea):
    def __init__(self, empty_text: str) -> None:
        super().__init__()
        self._layout = QVBoxLayout()
        self._layout.setContentsMargins(20, 16, 20, 16)
        self._layout.setSpacing(10)

        self._empty = QLabel(empty_text)
        self._empty.setObjectName("empty")
        self._layout.addWidget(self._empty)
        self._layout.addStretch()

        container = QWidget()
        container.setObjectName("list")
        container.setLayout(self._layout)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidget(container)

    def add(self, card: JobCard) -> None:
        """Put a card at the top of the list."""
        card.removed.connect(self._remove)
        self._empty.hide()
        self._layout.insertWidget(0, card)

    def add_all(self, cards: list[JobCard]) -> None:
        """Add a batch so that the first card ends up on top (reading order)."""
        for card in reversed(cards):
            self.add(card)

    def cards(self) -> list[JobCard]:
        """All cards, top to bottom."""
        items = (self._layout.itemAt(i).widget() for i in range(self._layout.count()))
        return [widget for widget in items if isinstance(widget, JobCard)]

    def cancel_all(self) -> None:
        for card in self.cards():
            card.cancel()

    def _remove(self, card: JobCard) -> None:
        self._layout.removeWidget(card)
        card.deleteLater()
        if not self.cards():
            self._empty.show()
