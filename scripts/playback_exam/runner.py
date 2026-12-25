"""Run the app's own capture loop against a simulated viewing in virtual time.

`sync.run_session_loop`, `CandidateSession`, the gate, the matcher, the clock and
the presentation track run unmodified. Only the edges are replaced: the screen
capture and OCR read the simulated picture, playback evidence comes from an
idealized observer, and the translation and embedding engines are stand-ins.
Time is virtual, so a four-minute session takes about a second and repeats
exactly.
"""

from __future__ import annotations

import asyncio
import random
import selectors
import zlib
from contextlib import ExitStack
from dataclasses import dataclass, field
from unittest.mock import patch

from meocosub2 import runtime_diagnostics, subtitle_gate, sync, target_follower, timeline
from meocosub2.config import AppConfig
from meocosub2.models import SourceSubtitleCandidate, SubtitlePair
from meocosub2.playback_state import PlaybackState
from meocosub2.semantic import SemanticHit
from scripts.playback_exam.viewing import Frame, Viewing, latency_s, read

# The plate lag measured on real players covers latency this exam does not
# simulate, so the exam draws the clock as it stands.
EXAM_DISPLAY_LEAD_MS = 0
# Matches PLAYBACK_EVIDENCE.md: two seconds of reliable stillness confirm a pause.
FREEZE_CONFIRM_S = 2.0
MACHINE_MARK = "〔机〕"


def machine_key(text: str) -> str:
    """Machine text without spaces, which display formatting may remove."""
    return text.replace(" ", "").replace("\u3000", "")


CLOCK_SAMPLE_S = 0.1


class _Clock:
    def __init__(self, start: float) -> None:
        self.now = start


class _VirtualSelector(selectors.SelectSelector):
    """Polls real file descriptors without waiting; waiting advances the clock."""

    def __init__(self, clock: _Clock) -> None:
        super().__init__()
        self._clock = clock

    def select(self, timeout=None):
        ready = super().select(0)
        if ready:
            return ready
        if timeout is None:
            raise RuntimeError("Simulated session stalled with nothing scheduled")
        self._clock.now += timeout
        return []


class VirtualLoop(asyncio.SelectorEventLoop):
    def __init__(self, start: float) -> None:
        self.clock = _Clock(start)
        super().__init__(_VirtualSelector(self.clock))

    def time(self) -> float:
        return self.clock.now


@dataclass
class Record:
    """What the viewer saw, and where the app's clock stood, over the session."""

    broadcasts: list[tuple[float, str]] = field(default_factory=list)
    clock: list[tuple[float, bool, int | None]] = field(default_factory=list)
    reads: int = 0
    # Machine text -> (video, picture rows) of each input it translated.
    translated_from: dict[str, set[tuple[str, frozenset[int]]]] = field(default_factory=dict)


class _Capture:
    """Playback evidence a reliable motion and sound observer would report."""

    confidence = 1.0

    def __init__(self, viewing: Viewing, loop: VirtualLoop) -> None:
        self._viewing = viewing
        self._loop = loop
        self.state_since: float | None = None

    async def capture(self, grab, region, at) -> tuple[Frame, PlaybackState]:
        frame = self._viewing.player.at(self._loop.time())
        if frame.paused_since is None:
            # A resume is dated to the moment the video moved again.
            segment, previous = self._viewing.player.segment_at(self._loop.time())
            resumed = previous is not None and previous.rate == 0
            self.state_since = segment.wall if resumed else None
            return frame, PlaybackState.ADVANCING
        self.state_since = frame.paused_since
        confirmed = self._loop.time() - frame.paused_since >= FREEZE_CONFIRM_S
        return frame, PlaybackState.STOPPED if confirmed else PlaybackState.UNCERTAIN

    def observe_text(self, text, at, captured):
        return captured


class StandInSemantic:
    """Ranks the line a read came from, with seeded scores and seeded mistakes.

    The real index needs an embedding model the exam cannot run. This one knows
    which picture rows each read came from, so its results describe how the
    session uses semantic evidence, not how good the model is.
    """

    def __init__(self, viewing: Viewing, reads: dict[str, tuple[str, set[int], float]]) -> None:
        self._viewing = viewing
        self._reads = reads
        self._lines: list[str] = []

    @property
    def ready(self) -> bool:
        return bool(self._lines)

    async def build(self, texts) -> None:
        await asyncio.sleep(1.3)
        self._lines = list(texts)

    async def best(self, text: str, indices=None) -> SemanticHit | None:
        await asyncio.sleep(0.015)
        candidates = list(range(len(self._lines)) if indices is None else indices)
        known = self._reads.get(text)
        if not candidates or known is None:
            return None
        video, rows, damage = known
        rng = random.Random(zlib.crc32(f"{self._viewing.seed}:{text}".encode()))
        true = [
            index
            for index in candidates
            if video == "main" and rows & set(self._viewing.source_events[index])
        ]
        if not true:
            return SemanticHit(rng.choice(candidates), rng.uniform(0.40, 0.60))
        if rng.random() < self._viewing.semantic_confusion:
            return SemanticHit(rng.choice(candidates), rng.uniform(0.66, 0.80))
        # Identical lines embed identically, and the real index returns the
        # first of a tie, so a repeated reply cannot be placed by meaning.
        line = self._lines[rng.choice(true)]
        first = min(index for index in candidates if self._lines[index] == line)
        return SemanticHit(first, max(0.3, rng.uniform(0.62, 0.93) - damage * 0.4))


class StandInTranslator:
    """Echoes its input after a delay, noting which dialogue the input came from."""

    def __init__(self, provenance, record: Record) -> None:
        self._provenance = provenance
        self._record = record

    async def translate(self, text: str) -> str:
        origins = self._record.translated_from.setdefault(machine_key(text), set())
        origins.update(self._provenance(text))
        await asyncio.sleep(0.8)
        return MACHINE_MARK + text

    async def translate_from_file(self, text: str, pairs) -> str:
        return await self.translate(text)


async def _session(viewing: Viewing, loop: VirtualLoop, semantic: bool) -> Record:
    record = Record()
    reads: dict[str, tuple[str, set[int], float]] = {}
    capture = _Capture(viewing, loop)

    async def ocr(image: Frame, *args, **kwargs) -> str:
        record.reads += 1
        text, damage, rows = read(viewing, image)
        await asyncio.sleep(latency_s(viewing, loop.time()))
        if text:
            reads[text] = image.video, rows, damage
        return text

    async def broadcast(text: str, source: str) -> None:
        record.broadcasts.append((loop.time(), text))

    from_source: dict[str, set[tuple[str, frozenset[int]]]] = {}
    for line, events in zip(viewing.source_lines, viewing.source_events, strict=False):
        from_source.setdefault(line.text, set()).add(("main", frozenset(events)))

    def provenance(text: str) -> set[tuple[str, frozenset[int]]]:
        if text in reads:
            video, rows, _ = reads[text]
            return {(video, frozenset(rows))}
        return from_source.get(text, set())

    async def translator():
        return StandInTranslator(provenance, record)

    async def index():
        return StandInSemantic(viewing, reads)

    candidate = SourceSubtitleCandidate(
        "exam",
        "exam.srt",
        "exam",
        "zh",
        "exam",
        SubtitlePair(viewing.source_lines, viewing.target_lines),
    )
    config = AppConfig(sync_bias_ms=0, target_language="en")
    session = sync.CandidateSession([candidate], config, translator, index if semantic else None)

    async def sample_clock() -> None:
        while True:
            state = session._timeline
            record.clock.append((loop.time(), state.anchored, state.predicted_ms(loop.time())))
            await asyncio.sleep(CLOCK_SAMPLE_S)

    with (
        patch.object(sync, "ocr_image", ocr),
        patch.object(sync, "PlaybackCapture", lambda _: capture),
    ):
        tasks = [
            asyncio.ensure_future(sync.run_session_loop(session, config, broadcast)),
            asyncio.ensure_future(sample_clock()),
        ]
        await asyncio.sleep(viewing.duration_s)
        if tasks[0].done():
            tasks[0].result()
            raise RuntimeError("The capture loop ended before the session did")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return record


def run(viewing: Viewing, semantic: bool = False) -> Record:
    loop = VirtualLoop(viewing.player.segments[0].wall)
    failures: list[str] = []
    with ExitStack() as stack:
        # A failed iteration is logged and skipped by the loop; here it must
        # fail the run, or a broken stand-in would score as missed lines.
        stack.enter_context(patch.object(runtime_diagnostics, "failed", failures.append))
        # The OCR stand-in ignores the language, and looking it up starts Core.
        stack.enter_context(patch.object(AppConfig, "ocr_source", "zh-Hans"))
        for module in (sync, timeline, target_follower, subtitle_gate, runtime_diagnostics):
            stack.enter_context(patch.object(module, "monotonic", loop.time))
        stack.enter_context(patch.object(sync, "DISPLAY_LEAD_MS", EXAM_DISPLAY_LEAD_MS))
        stack.enter_context(patch.object(sync, "capture_region", lambda region: None))
        try:
            record = loop.run_until_complete(_session(viewing, loop, semantic))
        finally:
            loop.close()
    if failures:
        raise RuntimeError(f"The session reported failures: {sorted(set(failures))}")
    return record
