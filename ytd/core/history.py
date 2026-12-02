"""The History database: what was downloaded/converted, and where the file is now."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .filetrack import FileKey, fingerprint, identify, locate

KIND_DOWNLOAD = "download"
KIND_CONVERT = "convert"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT    NOT NULL,   -- 'download' or 'convert'
    title       TEXT    NOT NULL,
    source      TEXT    NOT NULL,   -- the link (downloads) or the original file (conversions)
    detail      TEXT    NOT NULL,   -- e.g. '720p' or 'MP3 (audio)'
    created_at  REAL    NOT NULL,   -- seconds since the epoch
    path        TEXT    NOT NULL,   -- where the file was last seen
    size        INTEGER NOT NULL,
    fingerprint TEXT    NOT NULL,   -- see filetrack.fingerprint
    volume      TEXT,               -- see filetrack.FileKey (NULL: this disk has no stable IDs)
    file_id     TEXT,
    searched_at REAL,               -- when we last searched for it (NULL: never)
    thumbnail   BLOB    NOT NULL DEFAULT x''
)
"""
_COLUMNS = (
    "id, kind, title, source, detail, created_at, path, size, fingerprint, volume, file_id, searched_at, thumbnail"
)


@dataclass(frozen=True)
class NewHistoryItem:
    """What the app knows about a finished job, before the file itself is looked at."""

    kind: str
    title: str
    source: str
    detail: str


@dataclass(frozen=True)
class HistoryEntry:
    id: int
    kind: str
    title: str
    source: str
    detail: str
    created_at: float
    path: str
    size: int
    fingerprint: str
    volume: str | None
    file_id: str | None
    searched_at: float | None
    thumbnail: bytes

    @property
    def file_key(self) -> FileKey | None:
        return FileKey(self.volume, self.file_id) if self.volume and self.file_id else None


class _AutoClose(sqlite3.Connection):
    """sqlite3's own `with` only commits; it never closes. This does both."""

    def __init__(self, db: Path) -> None:
        super().__init__(str(db), timeout=10)

    def __exit__(self, *exc_info):
        try:
            return super().__exit__(*exc_info)
        finally:
            self.close()


class HistoryStore:
    """SQLite-backed. Every call opens its own connection, so any thread may use it."""

    def __init__(self, db_path: str | Path) -> None:
        self._db = Path(db_path)
        self._db.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return _AutoClose(self._db)

    # --- writing ---------------------------------------------------------------
    def add(self, item: NewHistoryItem, path: str | Path, thumbnail: bytes = b"", now: float | None = None) -> HistoryEntry:
        file = Path(path).absolute()
        key = identify(file)
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO history (kind, title, source, detail, created_at, path, size, fingerprint, volume, file_id, thumbnail)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item.kind, item.title, item.source, item.detail, now if now is not None else time.time(),
                    str(file), file.stat().st_size, fingerprint(file),
                    key.volume if key else None, key.file_id if key else None, thumbnail,
                ),
            )  # fmt: skip
            return self._get(conn, cursor.lastrowid)

    def relink(self, entry_id: int, path: str | Path) -> HistoryEntry:
        """Point an entry at the file that is at `path` now (re-reading its size, ID and fingerprint)."""
        file = Path(path).absolute()
        key = identify(file)
        with self._connect() as conn:
            conn.execute(
                "UPDATE history SET path=?, size=?, fingerprint=?, volume=?, file_id=?, searched_at=NULL WHERE id=?",
                (str(file), file.stat().st_size, fingerprint(file), key.volume if key else None, key.file_id if key else None, entry_id),
            )  # fmt: skip
            return self._get(conn, entry_id)

    def update_path(self, entry_id: int, path: str | Path) -> None:
        """Same file, new location (found via its ID): only the path changes."""
        with self._connect() as conn:
            conn.execute("UPDATE history SET path=?, searched_at=NULL WHERE id=?", (str(Path(path).absolute()), entry_id))

    def mark_searched(self, entry_ids: list[int], when: float | None = None) -> None:
        stamp = when if when is not None else time.time()
        with self._connect() as conn:
            conn.executemany("UPDATE history SET searched_at=? WHERE id=?", [(stamp, i) for i in entry_ids])

    def forget_search(self, entry_id: int) -> None:
        """Allow the next refresh to search for this entry again."""
        with self._connect() as conn:
            conn.execute("UPDATE history SET searched_at=NULL WHERE id=?", (entry_id,))

    def remove(self, entry_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM history WHERE id=?", (entry_id,))

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM history")

    # --- reading ---------------------------------------------------------------
    def all(self) -> list[HistoryEntry]:
        """Newest first."""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT {_COLUMNS} FROM history ORDER BY created_at DESC, id DESC").fetchall()
        return [HistoryEntry(*row) for row in rows]

    def get(self, entry_id: int) -> HistoryEntry | None:
        with self._connect() as conn:
            return self._get(conn, entry_id)

    @staticmethod
    def _get(conn: sqlite3.Connection, entry_id: int | None) -> HistoryEntry | None:
        row = conn.execute(f"SELECT {_COLUMNS} FROM history WHERE id=?", (entry_id,)).fetchone()
        return HistoryEntry(*row) if row else None


def locate_quick(entry: HistoryEntry) -> Path | None:
    """Where this file is now, if that can be worked out instantly (no searching).

    1. Still where we last saw it (and still the same size)? Done.
    2. Otherwise ask the file system where the file with our saved ID went, and make
       sure it really is the same file. This follows renames, moves, and renamed folders.
    """
    saved = Path(entry.path)
    try:
        if saved.is_file() and saved.stat().st_size == entry.size:
            return saved
    except OSError:
        pass

    key = entry.file_key
    found = locate(key) if key else None
    if found is not None:
        try:
            if found.is_file() and found.stat().st_size == entry.size and fingerprint(found) == entry.fingerprint:
                return found
        except OSError:
            pass
    return None
