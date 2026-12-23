"""What a running session can truthfully say about its subtitle file."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal

# "translating" is a session with no file to follow at all.
MatchState = Literal["matching", "matched", "unmatched", "translating"]
MatchReport = Callable[[MatchState], Awaitable[None]]

# A common line can fit the wrong episode word for word. A second, different
# line in step with it is what shows that the file belongs to this video.
AGREEING_LINES = 2
# Following is lost for a line or two at every seek and credits sequence. This
# many lines without it is no longer passing.
UNMATCHED_LINES = 6


class MatchStatus:
    """Turns what each capture found into the few changes a viewer should hear about.

    ``lines_needed`` is zero for a session whose clock already waits for several
    agreeing lines before it anchors.
    """

    def __init__(self, report: MatchReport | None, lines_needed: int = AGREEING_LINES) -> None:
        self.state: MatchState = "matching"
        self._report = report
        self._lines_needed = lines_needed
        self._agreeing: set[object] = set()
        self._missed = 0
        self._model_lines_shown = False

    async def observe(
        self, anchored: bool, detail: dict[str, object], new_line: bool, model_line: bool
    ) -> None:
        state = self._next(anchored, detail, new_line, model_line)
        if state != self.state:
            self.state = state
            if self._report is not None:
                await self._report(state)

    def _next(
        self, anchored: bool, detail: dict[str, object], new_line: bool, model_line: bool
    ) -> MatchState:
        if anchored:
            # The clock names a line on every read; only a match carries a score.
            if "matchScore" in detail:
                self._agreeing.add(detail["matchIdx"])
            if len(self._agreeing) < self._lines_needed and self.state != "matched":
                return self.state
            self._missed, self._model_lines_shown = 0, False
            return "matched"
        self._agreeing.clear()
        self._missed += new_line
        self._model_lines_shown |= model_line
        if self.state == "unmatched" or (
            self._missed >= UNMATCHED_LINES and self._model_lines_shown
        ):
            return "unmatched"
        return "matching"
