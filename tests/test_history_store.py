import time

import pytest

from ytd.core.history import KIND_CONVERT, KIND_DOWNLOAD, HistoryStore, NewHistoryItem


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "data" / "nested" / "history.db")  # parent folders are created


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"v" * 5000)
    return path


def item(title="Clip", kind=KIND_DOWNLOAD, source="https://x/y", detail="720p"):
    return NewHistoryItem(kind, title, source, detail)


def test_add_records_everything_we_need_to_find_the_file_again(store, video):
    entry = store.add(item(), video, thumbnail=b"PNGDATA", now=1000.0)

    assert (entry.kind, entry.title, entry.source, entry.detail) == ("download", "Clip", "https://x/y", "720p")
    assert entry.path == str(video.absolute())
    assert entry.size == 5000
    assert entry.fingerprint
    assert entry.created_at == 1000.0
    assert entry.thumbnail == b"PNGDATA"
    assert entry.searched_at is None


def test_entries_come_back_newest_first_and_survive_reopening(store, video, tmp_path):
    store.add(item("old"), video, now=1.0)
    store.add(item("new"), video, now=3.0)
    store.add(item("middle"), video, now=2.0)

    reopened = HistoryStore(tmp_path / "data" / "nested" / "history.db")
    assert [e.title for e in reopened.all()] == ["new", "middle", "old"]


def test_remove_and_clear(store, video):
    keep = store.add(item("keep"), video)
    drop = store.add(item("drop"), video)
    store.remove(drop.id)
    assert [e.id for e in store.all()] == [keep.id]
    store.clear()
    assert store.all() == []


def test_removing_history_never_touches_the_file(store, video):
    entry = store.add(item(), video)
    store.remove(entry.id)
    store.clear()
    assert video.exists()


def test_relink_points_an_entry_at_a_different_file(store, video, tmp_path):
    entry = store.add(item(), video)
    other = tmp_path / "other.mkv"
    other.write_bytes(b"o" * 777)

    updated = store.relink(entry.id, other)

    assert updated.path == str(other.absolute())
    assert updated.size == 777
    assert updated.fingerprint != entry.fingerprint
    assert updated.title == "Clip"  # what it *is* did not change, only where/which file


def test_update_path_changes_only_the_path(store, video, tmp_path):
    entry = store.add(item(), video)
    store.mark_searched([entry.id], when=5.0)
    store.update_path(entry.id, tmp_path / "moved.mp4")

    after = store.get(entry.id)
    assert after.path == str((tmp_path / "moved.mp4").absolute())
    assert (after.size, after.fingerprint) == (entry.size, entry.fingerprint)
    assert after.searched_at is None  # it is findable again, so it counts as never-missing


def test_search_bookkeeping(store, video):
    a, b = store.add(item("a"), video), store.add(item("b"), video)
    store.mark_searched([a.id, b.id], when=42.0)
    assert {e.searched_at for e in store.all()} == {42.0}
    store.forget_search(a.id)
    assert store.get(a.id).searched_at is None
    assert store.get(b.id).searched_at == 42.0


def test_get_unknown_id_is_none(store):
    assert store.get(999) is None


def test_conversions_are_recorded_too(store, video):
    entry = store.add(item("clip.mov", KIND_CONVERT, "/Users/me/clip.mov", "MP3 (audio)"), video)
    assert (entry.kind, entry.source, entry.detail) == ("convert", "/Users/me/clip.mov", "MP3 (audio)")


def test_titles_with_quotes_and_unicode_are_stored_safely(store, video):
    nasty = "Robert'); DROP TABLE history;-- \u2603 \u00e9\u00e8 \u65e5\u672c\u8a9e"
    store.add(item(nasty), video)
    assert store.all()[0].title == nasty


def test_the_database_can_be_used_from_several_threads(store, video):
    import threading

    errors = []

    def work(n):
        try:
            for i in range(10):
                store.add(item(f"{n}-{i}"), video)
                store.all()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert errors == []
    assert len(store.all()) == 40


def test_file_key_is_none_without_an_id(store, video):
    entry = store.add(item(), video)
    if entry.volume is None:  # platforms/disks with no stable IDs
        assert entry.file_key is None
    else:
        assert entry.file_key.file_id == entry.file_id
