"""What the viewer is told about the subtitle file while a session runs."""

import asyncio
from unittest.mock import MagicMock

import pytest

import meocosub2.sync as sync
from meocosub2.config import AppConfig
from meocosub2.match_status import UNMATCHED_LINES, MatchStatus
from meocosub2.models import SubtitleLine
from meocosub2.sync import CandidateSession, run_session_loop
from tests.test_sync import make_candidate

FILE = [
    "We should have left the harbour before the storm came in",
    "Nobody told me the last ferry was cancelled",
    "Then we walk to the lighthouse and wait there",
    "What are you doing?",
]
ELSEWHERE = [
    "The professor keeps his telescope in the attic",
    "Your violin lesson starts at a quarter past four",
    "I never ordered seventeen boxes of oranges",
    "This elevator only stops on odd floors",
    "Grandmother painted that fence twice last summer",
    "Somebody parked a tractor outside the library",
    "Her passport expired three weeks ago",
]


class Reads:
    """Feeds one session the captures a test describes and keeps what it reports."""

    def __init__(self, lines_needed: int = 2) -> None:
        self.reports: list[str] = []
        self.status = MatchStatus(self._report, lines_needed)

    async def _report(self, state: str) -> None:
        self.reports.append(state)

    async def matched(self, line: int) -> None:
        await self.status.observe(True, {"matchIdx": line, "matchScore": 97.0}, True, False)

    async def told(self, line: int) -> None:
        detail = {"matchIdx": line, "matchScore": 97.0, "telling": True}
        await self.status.observe(True, detail, True, False)

    async def followed(self, line: int) -> None:
        await self.status.observe(True, {"matchIdx": line}, True, False)

    async def missed(self, times: int, model_line: bool = True) -> None:
        for _ in range(times):
            await self.status.observe(False, {}, True, model_line)


async def test_one_matching_line_is_not_a_match() -> None:
    reads = Reads()
    await reads.matched(4)
    await reads.matched(4)
    await reads.followed(5)
    assert reads.reports == []
    await reads.matched(6)
    assert reads.reports == ["matched"]


async def test_a_telling_line_is_a_match_at_once() -> None:
    reads = Reads()
    await reads.told(4)
    assert reads.reports == ["matched"]


async def test_a_clock_that_waited_for_agreement_is_a_match_at_once() -> None:
    reads = Reads(lines_needed=0)
    await reads.status.observe(True, {}, True, False)
    assert reads.reports == ["matched"]


async def test_losing_the_place_briefly_is_never_called_unmatched() -> None:
    reads = Reads()
    await reads.matched(1)
    await reads.matched(2)
    await reads.missed(UNMATCHED_LINES - 1)
    await reads.matched(9)
    await reads.matched(10)
    assert reads.reports == ["matched", "matching", "matched"]


async def test_a_file_that_does_not_fit_is_reported_until_it_does() -> None:
    reads = Reads()
    await reads.missed(UNMATCHED_LINES)
    await reads.matched(3)
    await reads.missed(UNMATCHED_LINES)
    assert reads.reports == ["unmatched"]
    await reads.matched(7)
    await reads.matched(8)
    assert reads.reports == ["unmatched", "matched"]


async def test_ai_is_not_mentioned_while_no_ai_line_has_been_shown() -> None:
    reads = Reads()
    await reads.missed(UNMATCHED_LINES * 2, model_line=False)
    assert reads.reports == []


@pytest.mark.parametrize(
    ("screen", "expected"),
    [(FILE, ["matched"]), (ELSEWHERE, ["unmatched"]), ([FILE[3], *ELSEWHERE], [])],
    ids=["the right file", "the wrong file", "the wrong file with a stock line in common"],
)
async def test_a_session_reports_whether_its_file_fits(monkeypatch, screen, expected) -> None:
    config = AppConfig(capture_interval_ms=0, capture_region=[0, 0, 100, 20])
    lines = [
        SubtitleLine(index, index * 3000, index * 3000 + 2500, text, f"translated {index}")
        for index, text in enumerate(FILE)
    ]

    class Translator:
        async def translate(self, text: str) -> str:
            return f"AI: {text}"

    async def translator() -> Translator:
        return Translator()

    # Each line stays up long enough for its translation to arrive.
    reads = [line for line in screen for _ in range(3)]

    async def ocr(*_args, **_options) -> str:
        await asyncio.sleep(0.01)
        if not reads:
            raise asyncio.CancelledError
        return reads.pop(0)

    reports: list[str] = []

    async def report(state: str) -> None:
        reports.append(state)

    async def broadcast(_text: str, _source: str) -> None:
        return None

    monkeypatch.setattr(sync, "ocr_image", ocr)
    monkeypatch.setattr(sync, "capture_region", lambda _region: MagicMock())
    session = CandidateSession([make_candidate("a", lines)], config, translator)
    with pytest.raises(asyncio.CancelledError):
        await run_session_loop(session, config, broadcast, match_report=report)
    assert [state for state in reports if state != "matching"] == expected


async def test_the_match_is_reported_with_the_first_line_of_the_file(monkeypatch) -> None:
    config = AppConfig(capture_interval_ms=0, capture_region=[0, 0, 100, 20])
    lines = [SubtitleLine(0, 0, 2500, FILE[0], "translated")]
    reads = [FILE[0]] * 3
    seen: list[str] = []

    async def ocr(*_args, **_options) -> str:
        await asyncio.sleep(0.01)
        if not reads:
            raise asyncio.CancelledError
        return reads.pop()

    async def report(state: str) -> None:
        seen.append(state)

    async def broadcast(text: str, source: str) -> None:
        seen.append(f"{source}: {text}")

    monkeypatch.setattr(sync, "ocr_image", ocr)
    monkeypatch.setattr(sync, "capture_region", lambda _region: MagicMock())
    session = CandidateSession([make_candidate("a", lines)], config, MagicMock())
    with pytest.raises(asyncio.CancelledError):
        await run_session_loop(session, config, broadcast, match_report=report)
    assert seen == ["matched: translated", "matched"]
