"""The look of a line on the plate and the match status say the same thing."""

import asyncio
from unittest.mock import MagicMock

import pytest

import meocosub2.sync as sync
from meocosub2.config import AppConfig
from meocosub2.models import SubtitleLine
from meocosub2.sync import CandidateSession, DirectTranslationSession, run_session_loop
from tests.test_sync import make_candidate

LONG = ["Nobody told me the last ferry was cancelled", "Then we walk to the lighthouse and wait"]
SHORT = ["Come on in", "Over here", "Not today"]
LATER = ["Who left it open", "The cat did", "Of course"]
ELSEWHERE = [
    "The professor keeps his telescope in the attic",
    "Your violin lesson starts at a quarter past four",
    "I never ordered seventeen boxes of oranges",
    "This elevator only stops on odd floors",
    "Grandmother painted that fence twice last summer",
    "Somebody parked a tractor outside the library",
    "Her passport expired three weeks ago",
]


def in_file(lines: list[str], start_ms: int = 0) -> list[SubtitleLine]:
    return [
        SubtitleLine(0, start_ms + at * 1000, start_ms + at * 1000 + 900, text, f"file: {text}")
        for at, text in enumerate(lines)
    ]


EPISODE = in_file([*SHORT, *LONG]) + in_file(LATER, 600_000)
for index, line in enumerate(EPISODE):
    line.index = index


class Translator:
    async def translate(self, text: str) -> str:
        return f"AI: {text}"


async def open_translator() -> Translator:
    return Translator()


class Viewer:
    """Watches one screen after another and checks the plate against the status."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.config = AppConfig(capture_interval_ms=0, capture_region=[0, 0, 100, 20])
        self.reads: list[str] = []
        self.status = "matching"
        # Every line with each look it had, and every status, in the order they came.
        self.seen: list[str] = []
        monkeypatch.setattr(sync, "ocr_image", self._ocr)
        monkeypatch.setattr(sync, "capture_region", lambda _region: MagicMock())

    async def _ocr(self, *_args, **_options) -> str:
        await asyncio.sleep(0.01)
        if not self.reads:
            raise asyncio.CancelledError
        return self.reads.pop(0)

    async def _show(self, text: str, look: str) -> None:
        self.plate = text, look
        if text:
            assert (look == "matched") == (self.status == "matched"), (self.plate, self.status)
            self.seen.append(f"{look}: {text}")

    async def _report(self, state: str) -> None:
        self.status = state
        self.seen.append(state)

    async def _after_each_capture(self, _event: dict[str, object]) -> None:
        text, look = self.plate
        assert not text or (look == "matched") == (self.status == "matched")

    async def watch(self, session: sync.Session, screen: list[str]) -> list[str]:
        self.reads = [text for text in screen for _ in range(3)]
        self.status, self.plate, self.seen = "matching", ("", "matched"), []
        with pytest.raises(asyncio.CancelledError):
            await run_session_loop(
                session,
                self.config,
                self._show,
                debug_broadcast=self._after_each_capture,
                match_report=self._report,
            )
        return self.seen

    def session(self) -> CandidateSession:
        return CandidateSession([make_candidate("a", EPISODE)], self.config, open_translator)


async def test_a_short_line_changes_its_look_with_the_status(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    seen = await viewer.watch(viewer.session(), SHORT[:2])
    assert seen[0] == f"translated: file: {SHORT[0]}"
    assert seen[1:3] == ["matched", f"matched: file: {SHORT[1]}"]


async def test_a_telling_line_is_drawn_as_the_files_from_the_start(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    seen = await viewer.watch(viewer.session(), LONG[:1])
    assert seen == ["matched", f"matched: file: {LONG[0]}"]


async def test_the_line_on_the_plate_changes_when_a_better_read_settles_it(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    seen = await viewer.watch(viewer.session(), [LONG[0].removeprefix("Nobody told me "), LONG[0]])
    line = f"file: {LONG[0]}"
    assert seen == [f"translated: {line}", "matched", f"matched: {line}"]


async def test_a_seek_takes_the_look_and_the_status_away_together(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    seen = await viewer.watch(viewer.session(), [*LONG, *LATER])
    assert [entry for entry in seen if ":" not in entry] == ["matched", "matching", "matched"]
    lost = seen.index("matching")
    assert f"translated: AI: {LATER[0]}" in seen[lost:]
    assert seen[-1].startswith("matched: file: ")


async def test_another_episode_and_a_new_start_keep_them_together(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    seen = await viewer.watch(viewer.session(), [*SHORT, *ELSEWHERE])
    assert "matched" in seen
    seen = await viewer.watch(viewer.session(), ELSEWHERE)
    assert [entry for entry in seen if ":" not in entry] == ["unmatched"]
    seen = await viewer.watch(viewer.session(), SHORT)
    assert seen[0].startswith("translated: ") and "matched" in seen


async def test_a_target_file_alone_keeps_them_together(monkeypatch) -> None:
    viewer = Viewer(monkeypatch)
    target = [
        SubtitleLine(index, index * 200, index * 200 + 190, f"AI: {text}", f"AI: {text}")
        for index, text in enumerate([*SHORT, *LONG])
    ]
    session = DirectTranslationSession(target, viewer.config, open_translator)
    seen = await viewer.watch(session, [*SHORT, *LONG])
    assert seen[0].startswith("translated: ") and "matched" in seen
