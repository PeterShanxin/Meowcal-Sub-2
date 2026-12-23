"""Decide whether a published media session is the video in the captured window."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MediaSession:
    app_id: str
    title: str
    status: int
    rate: float | None = None
