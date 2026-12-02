"""Following a file through renames, moves and copies. The user's scenarios, as tests."""

import os
import random
import shutil
import sys
import threading
from pathlib import Path

import pytest

from ytd.core import relocate
from ytd.core.filetrack import fingerprint, identify, locate
from ytd.core.history import HistoryStore, NewHistoryItem, locate_quick
from ytd.core.relocate import find_moved

SUPPORTED = sys.platform in ("darwin", "win32")
needs_file_ids = pytest.mark.skipif(not SUPPORTED, reason="file IDs: macOS and Windows only")

ITEM = NewHistoryItem("download", "Holiday", "https://youtu.be/x", "720p")


def make_video(path: Path, seed: int = 1, size: int = 400_000) -> Path:
    """A file with distinctive, reproducible content (bigger than the fingerprint's three samples)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(random.Random(seed).randbytes(size))
    return path


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "app-data" / "history.db")


@pytest.fixture
def downloads(tmp_path):
    return tmp_path / "Downloads"


def same_file(a: Path | None, b: Path) -> bool:
    return a is not None and a.resolve() == b.resolve()


# --- scenario 1: rename, same place ------------------------------------------------
@needs_file_ids
def test_rename_in_the_same_folder(store, downloads):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)

    renamed = video.rename(downloads / "holiday final.mp4")

    assert same_file(locate_quick(entry), renamed)


# --- scenario 2: rename and move elsewhere -------------------------------------------
@needs_file_ids
def test_rename_and_move_to_another_folder(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)

    (tmp_path / "Desktop").mkdir()
    moved = Path(shutil.move(video, tmp_path / "Desktop" / "my trip.mp4"))

    assert same_file(locate_quick(entry), moved)


# --- scenario 4: rename the parent folder --------------------------------------------
@needs_file_ids
def test_rename_the_parent_folder(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)

    downloads.rename(tmp_path / "Old Downloads")

    assert same_file(locate_quick(entry), tmp_path / "Old Downloads" / "Holiday.mp4")


@needs_file_ids
def test_rename_parent_and_file_and_move_everything(store, downloads, tmp_path):
    video = make_video(downloads / "sub" / "Holiday.mp4")
    entry = store.add(ITEM, video)

    (downloads / "sub" / "Holiday.mp4").rename(downloads / "sub" / "x.mp4")
    (downloads / "sub").rename(downloads / "renamed sub")
    downloads.rename(tmp_path / "Desktop")

    assert same_file(locate_quick(entry), tmp_path / "Desktop" / "renamed sub" / "x.mp4")


# --- scenario 3: copy, paste elsewhere, delete the old one, rename the copy ------------
@needs_file_ids
def test_copy_then_delete_cannot_be_followed_by_id_but_is_found_by_search(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)

    copy = tmp_path / "Projects" / "trip" / "raw footage.mp4"
    copy.parent.mkdir(parents=True)
    shutil.copy2(video, copy)  # copy + paste
    video.unlink()  # delete from the old location
    renamed = copy.rename(copy.with_name("final cut.mp4"))  # rename on the new one

    assert locate_quick(entry) is None  # a copy is a new file: its ID is new
    found = find_moved([entry], [tmp_path], threading.Event())
    assert same_file(found.get(entry.id), renamed)  # ...but its content is the same


def test_copy_then_delete_is_found_by_search_on_any_platform(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    copy = make_video(tmp_path / "elsewhere" / "other name.mkv", seed=1)  # identical content
    video.unlink()

    assert same_file(find_moved([entry], [tmp_path], threading.Event()).get(entry.id), copy)


# --- deleted: "not found" is fine -------------------------------------------------------
def test_deleted_file_is_not_found(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    video.unlink()

    assert locate_quick(entry) is None
    assert find_moved([entry], [tmp_path], threading.Event()) == {}


@needs_file_ids
def test_file_replaced_by_something_else_is_not_mistaken_for_it(store, downloads):
    video = make_video(downloads / "Holiday.mp4", seed=1)
    entry = store.add(ITEM, video)
    video.unlink()
    make_video(downloads / "Holiday.mp4", seed=3, size=123_456)  # different file, same name

    assert locate_quick(entry) is None


@needs_file_ids
def test_same_name_same_size_but_never_the_tracked_file_is_found_by_path(store, downloads):
    """Documented trade-off: an untouched path with the right size is trusted without hashing."""
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    assert locate_quick(entry) == video.absolute()


# --- the ID primitives -------------------------------------------------------------------
@needs_file_ids
def test_identify_and_locate_round_trip(tmp_path):
    video = make_video(tmp_path / "a.mp4")
    key = identify(video)
    assert key is not None and key.volume and key.file_id
    assert same_file(locate(key), video)


@needs_file_ids
def test_locate_returns_none_once_deleted(tmp_path):
    video = make_video(tmp_path / "a.mp4")
    key = identify(video)
    video.unlink()
    assert locate(key) is None


def test_identify_missing_file_is_none_not_a_crash(tmp_path):
    assert identify(tmp_path / "nope.mp4") is None


# --- search safety -------------------------------------------------------------------------
def test_only_files_of_the_right_size_are_hashed(store, downloads, tmp_path, monkeypatch):
    video = make_video(downloads / "Holiday.mp4", seed=1)
    entry = store.add(ITEM, video)
    video.unlink()

    for number in range(30):  # decoys: different sizes
        make_video(tmp_path / "pile" / f"decoy{number}.mp4", seed=number + 2, size=10_000 + number)
    make_video(tmp_path / "pile" / "same-size-different-content.mp4", seed=5, size=400_000)
    target = make_video(tmp_path / "pile" / "the one.mp4", seed=1)

    calls = []
    real = relocate.fingerprint
    monkeypatch.setattr(relocate, "fingerprint", lambda path: calls.append(path) or real(path))

    found = find_moved([entry], [tmp_path], threading.Event())

    assert same_file(found[entry.id], target)
    # Only same-size files may ever be read (the search also stops as soon as it has the file,
    # so the look-alike is hashed or not depending on directory order: both are fine).
    assert calls and {Path(c).name for c in calls} <= {"the one.mp4", "same-size-different-content.mp4"}


def test_hidden_and_system_folders_are_not_searched(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    video.unlink()
    for hidden in (".cache", "node_modules", "Library", "Photos.photoslibrary", "Some.app"):
        make_video(tmp_path / hidden / "copy.mp4", seed=1)

    assert find_moved([entry], [tmp_path], threading.Event()) == {}


def test_search_stops_when_cancelled(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    video.unlink()
    make_video(tmp_path / "copy.mp4", seed=1)

    cancel = threading.Event()
    cancel.set()
    assert find_moved([entry], [tmp_path], cancel) == {}


def test_search_gives_up_when_the_time_budget_is_spent(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    video.unlink()
    make_video(tmp_path / "copy.mp4", seed=1)

    assert find_moved([entry], [tmp_path], threading.Event(), time_budget_s=-1) == {}


def test_several_missing_files_are_found_in_one_pass(store, downloads, tmp_path):
    a = store.add(ITEM, make_video(downloads / "a.mp4", seed=1))
    b = store.add(ITEM, make_video(downloads / "b.mp4", seed=2, size=500_000))
    gone = store.add(ITEM, make_video(downloads / "c.mp4", seed=3, size=600_000))
    new_a = make_video(tmp_path / "x" / "new a.mp4", seed=1)
    new_b = make_video(tmp_path / "y" / "z" / "new b.mp4", seed=2, size=500_000)
    for name in ("a", "b", "c"):
        (downloads / f"{name}.mp4").unlink()

    found = find_moved([a, b, gone], [tmp_path], threading.Event())

    assert set(found) == {a.id, b.id}
    assert same_file(found[a.id], new_a) and same_file(found[b.id], new_b)


def test_empty_files_never_match_each_other(store, downloads, tmp_path):
    empty = downloads / "empty.mp4"
    empty.parent.mkdir()
    empty.touch()
    entry = store.add(ITEM, empty)
    empty.unlink()
    (tmp_path / "other-empty.mp4").touch()

    assert find_moved([entry], [tmp_path], threading.Event()) == {}


def test_unreadable_folders_are_skipped_quietly(store, downloads, tmp_path):
    video = make_video(downloads / "Holiday.mp4")
    entry = store.add(ITEM, video)
    video.unlink()
    target = make_video(tmp_path / "ok" / "copy.mp4", seed=1)
    locked = tmp_path / "locked"
    locked.mkdir()
    make_video(locked / "x.mp4", seed=9)
    if os.name == "posix":
        locked.chmod(0)
    try:
        assert same_file(find_moved([entry], [tmp_path], threading.Event()).get(entry.id), target)
    finally:
        locked.chmod(0o755)


# --- fingerprint ----------------------------------------------------------------------------
def test_fingerprint_ignores_names_and_catches_content_changes(tmp_path):
    a = make_video(tmp_path / "a.mp4", seed=1)
    renamed_copy = tmp_path / "other" / "totally different name.mkv"
    renamed_copy.parent.mkdir()
    shutil.copy(a, renamed_copy)
    assert fingerprint(a) == fingerprint(renamed_copy)

    changed = bytearray(a.read_bytes())
    changed[len(changed) // 2] ^= 0xFF  # one flipped byte in the middle
    tweaked = tmp_path / "tweaked.mp4"
    tweaked.write_bytes(bytes(changed))
    assert fingerprint(tweaked) != fingerprint(a)


@pytest.mark.parametrize("size", [0, 1, 1000, 3 * 64 * 1024, 3 * 64 * 1024 + 1, 1_000_000])
def test_fingerprint_works_at_every_size(tmp_path, size):
    path = tmp_path / "f.bin"
    path.write_bytes(os.urandom(size))
    assert fingerprint(path) == fingerprint(path)
