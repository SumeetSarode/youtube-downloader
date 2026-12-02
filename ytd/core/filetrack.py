"""Recognise a file again after it has been moved or renamed.

Two independent tricks, from cheapest to most expensive:

* A file's permanent ID on its disk. The OS can turn that ID back into the file's
  *current* path, so renames, moves and even renaming a parent folder are followed
  instantly, with no searching. (macOS: `fsgetpath`; Windows: `OpenFileById`.)
  A copy is a new file with a new ID, so this cannot follow copy-then-delete.
* A content fingerprint (size plus a hash of a few samples of the data). Two files
  with the same fingerprint are the same video, whatever they are called or wherever
  they live. Used to verify an ID match and to find copies by searching.

Any failure here just means "can't track": callers fall back to searching.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import os
import struct
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileKey:
    volume: str  # where the file lived: a mount point (macOS) or a drive root like "C:\" (Windows)
    file_id: str  # the file system's permanent ID for the file, as text


# --- content fingerprint --------------------------------------------------------
_SAMPLE = 64 * 1024


def fingerprint(path: str | Path) -> str:
    """Size plus a hash of the start, middle and end. Quick even for multi-GB videos."""
    size = os.stat(path).st_size
    digest = hashlib.blake2b(str(size).encode(), digest_size=16)
    with open(path, "rb") as file:
        if size <= 3 * _SAMPLE:
            digest.update(file.read())
        else:
            for offset in (0, size // 2 - _SAMPLE // 2, size - _SAMPLE):
                file.seek(offset)
                digest.update(file.read(_SAMPLE))
    return digest.hexdigest()


# --- macOS ----------------------------------------------------------------------
class _FsId(ctypes.Structure):
    _fields_ = [("val", ctypes.c_int32 * 2)]


_STATFS_SIZE = 2168  # sizeof(struct statfs) on macOS
_FSID_OFFSET, _MOUNT_OFFSET, _MOUNT_LEN = 48, 88, 1024  # field offsets inside struct statfs


@functools.cache
def _libc() -> ctypes.CDLL:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.fsgetpath.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(_FsId), ctypes.c_uint64]
    libc.fsgetpath.restype = ctypes.c_ssize_t
    return libc


def _mac_volume(path: str) -> tuple[tuple[int, int], str]:
    """(fsid, mount point) of the volume that holds `path`."""
    libc = _libc()
    # Intel Macs export the 64-bit-inode variant under a suffixed name; Apple Silicon has only one.
    statfs = getattr(libc, "statfs$INODE64", None) or libc.statfs
    buf = ctypes.create_string_buffer(_STATFS_SIZE)
    if statfs(path.encode(), buf) != 0:
        raise OSError(ctypes.get_errno(), "statfs failed", path)
    fsid = struct.unpack_from("ii", buf, _FSID_OFFSET)
    mount = buf.raw[_MOUNT_OFFSET : _MOUNT_OFFSET + _MOUNT_LEN].split(b"\0", 1)[0].decode()
    return fsid, mount


def _mac_identify(path: Path) -> FileKey:
    _, mount = _mac_volume(str(path))
    return FileKey(volume=mount, file_id=str(os.stat(path).st_ino))


def _mac_locate(key: FileKey) -> Path | None:
    # The volume is looked up fresh from its mount point, because fsids can change between boots.
    fsid, _ = _mac_volume(key.volume)
    volume_id = _FsId()
    volume_id.val[0], volume_id.val[1] = fsid
    out = ctypes.create_string_buffer(4096)
    length = _libc().fsgetpath(out, len(out), ctypes.byref(volume_id), int(key.file_id))
    return Path(out.value.decode()) if length > 0 else None


# --- Windows --------------------------------------------------------------------
_FILE_READ_ATTRIBUTES = 0x0080
_SHARE_ALL = 0x7  # read | write | delete: never get in anyone's way
_OPEN_EXISTING = 3
_BACKUP_SEMANTICS = 0x02000000  # needed to open directories such as a drive root
_FILE_ID_INFO = 18  # FILE_INFO_BY_HANDLE_CLASS value for FileIdInfo
_FILE_ID_TYPE, _EXTENDED_FILE_ID_TYPE = 0, 2


@functools.cache
def _win32():
    """The Win32 calls we need, set up lazily so this module imports fine on any OS."""
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, handle,
    ]  # fmt: skip
    kernel32.CreateFileW.restype = handle
    kernel32.GetFileInformationByHandleEx.argtypes = [handle, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    kernel32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.GetVolumePathNameW.restype = wintypes.BOOL
    kernel32.OpenFileById.argtypes = [handle, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    kernel32.OpenFileById.restype = handle
    kernel32.GetFinalPathNameByHandleW.argtypes = [handle, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [handle]
    return kernel32


class _FileIdInfo(ctypes.Structure):  # FILE_ID_INFO
    _fields_ = [("VolumeSerialNumber", ctypes.c_ulonglong), ("FileId", ctypes.c_ubyte * 16)]


class _IdUnion(ctypes.Union):
    _fields_ = [("FileId", ctypes.c_longlong), ("ExtendedFileId", ctypes.c_ubyte * 16)]


class _FileIdDescriptor(ctypes.Structure):  # FILE_ID_DESCRIPTOR
    _fields_ = [("dwSize", ctypes.c_uint32), ("Type", ctypes.c_int), ("Id", _IdUnion)]


def _win_open(kernel32, path: str) -> int | None:
    handle = kernel32.CreateFileW(path, _FILE_READ_ATTRIBUTES, _SHARE_ALL, None, _OPEN_EXISTING, _BACKUP_SEMANTICS, None)
    return None if handle in (None, ctypes.c_void_p(-1).value) else handle


def _win_identify(path: Path) -> FileKey | None:
    kernel32 = _win32()
    handle = _win_open(kernel32, str(path))
    if handle is None:
        return None
    try:
        info = _FileIdInfo()
        if not kernel32.GetFileInformationByHandleEx(handle, _FILE_ID_INFO, ctypes.byref(info), ctypes.sizeof(info)):
            return None  # e.g. FAT/exFAT drives have no stable IDs
        root = ctypes.create_unicode_buffer(1024)
        if not kernel32.GetVolumePathNameW(str(path), root, len(root)):
            return None
        return FileKey(volume=root.value, file_id=bytes(info.FileId).hex())
    finally:
        kernel32.CloseHandle(handle)


def _win_locate(key: FileKey) -> Path | None:
    kernel32 = _win32()
    hint = _win_open(kernel32, key.volume)  # any handle on the right volume will do
    if hint is None:
        return None
    try:
        raw = bytes.fromhex(key.file_id)
        descriptor = _FileIdDescriptor()
        descriptor.dwSize = ctypes.sizeof(descriptor)
        if not any(raw[8:]):  # NTFS: a 64-bit ID zero-padded to 128 bits
            descriptor.Type = _FILE_ID_TYPE
            descriptor.Id.FileId = int.from_bytes(raw[:8], "little", signed=True)
        else:  # ReFS: a full 128-bit ID
            descriptor.Type = _EXTENDED_FILE_ID_TYPE
            ctypes.memmove(descriptor.Id.ExtendedFileId, raw, 16)
        handle = kernel32.OpenFileById(hint, ctypes.byref(descriptor), _FILE_READ_ATTRIBUTES, _SHARE_ALL, None, _BACKUP_SEMANTICS)
        if handle in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            buf = ctypes.create_unicode_buffer(4096)
            if not kernel32.GetFinalPathNameByHandleW(handle, buf, len(buf), 0):
                return None
            text = buf.value
            if text.startswith("\\\\?\\UNC\\"):
                text = "\\\\" + text[8:]
            elif text.startswith("\\\\?\\"):
                text = text[4:]
            return Path(text)
        finally:
            kernel32.CloseHandle(handle)
    finally:
        kernel32.CloseHandle(hint)


# --- public ---------------------------------------------------------------------
def identify(path: str | Path) -> FileKey | None:
    """The file's permanent ID, or None where the OS/file system can't provide one."""
    path = Path(path)
    try:
        if sys.platform == "darwin":
            return _mac_identify(path)
        if sys.platform == "win32":
            return _win_identify(path)
    except Exception:  # noqa: BLE001 - tracking is best-effort; searching is the fallback
        pass
    return None


def locate(key: FileKey) -> Path | None:
    """Where the file with this ID is now, or None (deleted, replaced, other disk...)."""
    try:
        if sys.platform == "darwin":
            return _mac_locate(key)
        if sys.platform == "win32":
            return _win_locate(key)
    except Exception:  # noqa: BLE001
        pass
    return None
