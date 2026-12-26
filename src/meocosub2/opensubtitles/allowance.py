"""The day's download allowance, as OpenSubtitles last reported it."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class DownloadAllowance:
    """What is left of the day's downloads, shared by downloads that overlap.

    Every download counts against the allowance and reports what is left. Ask
    for one download at a time, under ``asking``: answers that overlap can
    arrive in either order, and an older one would then hide a download that is
    already spent. The file itself needs no such order.
    """

    # None until a download has asked. A cached file never asks.
    remaining: int | None = None
    asking: asyncio.Lock = field(default_factory=asyncio.Lock)
