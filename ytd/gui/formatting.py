"""Human-friendly formatting for progress numbers."""

from __future__ import annotations

from ytd.core.models import Progress, Stage


def format_speed(bps: float | None) -> str:
    if not bps:
        return ""
    for unit in ("B/s", "KB/s", "MB/s"):
        if bps < 1024:
            return f"{bps:.0f} {unit}" if unit == "B/s" else f"{bps:.1f} {unit}"
        bps /= 1024
    return f"{bps:.1f} GB/s"


def format_eta(seconds: int | None) -> str:
    if seconds is None:
        return ""
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m left"
    if minutes:
        return f"{minutes}m {secs:02d}s left"
    return f"{secs}s left"


def format_duration(seconds: int | None) -> str:
    """3:45 or 1:02:03 (empty when unknown)."""
    if not seconds:
        return ""
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_status(progress: Progress) -> str:
    if progress.stage is Stage.PROCESSING:
        return "Converting…"
    parts = [f"{progress.percent:.0f}%", format_speed(progress.speed_bps), format_eta(progress.eta_s)]
    return "  ·  ".join(p for p in parts if p)
