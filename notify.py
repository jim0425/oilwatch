# notify.py - Windows desktop notification (zero-setup default channel).
"""Thin wrapper so the rest of the app says notify(title, message) and doesn't care
how it's delivered. Uses plyer (cross-platform, ships a Windows toast backend). If
plyer is unavailable for any reason, it degrades to a no-op rather than crashing a
scheduled run.
"""
from __future__ import annotations


def notify(title: str, message: str) -> None:
    """Show a desktop notification. Best-effort; never raises."""
    try:
        from plyer import notification
        notification.notify(title=title, message=message,
                             app_name="OilWatch", timeout=15)
    except Exception:
        # Last-resort fallback: nothing to show (e.g. headless CI). Stay silent.
        pass
