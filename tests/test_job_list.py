import pytest
from PySide6.QtWidgets import QApplication

from ytd.gui.job_card import JobCard
from ytd.gui.job_list import JobList
from ytd.gui.worker import JobWorker


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def card(title):
    return JobCard(title, JobWorker())


@pytest.fixture
def jobs(app):
    return JobList("Nothing yet")


def test_starts_empty_with_a_hint(jobs):
    assert jobs.cards() == []
    assert not jobs._empty.isHidden()


def test_newest_card_goes_on_top_and_hides_the_hint(jobs):
    jobs.add(card("first"))
    jobs.add(card("second"))
    assert [c._title.text() for c in jobs.cards()] == ["second", "first"]
    assert jobs._empty.isHidden()


def test_removing_the_last_card_brings_the_hint_back(jobs):
    one, two = card("one"), card("two")
    jobs.add(one)
    jobs.add(two)
    one.removed.emit(one)
    assert [c._title.text() for c in jobs.cards()] == ["two"]
    assert jobs._empty.isHidden()  # one card still left
    two.removed.emit(two)
    assert jobs.cards() == []
    assert not jobs._empty.isHidden()


def test_cancel_all_reaches_every_card(jobs):
    jobs.add(card("a"))
    jobs.add(card("b"))
    jobs.cancel_all()
    assert all(c._worker._cancel.is_set() for c in jobs.cards())


def test_add_all_puts_the_first_card_on_top(jobs):
    jobs.add(card("older"))
    jobs.add_all([card("one"), card("two"), card("three")])
    assert [c._title.text() for c in jobs.cards()] == ["one", "two", "three", "older"]
