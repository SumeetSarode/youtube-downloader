import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ytd.core.models import PlaylistEntry, PlaylistInfo
from ytd.gui.formatting import format_duration
from ytd.gui.playlist_dialogs import PlaylistPicker

INFO = PlaylistInfo(
    "Linear Algebra",
    (
        PlaylistEntry("http://v/1", "Vectors", 600),
        PlaylistEntry("http://v/2", "Matrices", 3725),
        PlaylistEntry("http://v/3", "Determinants", None),
        PlaylistEntry("http://v/4", "Vectors again"),
    ),
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def picker(app):
    dialog = PlaylistPicker(INFO)
    yield dialog
    dialog.close()


def tick(picker, *rows):
    for row in rows:
        picker._list.item(row).setCheckState(Qt.CheckState.Checked)


def test_opens_maximized_with_nothing_selected(picker):
    assert picker.windowState() & Qt.WindowState.WindowMaximized
    assert picker.selected_entries() == []
    assert not picker._download.isEnabled()
    assert picker._count.text() == "0 of 4 selected"


def test_selection_follows_ticks_in_playlist_order(picker):
    tick(picker, 2, 0)  # ticked out of order
    assert [e.title for e in picker.selected_entries()] == ["Vectors", "Determinants"]
    assert picker._download.isEnabled()
    assert picker._download.text() == "Download 2 videos"
    assert picker._count.text() == "2 of 4 selected"


def test_singular_button_text(picker):
    tick(picker, 1)
    assert picker._download.text() == "Download 1 video"


def test_select_all_and_none(picker):
    picker._set_all(Qt.CheckState.Checked)
    assert len(picker.selected_entries()) == 4
    picker._set_all(Qt.CheckState.Unchecked)
    assert picker.selected_entries() == []
    assert not picker._download.isEnabled()


def test_filter_hides_rows_and_select_all_only_touches_visible(picker):
    picker._filter.setText("vectors")
    hidden = [picker._list.item(r).isHidden() for r in range(4)]
    assert hidden == [False, True, True, False]
    picker._set_all(Qt.CheckState.Checked)
    assert [e.title for e in picker.selected_entries()] == ["Vectors", "Vectors again"]
    picker._filter.clear()
    assert not any(picker._list.item(r).isHidden() for r in range(4))
    assert len(picker.selected_entries()) == 2  # clearing the filter keeps ticks


def test_rows_show_number_and_duration(picker):
    assert picker._list.item(0).text() == "1.  Vectors    (10:00)"
    assert picker._list.item(1).text().endswith("(1:02:05)")
    assert picker._list.item(2).text() == "3.  Determinants"  # unknown duration: no brackets


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(None, ""), (0, ""), (5, "0:05"), (65, "1:05"), (3600, "1:00:00"), (3725, "1:02:05")],
)
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text
