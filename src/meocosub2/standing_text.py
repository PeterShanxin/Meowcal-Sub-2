"""Text that stands in the capture area without being dialogue.

A watermark or a sign beside the subtitles is read together with a line, or
alone between two lines, and would be translated in every gap. Standing still
does not prove it: a paused subtitle does that too. The evidence is that
different lines came and went beside the text while it stayed, and none was read
in its place. A line of dialogue fails that, because the next one is drawn over
the same spot.

Text is left out only after it has been passed on once, so nothing goes
untranslated altogether.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from rapidfuzz.distance import LCSseq

from meocosub2.native_ocr import OcrLine

# Lines shorter than this share of the tallest one beside them are not the caption.
CAPTION_HEIGHT_SHARE = 0.6
# How long text has to be read without a change. A single line of dialogue rarely stays this long.
STANDS_AFTER_S = 8.0
# Tall text has left after this many reads without it. Fewer can be the reader missing it.
LEFT_AFTER_MISSES = 3
# Small text is hard to read over a picture, so it is remembered longer.
FORGET_AFTER_S = 90.0
# A one-letter change can make a different word. Only accept lookalike glyphs.
LOOKALIKES = ("o0", "il1", "t7", "mn", "vy", "vw")


def _normalized(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())


def _alike(left: str, right: str) -> bool:
    """Whether at least half of the longer text survives in the other."""
    longest = max(len(left), len(right))
    return longest > 0 and 2 * LCSseq.similarity(left, right) >= longest


def _shared_area(left: OcrLine, right: OcrLine) -> float:
    across = min(left.x + left.width, right.x + right.width) - max(left.x, right.x)
    down = min(left.y + left.height, right.y + right.height) - max(left.y, right.y)
    return max(0, across) * max(0, down)


def _overlap(left: OcrLine, right: OcrLine) -> bool:
    """Whether the boxes share more than touching edges."""
    smaller = min(left.width * left.height, right.width * right.height)
    return _shared_area(left, right) >= 0.25 * smaller


def _same_place(left: OcrLine, right: OcrLine) -> bool:
    """Every edge within a line height, which absorbs a glyph read or missed."""
    slack = max(left.height, right.height)
    return (
        abs(left.x - right.x) <= slack
        and abs(left.x + left.width - right.x - right.width) <= slack
        and abs(left.y - right.y) <= slack
    )


def caption_lines(lines: Iterable[OcrLine]) -> list[OcrLine]:
    """The lines tall enough to belong to the caption."""
    kept = list(lines)
    tallest = max((line.height for line in kept), default=0.0)
    return [line for line in kept if line.height >= CAPTION_HEIGHT_SHARE * tallest]


@dataclass(eq=False)
class _Place:
    """One text in one spot, and what happened beside it."""

    key: str
    line: OcrLine
    seen_at: float
    sightings: int = 0
    unseen: int = 0
    misses: int = 0
    steady_s: float = 0.0
    small: bool = False
    # Different lines confirmed beside this one.
    beside: list[tuple[str, OcrLine]] = field(default_factory=list)
    # One spot beside this text has held two different lines.
    outlasted: bool = False
    # Two agreeing reads in a row passed this text on, so it was translated once.
    passed: bool = False
    offered: bool = False
    standing: bool = False

    def is_read_as(self, key: str, line: OcrLine, confirmed: bool) -> bool:
        if not _same_place(self.line, line):
            return False
        # A single reading can be much noisier than a repeated one.
        tolerant = not confirmed and (self.small or self.standing)
        return key == self.key or (tolerant and _alike(key, self.key))

    def logo_misread(self, key: str) -> bool:
        """One letter of a standing logo read as another glyph or split in two."""
        text = self.line.text
        if not (self.standing and text.isascii() and text.isalpha() and text.isupper()):
            return False
        extra = len(key) - len(self.key)
        if len(self.key) < 6 or not key.isascii() or extra not in (0, 1):
            return False
        for i, letter in enumerate(self.key):
            if key[i] == letter:
                continue
            if key[i + 1 + extra :] != self.key[i + 1 :]:
                return False
            if extra:
                # A split (W read as VV) replaces the letter. An insertion leaves it intact.
                return key[i + 1] != letter
            return any(letter in group and key[i] in group for group in LOOKALIKES)
        return False

    def covers_caption(self, line: OcrLine) -> bool:
        return any(_overlap(line, spot) for _, spot in self.beside) and bool(_normalized(line.text))

    def weigh(self, key: str, line: OcrLine) -> None:
        """Take in a line confirmed beside this text."""
        self.small |= self.line.height < CAPTION_HEIGHT_SHARE * line.height
        if self.outlasted or any(key == other for other, _ in self.beside):
            return
        self.outlasted = any(
            _overlap(spot, line) and not _alike(other, key) for other, spot in self.beside
        )
        self.beside.append((key, line))

    def proven(self) -> bool:
        return (
            self.outlasted
            and self.offered
            and self.sightings >= self.unseen
            and self.steady_s >= STANDS_AFTER_S
        )


class StandingText:
    """Leaves standing text out of the lines read from one capture area."""

    def __init__(self) -> None:
        self._region: tuple[int, ...] | None = None
        self._forget()

    def _forget(self) -> None:
        self._places: list[_Place] = []
        self._previous: list[tuple[str, OcrLine]] = []
        self._previous_at = 0.0

    def follow(self, region: tuple[int, ...]) -> None:
        """Start again when the viewer selects another area."""
        if region != self._region:
            self._region = region
            self._forget()

    def remaining(self, lines: list[OcrLine], at: float, *, drop_small: bool) -> list[OcrLine]:
        """The lines of one read without the text known to stand beside the dialogue.

        `drop_small` also applies `caption_lines`, for a reader whose boxes give the text size.
        """
        if any(line.width == 0 or line.height == 0 for line in lines):
            return lines  # Windows could not say where a line was.
        read = [
            (_normalized(part.text), part) for line in lines for part in self._parts(line, lines)
        ]
        confirmed = [
            any(key == other and _same_place(line, spot) for other, spot in self._previous)
            for key, line in read
        ]
        settled = [entry for entry, sure in zip(read, confirmed, strict=True) if sure]
        places = [
            self._sight(key, line, sure, at)
            for (key, line), sure in zip(read, confirmed, strict=True)
        ]
        self._places = [
            place for place in self._places if self._remains(place, place in places, settled, at)
        ]
        # Begin with a change beside the text. In the middle of a cue the same dialogue would
        # turn into a shorter line and be translated again.
        for place in places:
            beside = {key for key, line in read if not _same_place(line, place.line)}
            before = {key for key, line in self._previous if not _same_place(line, place.line)}
            place.standing |= beside != before and place.proven()

        kept = [
            (line, place)
            for (_, line), place in zip(read, places, strict=True)
            if not place.standing
        ]
        if drop_small:
            tall = caption_lines(line for line, _ in kept)
            kept = [entry for entry in kept if entry[0] in tall]
        for place in self._places:
            now = any(place is other for _, other in kept)
            place.offered |= now and place.passed
            place.passed = now
        self._previous, self._previous_at = read, at
        return [line for line, _ in kept]

    def _parts(self, line: OcrLine, lines: list[OcrLine]) -> list[OcrLine]:
        """Recognize a standing logo before repeated reads can establish a new spelling."""
        words = line.text.split()
        for place in self._places:
            mark = place.line
            if len(words) == 1:
                # One edge can move by a whole glyph. Require most of both boxes to agree.
                larger = max(line.width * line.height, mark.width * mark.height)
                if (
                    _shared_area(line, mark) >= 2 * larger / 3
                    and place.logo_misread(_normalized(line.text))
                    and any(
                        not _overlap(other, mark) and place.covers_caption(other) for other in lines
                    )
                ):
                    return [mark]
                continue
            if not _overlap(line, mark) or _same_place(line, mark):
                continue
            end, right = line.x + line.width, mark.x + mark.width
            # Left-aligned dialogue can start with the same word for many cues.
            first = place.standing and abs(line.x - mark.x) <= mark.height and end > right
            last = abs(end - right) <= mark.height and line.x < mark.x
            if not (first or last):
                continue
            for cut in range(1, len(words)):
                label = words[:cut] if first else words[cut:]
                key = _normalized("".join(label))
                if key == place.key:
                    part = replace(mark, text=" ".join(label))
                elif len(label) == 1 and place.logo_misread(key):
                    part = mark
                else:
                    continue
                if first:
                    rest = replace(line, text=" ".join(words[cut:]), x=right, width=end - right)
                else:
                    rest = replace(line, text=" ".join(words[:cut]), width=mark.x - line.x)
                if (first or key != place.key) and not place.covers_caption(rest):
                    continue
                return [part, rest] if first else [rest, part]
        return [line]

    def _sight(self, key: str, line: OcrLine, confirmed: bool, at: float) -> _Place:
        for place in self._places:
            if place.is_read_as(key, line, confirmed):
                if confirmed:
                    place.steady_s += at - self._previous_at
                place.seen_at = at
                place.sightings += 1
                place.misses = 0
                return place
        place = _Place(key, line, at, sightings=1)
        self._places.append(place)
        return place

    def _remains(
        self, place: _Place, seen: bool, settled: list[tuple[str, OcrLine]], at: float
    ) -> bool:
        for key, line in settled:
            if _overlap(place.line, line):
                # A box spanning both areas cannot prove that the logo itself changed.
                if place.standing and place.covers_caption(line):
                    continue
                # Other words in this spot show that it was dialogue after all. Similar ones
                # can be a misread that lasted, so they do not.
                if not _alike(key, place.key) and place.key not in key:
                    return False
            else:
                place.weigh(key, line)
        if seen:
            return True
        place.unseen += 1
        place.misses += 1
        if place.small:
            return at - place.seen_at <= FORGET_AFTER_S
        return place.misses < LEFT_AFTER_MISSES
