"""What a running session can truthfully say about its subtitle file."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from types import MappingProxyType
from typing import Literal

from rapidfuzz import fuzz

# "translating" is a session with no file to follow at all.
MatchState = Literal["matching", "matched", "unmatched", "translating"]
MatchReport = Callable[[MatchState], Awaitable[None]]

# A common line can fit the wrong episode word for word. A second, different
# line in step with it is what shows that the file belongs to this video. A line
# that is telling on its own does not wait for the second one.
AGREEING_LINES = 2
# How much a line has to say for that. Measured on Friends and on 40 Chinese
# series, reading one episode against the file of another: shorter stock lines
# agree by chance, and lines from this length on add almost nothing to what two
# lines get wrong.
TELLING_LENGTH = 18
# A Chinese character says about as much as this many letters.
HAN_LENGTH = 3
# How close the read has to be to the whole line.
TELLING_SCORE = 88.0
# Following is lost for a line or two at every seek and credits sequence. This
# many lines without it is no longer passing.
UNMATCHED_LINES = 6


def is_telling(read: str, line: str) -> bool:
    """Whether one read of this line is enough to know the file by.

    The matcher forgives a read that holds only part of a line, or more than all
    of it. That finds the place in the right file, and stock words in any file.
    """
    length = sum(HAN_LENGTH if "\u4e00" <= ch <= "\u9fff" else ch.isalnum() for ch in line)
    return length >= TELLING_LENGTH and fuzz.ratio(read, line) >= TELLING_SCORE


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
        self,
        anchored: bool,
        detail: Mapping[str, object] = MappingProxyType({}),
        new_line: bool = False,
        model_line: bool = False,
    ) -> None:
        state = self._next(anchored, detail, new_line, model_line)
        if state != self.state:
            self.state = state
            if self._report is not None:
                await self._report(state)

    def _next(
        self, anchored: bool, detail: Mapping[str, object], new_line: bool, model_line: bool
    ) -> MatchState:
        if anchored:
            # The clock names a line on every read; only a match carries a score.
            if "matchScore" in detail:
                self._agreeing.add(detail["matchIdx"])
            known = bool(detail.get("telling")) or len(self._agreeing) >= self._lines_needed
            if not known and self.state != "matched":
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
