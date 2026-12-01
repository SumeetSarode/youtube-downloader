"""Cheap, offline guess about what a pasted link points at.

We only look at the URL (no network), so ordinary single-video links stay fast.
Only links that *look* like playlists are worth the extra lookup and prompt.
Currently YouTube-specific: other sites' playlist links are treated as one link.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse


@dataclass(frozen=True)
class LinkHint:
    is_playlist: bool  # link refers to a playlist
    has_video: bool  # link also names one specific video inside it


_NO_HINT = LinkHint(False, False)
_VIDEO_PATHS = ("/shorts/", "/live/", "/embed/")


def _is_youtube(host: str) -> bool:
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def link_hint(url: str) -> LinkHint:
    parts = urlparse(url.strip())
    host = (parts.hostname or "").lower()
    if not _is_youtube(host):
        return _NO_HINT

    query = parse_qs(parts.query)
    path = parts.path.rstrip("/")
    is_playlist = "list" in query or path == "/playlist"
    has_video = (
        "v" in query
        or (host == "youtu.be" and path != "")
        or path.startswith(_VIDEO_PATHS)
    )
    return LinkHint(is_playlist, has_video)
