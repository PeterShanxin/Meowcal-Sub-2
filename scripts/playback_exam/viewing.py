"""A viewer watching an invented episode, and what the screen reader sees.

Everything here is ground truth the app never receives: where the video is at
each wall-clock moment, which target cues belong on the plate, and where the
source file says the video is. The app only gets the noisy reads.
"""

from __future__ import annotations

import random
import zlib
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from itertools import accumulate

from rapidfuzz import fuzz

from meocosub2.models import SubtitleLine
from meocosub2.textnorm import format_subtitle_cue
from scripts.playback_exam.episode import Cue, Episode

# Characters OCR confuses Chinese glyphs with, chosen for shape, not meaning.
CONFUSABLE = "己已巳未末人入八大太天夫土士干千日曰目自白百田由甲申刀力"


@dataclass(frozen=True)
class OcrNoise:
    char_error: float = 0.02
    row_drop: float = 0.05
    blank: float = 0.03
    # Reads within this of a cue's first or last frame catch it half drawn.
    fade_ms: int = 120
    partial: float = 0.5
    latency_ms: tuple[int, int] = (90, 260)
    spike: float = 0.01
    spike_ms: tuple[int, int] = (800, 2_500)


@dataclass(frozen=True)
class Segment:
    """From `wall` on, the player shows `video` at `media` advancing at `rate`."""

    wall: float
    media: int
    rate: float = 1.0
    video: str = "main"


@dataclass(frozen=True)
class Frame:
    video: str
    media: int
    paused_since: float | None


@dataclass
class Player:
    segments: list[Segment]

    def segment_at(self, wall: float) -> tuple[Segment, Segment | None]:
        """The segment playing at `wall`, and the one before it."""
        index = max(0, bisect_right([segment.wall for segment in self.segments], wall) - 1)
        return self.segments[index], self.segments[index - 1] if index else None

    def at(self, wall: float) -> Frame:
        segment, _ = self.segment_at(wall)
        if segment.rate == 0:
            return Frame(segment.video, segment.media, segment.wall)
        media = segment.media + int((wall - segment.wall) * 1000 * segment.rate)
        return Frame(segment.video, media, None)

    @property
    def changes(self) -> list[tuple[float, str]]:
        """Moments a viewer would expect the app to catch up, with what happened."""
        found = []
        for previous, segment in zip(self.segments, self.segments[1:], strict=False):
            expected = previous.media + int((segment.wall - previous.wall) * 1000 * previous.rate)
            if segment.video != previous.video:
                found.append((segment.wall, "switch"))
            elif previous.rate != 0 and abs(segment.media - expected) > 2_000:
                found.append((segment.wall, "seek"))
        return found


@dataclass(frozen=True)
class Timed:
    start: int
    end: int
    text: str


@dataclass
class Viewing:
    """One simulated session: files handed to the app, and the truth behind them."""

    kind: str
    seed: int
    duration_s: float
    player: Player
    pictures: dict[str, list[Timed]]
    source_lines: list[SubtitleLine]
    target_lines: list[SubtitleLine]
    expected: list[Timed]
    # Video milliseconds to source-file milliseconds, for measuring the clock.
    ad_ms: int = 0
    noise: OcrNoise = field(default_factory=OcrNoise)
    semantic_confusion: float = 0.05
    # The picture rows each source line was cut from.
    source_events: list[tuple[int, ...]] = field(default_factory=list)
    _expected_index: _Intervals | None = field(default=None, repr=False, compare=False)
    _said_in_source: dict[int, list[str]] | None = field(default=None, repr=False, compare=False)
    _pictures_index: dict[str, _Intervals] = field(default_factory=dict, repr=False, compare=False)

    def expected_at(self, frame: Frame) -> str:
        return self._index().rows_at(frame.media) if frame.video == "main" else ""

    def acceptable(self, frame: Frame, tolerance_ms: int) -> set[str]:
        """What the plate may show here, allowing for boundary slop."""
        if frame.video != "main":
            return {""}
        index = self._index()
        low, high = frame.media - tolerance_ms, frame.media + tolerance_ms
        points = [low, frame.media, high, *index.edges_between(low, high)]
        return {index.rows_at(point) for point in points}

    def _picture_index(self, video: str) -> _Intervals:
        if video not in self._pictures_index:
            self._pictures_index[video] = _Intervals(self.pictures[video])
        return self._pictures_index[video]

    def _index(self) -> _Intervals:
        if self._expected_index is None:
            self._expected_index = _Intervals(self.expected)
        return self._expected_index

    def source_ms(self, frame: Frame) -> int | None:
        return frame.media - self.ad_ms if frame.video == "main" else None

    def on_screen_near(
        self, video: str, rows: frozenset[int], frame: Frame, tolerance_ms: int
    ) -> bool:
        """Whether every picture row a translation came from is shown near this moment."""
        if video != frame.video or not rows:
            return False
        near = self._picture_index(video).overlapping(
            frame.media - tolerance_ms, frame.media + tolerance_ms
        )
        return rows <= set(near)

    def translates_what_is_said(self, text: str, frame: Frame, tolerance_ms: int) -> bool:
        """Whether machine text resembles a line on screen near this moment.

        Only for text whose origin the translator did not record; the scorer
        prefers the recorded picture rows, which tell similar lines apart.
        """
        rows = [row for row in text.split("\n") if row]
        low, high = frame.media - tolerance_ms, frame.media + tolerance_ms
        if frame.video == "main" and self._said_in_source is None:
            self._said_in_source = {}
            for line, events in zip(self.source_lines, self.source_events, strict=False):
                for event in events:
                    self._said_in_source.setdefault(event, []).append(line.text.replace(" ", ""))
        shown = self._picture_index(frame.video)
        spoken = []
        for event in shown.overlapping(low, high):
            spoken.append(shown.cues[event].text)
            if frame.video == "main":
                spoken += self._said_in_source.get(event, [])
        # Every row must be dialogue near this moment: a stale second row is wrong.
        return bool(rows) and all(
            any(fuzz.ratio(row.replace(" ", ""), said) >= 60 for said in spoken) for row in rows
        )


class _Intervals:
    """Cues active at a moment, found without scanning the whole file."""

    def __init__(self, timed: list[Timed]) -> None:
        self.cues = sorted(timed, key=lambda cue: cue.start)
        self.starts = [cue.start for cue in self.cues]
        self.latest_ends = list(accumulate((cue.end for cue in self.cues), max))
        self.edges = sorted({edge for cue in self.cues for edge in (cue.start, cue.end)})

    def rows_at(self, media: int) -> str:
        stop = bisect_right(self.starts, media)
        first = bisect_right(self.latest_ends, media, 0, stop)
        return "\n".join(cue.text for cue in self.cues[first:stop] if cue.end > media)

    def overlapping(self, low: int, high: int) -> list[int]:
        """Positions of cues running at any moment in [low, high], in start order.

        Positions match the input order because the input is already sorted.
        """
        stop = bisect_right(self.starts, high)
        first = bisect_right(self.latest_ends, low, 0, stop)
        return [i for i in range(first, stop) if self.cues[i].end > low]

    def edges_between(self, low: int, high: int) -> list[int]:
        return self.edges[bisect_left(self.edges, low) : bisect_right(self.edges, high)]


def _lines(cues: tuple[Cue, ...], to_file, translated=None) -> list[SubtitleLine]:
    lines = []
    for cue in cues:
        start, end = to_file(cue.start), to_file(cue.end)
        if start is None or end is None:
            continue
        lines.append(
            SubtitleLine(len(lines), start, end, cue.text, translated(cue) if translated else "")
        )
    return lines


def pictures(episode: Episode, shift_ms: int = 0) -> list[Timed]:
    return [Timed(e.start + shift_ms, e.end + shift_ms, e.picture) for e in episode.events]


def files(
    episode: Episode,
    *,
    target_map=lambda ms: ms,
    bilingual: bool = False,
    ad_ms: int = 0,
) -> tuple[list[SubtitleLine], list[SubtitleLine], list[Timed]]:
    """The two files the app is given, and the target cues as the video should show them."""
    english = {event.id: event.english for event in episode.events}
    carried = (lambda cue: " ".join(english[i] for i in cue.events)) if bilingual else None
    source = _lines(episode.source, lambda ms: ms, carried)
    target = _lines(episode.target, target_map)
    # The truth is the whole episode, even where the supplied target file
    # leaves a scene out: the viewer still hears that dialogue.
    expected = [
        Timed(cue.start + ad_ms, cue.end + ad_ms, format_subtitle_cue(cue.text))
        for cue in episode.target
    ]
    return source, target, expected


def read(viewing: Viewing, frame: Frame) -> tuple[str, float, set[int]]:
    """OCR of the frame: text, damage share, and the picture rows it came from.

    Seeded by the frame, not by the capture count, so a paused frame reads the
    same way every time and two versions of the app see the same errors.
    """
    rng = random.Random(
        zlib.crc32(f"{viewing.seed}:{viewing.kind}:{frame.video}:{frame.media}".encode())
    )
    noise = viewing.noise
    rows = [
        (index, cue)
        for index, cue in enumerate(viewing.pictures[frame.video])
        if cue.start <= frame.media < cue.end
    ][-2:]
    if not rows or rng.random() < noise.blank:
        return "", 0.0, set()
    if len(rows) == 2 and rng.random() < noise.row_drop:
        rows = [rows[rng.randrange(2)]]
    texts, damage = [], 0.0
    for _, cue in rows:
        text = cue.text
        near = min(frame.media - cue.start, cue.end - frame.media)
        if near < noise.fade_ms and rng.random() < noise.partial:
            keep = max(1, int(len(text) * rng.uniform(0.4, 0.8)))
            text = text[:keep] if frame.media - cue.start < noise.fade_ms else text[-keep:]
            damage += 1 - keep / len(cue.text)
        chars = []
        for ch in text:
            if rng.random() < noise.char_error:
                damage += 1 / len(cue.text)
                chars.append(rng.choice(CONFUSABLE))
            else:
                chars.append(ch)
        texts.append("".join(chars))
    return "\n".join(texts), damage / len(rows), {index for index, _ in rows}


def latency_s(viewing: Viewing, wall: float) -> float:
    # Keyed by quarter second of wall time, for the same reason as `read`.
    bucket = int(wall * 4)
    rng = random.Random(zlib.crc32(f"latency:{viewing.seed}:{viewing.kind}:{bucket}".encode()))
    noise = viewing.noise
    low, high = noise.spike_ms if rng.random() < noise.spike else noise.latency_ms
    return rng.randint(low, high) / 1000


def with_noise(viewing: Viewing, **changes) -> Viewing:
    return replace(viewing, noise=replace(viewing.noise, **changes))
