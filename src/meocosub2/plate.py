"""What the subtitle plate shows, and whether it shows it as the file's line."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from meocosub2.match_status import MatchStatus
from meocosub2.resolution import MATCHED, TRANSLATED


class Plate:
    """Draws a line of the file as one only while the viewer is told of the match.

    A line can come from the file before the match is certain. It is drawn at
    once, in the look of a translated line, and changes its look with the status.
    """

    def __init__(
        self, broadcast: Callable[[str, str], Awaitable[None]], status: MatchStatus
    ) -> None:
        self._broadcast = broadcast
        self._status = status
        self._text = ""
        self._source = self._look = MATCHED

    async def draw(self, text: str, source: str) -> None:
        self._source = source
        look = source if not text or self._status.state == "matched" else TRANSLATED
        if (text, look) != (self._text, self._look):
            self._text, self._look = text, look
            await self._broadcast(text, look)

    async def follow_status(self) -> None:
        await self.draw(self._text, self._source)
