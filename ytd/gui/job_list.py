"""A scrolling list of JobCards, newest on top, with an empty-state message."""

from __future__ import annotations

from PySide6.QtCore import Signal

from .job_card import JobCard
from .scroll_column import ScrollColumn


class JobList(ScrollColumn):
    completed = Signal(object, str)  # (card, path of the finished file), forwarded from any card

    def add(self, card: JobCard) -> None:
        """Put a card at the top of the list."""
        card.removed.connect(self.remove_widget)
        card.completed.connect(self.completed)
        self.insert_widget(card, 0)

    def add_all(self, cards: list[JobCard]) -> None:
        """Add a batch so that the first card ends up on top (reading order)."""
        for card in reversed(cards):
            self.add(card)

    def cards(self) -> list[JobCard]:
        """All cards, top to bottom."""
        return [widget for widget in self.widgets() if isinstance(widget, JobCard)]

    def cancel_all(self) -> None:
        for card in self.cards():
            card.cancel()
