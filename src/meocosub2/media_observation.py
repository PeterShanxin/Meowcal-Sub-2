"""Decide whether a published media session is the video in the captured window."""

from __future__ import annotations

import re
from dataclasses import dataclass

STOPPED, PLAYING, PAUSED = 3, 4, 5
SEPARATORS = "-–—|_·•/()[]【】「」《》"
# Edge writes "Title and 2 more pages - Profile - Edge" in the interface language.
EDGE_TAB_COUNT = re.compile(r" [^\W\d_][^-\d]*\d+[^-\d]* - ")
ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200e\u200f"))


@dataclass(frozen=True)
class MediaSession:
    app_id: str
    title: str
    status: int
    # A browser reports zero while an unpaused video waits for data.
    rate: float | None = None


@dataclass(frozen=True)
class WindowIdentity:
    app_id: str
    caption: str


def _plain(text: str) -> str:
    return " ".join(text.translate(ZERO_WIDTH).split()).casefold()


def _names_window(title: str, window: WindowIdentity) -> bool:
    """The whole media title must stand as its own part of the window caption.

    A browser publishes one session for all its tabs, so a song called "Home"
    playing elsewhere must not pass for a page called "Homeward".
    """
    title, caption = _plain(title), _plain(window.caption)
    start = caption.find(title) if title else -1
    while start >= 0:
        before, after = caption[:start].rstrip(), caption[start + len(title) :]
        opens = not before or before[-1] in SEPARATORS
        closes = not after.strip() or after.lstrip()[0] in SEPARATORS
        if window.app_id.startswith("MSEdge") and start == 0:
            closes = closes or EDGE_TAB_COUNT.match(after) is not None
        if opens and closes:
            return True
        start = caption.find(title, start + 1)
    return False


def _same_app(session: MediaSession, window: WindowIdentity) -> bool:
    # Browsers append the profile to the window's identity but not the session's.
    return bool(session.app_id) and f"{window.app_id}.".startswith(f"{session.app_id}.")


def _is_playing(session: MediaSession) -> bool | None:
    if session.status in (STOPPED, PAUSED):
        return False
    if session.status == PLAYING and (session.rate is None or session.rate > 0):
        return True
    return None


def window_playing(window: WindowIdentity, sessions: list[MediaSession]) -> bool | None:
    """True or False only when the player of this window says so; otherwise None."""
    reports = {
        _is_playing(session)
        for session in sessions
        if _same_app(session, window) and _names_window(session.title, window)
    }
    return reports.pop() if len(reports) == 1 else None
