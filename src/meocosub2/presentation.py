"""Target subtitle presentation on a source subtitle clock."""

from __future__ import annotations

import re
import statistics
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import accumulate
from typing import Literal

from meocosub2.models import SubtitleLine
from meocosub2.textnorm import format_subtitle_cue


@dataclass(frozen=True)
class PresentationCue:
    index: int
    start_ms: int
    end_ms: int
    kind: Literal["target", "human", "model"]


@dataclass(frozen=True)
class PresentationFrame:
    text: str
    cues: tuple[PresentationCue, ...]


@dataclass(frozen=True)
class _Anchor:
    source_position: int
    target_position: int
    offset_twice_ms: int


_ANCHOR_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
# The measured shared human cues had a 190 ms P90 residual. Keep automatic
# calibration inside that agreement band rather than trusting isolated phrases.
_MAX_ANCHOR_P90_RESIDUAL_MS = 200
# Without shared text, the files' cue edges can still show the offset: two files
# timed against the same dialogue start and end lines at the same moments.
# Edges count as the same within the band the text calibration accepts.
_RHYTHM_TOLERANCE_MS = _MAX_ANCHOR_P90_RESIDUAL_MS
_RHYTHM_SEARCH_MS = 15_000
_RHYTHM_BIN_MS = 100
_RHYTHM_MIN_CUES = 20
# Half the target's edges must line up, at an offset no other offset rivals.
_RHYTHM_MIN_SHARE = 0.5
_RHYTHM_MIN_LEAD = 2.0
_RHYTHM_DISTINCT_MS = 1_000
_RHYTHM_PROBES_MS = (-3_000, -1_500, 1_500, 3_000)
_RHYTHM_SAME_CLOCK = 0.95
# Cost stays bounded on long films: an even sample of target cues, each edge
# voting with its nearest source edges inside the search span.
_RHYTHM_SAMPLED_CUES = 200
_RHYTHM_NEIGHBOURS = 64
_RHYTHM_PEAKS = 3


class _CueIntervals:
    """Limit a time lookup to cues that could still be active at that position."""

    def __init__(self, lines: Iterable[SubtitleLine]) -> None:
        self.lines = sorted(lines, key=lambda line: line.start_ms)
        self.starts = [line.start_ms for line in self.lines]
        self.latest_ends = list(accumulate((line.end_ms for line in self.lines), max))

    def active_at(self, ms: int) -> list[SubtitleLine]:
        stop = bisect_right(self.starts, ms)
        # A long cue can outlive its shorter neighbours. Skip only prefixes
        # whose latest end has already passed, including the half-open end.
        start = bisect_right(self.latest_ends, ms, 0, stop)
        return [self.lines[i] for i in range(start, stop) if self.lines[i].end_ms > ms]


class PresentationTrack:
    """Answers source-clock positions from a separate target subtitle track."""

    def __init__(self, source_lines: list[SubtitleLine], target_lines: list[SubtitleLine]) -> None:
        self.source_lines = source_lines
        self.target_lines = target_lines
        anchors = _ordered_unique_anchors(source_lines, target_lines)
        self.anchor_count = len(anchors)
        calibrated_offset = _corroborated_offset_ms(anchors)
        # Shared text that disagrees with itself is evidence against one offset.
        if calibrated_offset is None and source_lines and self.anchor_count < 2:
            calibrated_offset = _rhythm_offset_ms(source_lines, target_lines)
        self.offset_corroborated = calibrated_offset is not None
        self.offset_ms = calibrated_offset if calibrated_offset is not None else 0

        target_entries = tuple(
            (line, position, line.start_ms - self.offset_ms, line.end_ms - self.offset_ms)
            for position, line in enumerate(target_lines)
        )
        self._overlapping_targets = _overlapping_entries(source_lines, target_entries)
        self._targets = _CueIntervals(target_lines)
        self._fallbacks = _CueIntervals(
            source for source in source_lines if not self._overlapping_targets[id(source)]
        )
        self._boundaries = sorted(
            {boundary for _, _, start, end in target_entries for boundary in (start, end)}
            | {ms for line in self._fallbacks.lines for ms in (line.start_ms, line.end_ms)}
        )

    def has_answer(self, line: SubtitleLine) -> bool:
        """Check coverage without rendering the overlapping target dialogue."""
        targets = self._overlapping_targets.get(id(line))
        if not targets:
            return bool(line.translated)
        if len(targets) == 1:
            return bool(targets[0][0].text.strip())
        return bool(self.answer(line))

    def answer(self, line: SubtitleLine) -> str:
        """Return target text overlapping this source cue, else its own translation."""
        targets = self._overlapping_targets.get(id(line), ())
        return (
            _join_target_text(entry[0] for entry in _ordered_targets(targets))
            if targets
            else line.translated
        )

    def resolve_at(self, source_ms: int) -> PresentationFrame:
        lines = self._targets.active_at(source_ms + self.offset_ms)
        if lines:
            return PresentationFrame(
                text=_join_target_text(lines),
                cues=tuple(
                    _cue(line, "model" if line.translation_source == "model" else "target")
                    for line in lines
                ),
            )

        lines = [line for line in self._fallbacks.active_at(source_ms) if line.translated]
        return PresentationFrame(
            text="\n".join(format_subtitle_cue(line.translated) for line in lines),
            cues=tuple(_cue(line, _fallback_kind(line)) for line in lines),
        )

    def next_change_ms(self, source_ms: int) -> int | None:
        index = bisect_right(self._boundaries, source_ms)
        return self._boundaries[index] if index < len(self._boundaries) else None


def _ordered_unique_anchors(
    source_lines: list[SubtitleLine], target_lines: list[SubtitleLine]
) -> list[_Anchor]:
    source_by_text: dict[str, list[tuple[int, SubtitleLine]]] = {}
    target_by_text: dict[str, list[tuple[int, SubtitleLine]]] = {}
    for position, line in enumerate(source_lines):
        normalized = _anchor_text(line.translated)
        if normalized and line.translation_source != "model":
            source_by_text.setdefault(normalized, []).append((position, line))
    for position, line in enumerate(target_lines):
        normalized = _anchor_text(line.text)
        if normalized:
            target_by_text.setdefault(normalized, []).append((position, line))

    anchors = [
        _Anchor(
            source_position=source_position,
            target_position=target_position,
            offset_twice_ms=(target.start_ms + target.end_ms) - (source.start_ms + source.end_ms),
        )
        for text, source_matches in source_by_text.items()
        if len(source_matches) == 1 and len(target_by_text.get(text, ())) == 1
        for (source_position, source), (target_position, target) in [
            (source_matches[0], target_by_text[text][0])
        ]
    ]
    return _longest_ordered_chain(sorted(anchors, key=lambda anchor: anchor.source_position))


def _corroborated_offset_ms(anchors: list[_Anchor]) -> int | None:
    if len(anchors) < 2:
        return None
    offset_twice_ms = statistics.median(anchor.offset_twice_ms for anchor in anchors)
    residuals = sorted(abs(anchor.offset_twice_ms - offset_twice_ms) for anchor in anchors)
    p90_residual_twice_ms = residuals[(len(residuals) * 9 - 1) // 10]
    if p90_residual_twice_ms > _MAX_ANCHOR_P90_RESIDUAL_MS * 2:
        return None
    return int(round(offset_twice_ms / 2))


def _rhythm_offset_ms(
    source_lines: list[SubtitleLine], target_lines: list[SubtitleLine]
) -> int | None:
    """The constant offset at which most target cue edges meet a source cue edge.

    Each pair of nearby edges votes for the offset between them. The busiest
    offsets are refined to the median gap of the edges they line up, and the
    best one is kept only if it lines up half the sampled edges and at least
    twice as many as any clearly different offset. A rate difference or an
    unrelated timing spreads the votes, and then the files stay on one clock.
    """
    if min(len(source_lines), len(target_lines)) < _RHYTHM_MIN_CUES:
        return None
    source = sorted({int(ms) for line in source_lines for ms in (line.start_ms, line.end_ms)})
    sampled = target_lines[:: max(1, len(target_lines) // _RHYTHM_SAMPLED_CUES)]
    target = [int(ms) for line in sampled for ms in (line.start_ms, line.end_ms)]
    votes: Counter[int] = Counter()
    for edge in target:
        middle = bisect_left(source, edge)
        low = max(bisect_left(source, edge - _RHYTHM_SEARCH_MS), middle - _RHYTHM_NEIGHBOURS // 2)
        high = min(bisect_right(source, edge + _RHYTHM_SEARCH_MS), middle + _RHYTHM_NEIGHBOURS // 2)
        for other in source[low:high]:
            votes[(edge - other) // _RHYTHM_BIN_MS] += 1
    found = sorted(
        (
            _edge_support(source, target, bin_ * _RHYTHM_BIN_MS + _RHYTHM_BIN_MS // 2)
            for bin_ in _distinct_peaks(votes)
        ),
        reverse=True,
    )
    if not found:
        return None
    support, offset = found[0]
    # Dense or regular timing lines up nearly as well anywhere. Probing clearly
    # different offsets, not only the busiest ones, keeps that from passing.
    probes = [_lined_up(source, target, offset + step) for step in _RHYTHM_PROBES_MS]
    if abs(offset) > _RHYTHM_DISTINCT_MS:
        # Part of the pair may still share one clock.
        probes.append(_lined_up(source, target, 0))
    rivals = [count for count, other in found[1:] if abs(other - offset) > _RHYTHM_DISTINCT_MS]
    rival = max(probes + rivals)
    if support < _RHYTHM_MIN_SHARE * len(target) or support < _RHYTHM_MIN_LEAD * rival:
        return None
    # Files on one clock land a few ms off zero; that is noise, not an offset.
    return 0 if _lined_up(source, target, 0) >= _RHYTHM_SAME_CLOCK * support else offset


def _distinct_peaks(votes: Counter[int]) -> list[int]:
    """The busiest vote bins, at most one per stretch of clearly different offsets."""
    ranked = sorted(votes, key=lambda bin_: -(votes[bin_ - 1] + votes[bin_] + votes[bin_ + 1]))
    peaks: list[int] = []
    for bin_ in ranked:
        if all(abs(bin_ - peak) * _RHYTHM_BIN_MS > _RHYTHM_DISTINCT_MS for peak in peaks):
            peaks.append(bin_)
            if len(peaks) == _RHYTHM_PEAKS:
                break
    return peaks


def _edge_support(source: list[int], target: list[int], offset: int) -> tuple[int, int]:
    """How many target edges meet a source edge near `offset`, and the refined offset."""
    gaps = []
    for edge in target:
        shifted = edge - offset
        index = bisect_left(source, shifted)
        nearest = min(
            (source[i] for i in (index - 1, index) if 0 <= i < len(source)),
            key=lambda other: abs(other - shifted),
        )
        if abs(nearest - shifted) <= _RHYTHM_TOLERANCE_MS:
            gaps.append(edge - nearest)
    if not gaps:
        return 0, offset
    refined = int(statistics.median(gaps))
    return _lined_up(source, target, refined), refined


def _lined_up(source: list[int], target: list[int], offset: int) -> int:
    return sum(1 for edge in target if _nearest_gap(source, edge - offset) <= _RHYTHM_TOLERANCE_MS)


def _nearest_gap(source: list[int], ms: int) -> int:
    index = bisect_left(source, ms)
    return min(abs(source[i] - ms) for i in (index - 1, index) if 0 <= i < len(source))


def _longest_ordered_chain(anchors: list[_Anchor]) -> list[_Anchor]:
    """The first longest chain whose target positions rise with source order.

    Each anchor extends the longest earlier chain it can follow, preferring the
    one ending at the smallest target position. `tails[n]` holds the anchor that
    ends a chain of length n + 1 at the smallest target position seen so far,
    which is exactly that preferred predecessor, so a binary search finds it.
    """
    tails: list[int] = []
    tail_positions: list[int] = []
    previous: list[int | None] = []
    end: int | None = None
    for index, anchor in enumerate(anchors):
        length = bisect_left(tail_positions, anchor.target_position)
        previous.append(tails[length - 1] if length else None)
        if length == len(tails):
            tails.append(index)
            tail_positions.append(anchor.target_position)
            end = index
        else:
            tails[length] = index
            tail_positions[length] = anchor.target_position
    chain: list[_Anchor] = []
    while end is not None:
        chain.append(anchors[end])
        end = previous[end]
    chain.reverse()
    return chain


def _anchor_text(text: str) -> str:
    return " ".join(_ANCHOR_WORDS.findall(text.casefold()))


def _overlapping_entries(
    source_lines: list[SubtitleLine], entries: tuple[tuple[SubtitleLine, int, int, int], ...]
) -> dict[int, tuple[tuple[SubtitleLine, int, int, int], ...]]:
    """Each source cue's overlapping target entries, in target order.

    Sweep both tracks' boundaries, visiting each overlapping pair once. Ends
    precede starts at the same time to preserve half-open intervals. A long
    target cue therefore costs only its actual overlaps, not repeated scans
    across every shorter cue it outlives.
    """
    events = [
        event
        for index, source in enumerate(source_lines)
        for event in ((source.start_ms, 1, False, index), (source.end_ms, 0, False, index))
    ]
    events.extend(
        event
        for index, entry in enumerate(entries)
        for event in ((entry[2], 1, True, index), (entry[3], 0, True, index))
    )
    active_sources: set[int] = set()
    active_targets: set[int] = set()
    matches: list[list[int]] = [[] for _ in source_lines]
    for _, starting, target, index in sorted(events):
        active = active_targets if target else active_sources
        if not starting:
            active.remove(index)
        else:
            if target:
                for source_index in active_sources:
                    matches[source_index].append(index)
            else:
                matches[index].extend(active_targets)
            active.add(index)
    return {
        id(source): tuple(entries[index] for index in sorted(matches[position]))
        for position, source in enumerate(source_lines)
    }


def _join_target_text(lines: Iterable[SubtitleLine]) -> str:
    return "\n".join(format_subtitle_cue(line.text) for line in lines)


def _ordered_targets(
    entries: Iterable[tuple[SubtitleLine, int, int, int]],
) -> list[tuple[SubtitleLine, int, int, int]]:
    return sorted(entries, key=lambda entry: (entry[0].start_ms, entry[1]))


def _fallback_kind(line: SubtitleLine) -> Literal["human", "model"]:
    return "model" if line.translation_source == "model" else "human"


def _cue(line: SubtitleLine, kind: Literal["target", "human", "model"]) -> PresentationCue:
    return PresentationCue(index=line.index, start_ms=line.start_ms, end_ms=line.end_ms, kind=kind)
