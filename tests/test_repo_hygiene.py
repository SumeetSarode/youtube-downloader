"""Guards that keep the repository publishable as a personal project, and the Windows files sane."""

import re
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Written in pieces so this file does not trip its own check.
COMPANY_TRACES = ["wal" + "mart", "wal-" + "mart", "w" + "mt", "sams" + "club", "s0s0" + "jww", "gec" + "github"]


def git(*args: str) -> str | None:
    try:
        result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def test_no_company_traces_in_tracked_files():
    listing = git("ls-files", "-z")
    if listing is None:
        pytest.skip("not a git checkout")
    pattern = re.compile("|".join(re.escape(trace) for trace in COMPANY_TRACES), re.IGNORECASE)
    offenders = []
    for name in filter(None, listing.split("\0")):
        path = ROOT / name
        if not path.is_file() or path.suffix in {".ico", ".png"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if pattern.search(text):
            offenders.append(name)
    assert offenders == [], f"company traces found in: {offenders}"


def test_no_company_traces_in_commit_identities():
    identities = git("log", "--format=%an %ae %cn %ce")
    if identities is None:
        pytest.skip("no git history here")
    pattern = re.compile("|".join(re.escape(trace) for trace in COMPANY_TRACES), re.IGNORECASE)
    assert not pattern.search(identities), "a commit carries a company name or address; use the personal identity"


@pytest.mark.parametrize("name", ["ytd.ps1", "Install YTD.bat"])
def test_windows_scripts_are_pure_ascii(name):
    """Windows PowerShell 5.1 reads BOM-less files in the ANSI code page, so anything else turns to mush."""
    data = (ROOT / "windows" / name).read_bytes()
    assert all(byte < 128 for byte in data)


def test_the_installer_and_the_launcher_use_the_same_repository():
    def repo_in(name: str) -> tuple[str, str]:
        text = (ROOT / "windows" / name).read_text(encoding="ascii")
        match = re.search(r"github\.com/([\w.-]+)/([\w.-]+?)(?:\.git|/archive)", text)
        assert match, f"no GitHub repository found in {name}"
        return match.group(1), match.group(2)

    assert repo_in("ytd.ps1") == repo_in("Install YTD.bat")


def test_the_desktop_icon_is_a_valid_ico_holding_a_png():
    data = (ROOT / "windows" / "ytd.ico").read_bytes()
    assert struct.unpack("<HHH", data[:6]) == (0, 1, 1)  # reserved, icon, one image
    size, offset = struct.unpack("<II", data[14:22])
    assert data[offset : offset + 8] == b"\x89PNG\r\n\x1a\n"
    assert offset + size == len(data)
    assert len(data) < 50_000  # a few KB, not an uncompressed bitmap
