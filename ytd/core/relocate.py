"""Finding a file again by searching, for when its file ID can't follow it.

The case this exists for: copy the file somewhere new, delete the original,
rename the copy. That is a brand-new file, so only its *content* (size plus
fingerprint) can tell us it is the same video.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Iterator

from .filetrack import fingerprint
from .history import HistoryEntry

DEFAULT_TIME_BUDGET_S = 120  # a search never runs longer than this

#: Never worth walking into: system/app data, caches and package folders.
_SKIP_NAMES = {
    "Library", "Applications", "node_modules", "AppData", "$RECYCLE.BIN",
    "System Volume Information", "__pycache__", "site-packages",
}  # fmt: skip
#: Folders that are really one opaque file (huge, and full of files we'd never match).
_SKIP_SUFFIXES = (".app", ".photoslibrary", ".imovielibrary", ".fcpbundle", ".tvlibrary", ".musiclibrary")


def default_roots() -> list[Path]:
    """Likely homes for a video first (so common cases finish fast), then the rest of home."""
    home = Path.home()
    likely = [home / name for name in ("Desktop", "Documents", "Downloads", "Movies", "Videos", "Music", "Pictures")]
    # iCloud Drive lives under ~/Library, which is otherwise skipped.
    likely.append(home / "Library" / "Mobile Documents" / "com~apple~CloudDocs")
    return [folder for folder in likely if folder.is_dir()] + [home]


def _skip_dir(name: str) -> bool:
    return name.startswith(".") or name in _SKIP_NAMES or name.lower().endswith(_SKIP_SUFFIXES)


def iter_files(roots: list[Path], cancel: threading.Event, deadline: float) -> Iterator[os.DirEntry]:
    """Every regular file under the roots, never visiting a folder twice."""
    seen: set[str] = set()
    for root in roots:
        stack = [str(root)]
        while stack:
            if cancel.is_set() or time.monotonic() > deadline:
                return
            directory = stack.pop()
            key = os.path.normcase(directory)
            if key in seen:
                continue
            seen.add(key)
            try:
                scanner = os.scandir(directory)
            except OSError:  # no permission, vanished, ...: just skip it
                continue
            with scanner:
                for entry in scanner:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not _skip_dir(entry.name):
                                stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            yield entry
                    except OSError:
                        continue


def find_moved(
    entries: list[HistoryEntry],
    roots: list[Path],
    cancel: threading.Event,
    time_budget_s: float = DEFAULT_TIME_BUDGET_S,
) -> dict[int, Path]:
    """Look for files matching these history entries. Returns {entry id: where it is now}.

    Only files whose size equals a wanted size get hashed, so a whole-home search
    costs about as much as listing the files.
    """
    wanted: dict[int, list[HistoryEntry]] = defaultdict(list)
    for entry in entries:
        if entry.size > 0:  # an empty file matches every other empty file
            wanted[entry.size].append(entry)
    total = sum(len(group) for group in wanted.values())

    found: dict[int, Path] = {}
    deadline = time.monotonic() + time_budget_s
    for dirent in iter_files(roots, cancel, deadline):
        try:
            size = dirent.stat(follow_symlinks=False).st_size
        except OSError:
            continue
        candidates = [entry for entry in wanted.get(size, ()) if entry.id not in found]
        if not candidates:
            continue
        try:
            fp = fingerprint(dirent.path)
        except OSError:
            continue
        for entry in candidates:
            if entry.fingerprint == fp:
                found[entry.id] = Path(dirent.path)
        if len(found) == total:  # everything located: stop early
            break
    return found
