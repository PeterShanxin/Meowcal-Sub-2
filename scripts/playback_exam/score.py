"""Score a session the way a viewer experiences it.

The plate is sampled every 10 ms against the target cues the video was showing
at that moment. A plate that matches what belonged on screen within the
boundary tolerance counts as right; everything else is classified by what the
viewer saw instead.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field

from scripts.playback_exam.runner import CLOCK_SAMPLE_S, MACHINE_MARK, Record, machine_key
from scripts.playback_exam.viewing import Viewing

SAMPLE_MS = 10
# Cue boundaries within this of the truth are timing slop, not a wrong line.
TOLERANCE_MS = 300
# How long after a seek or switch wrong lines count as part of catching up.
RECOVERY_WINDOW_S = 20.0
# The clock is wrong, not merely late, when it is this far from the video.
CLOCK_WRONG_MS = 1_000

RIGHT = "right"
WRONG = "wrong"  # another line's translation
EXTRA = "extra"  # text where the plate should be empty
EXTRA_ROW = "extra_row"  # the right line plus one that does not belong
MISSING = "missing"  # empty where a line belongs
MISSING_ROW = "missing_row"  # one of two lines
MACHINE = "machine"  # a stand-in translation of the dialogue on screen
SEEN_WRONG = (WRONG, EXTRA, EXTRA_ROW)


@dataclass
class Score:
    kind: str
    seed: int
    semantic: bool
    seconds: dict[str, float] = field(default_factory=dict)
    first_right_s: float | None = None
    recoveries_s: list[float | None] = field(default_factory=list)
    after_change_wrong_s: list[float] = field(default_factory=list)
    clock_wrong_s: float = 0.0
    wrong_by_clock: dict[str, float] = field(default_factory=dict)
    clock_error_ms: list[int] = field(default_factory=list)
    watched_s: float = 0.0

    @property
    def wrong_s(self) -> float:
        return sum(self.seconds.get(name, 0.0) for name in SEEN_WRONG)

    def as_dict(self) -> dict:
        errors = sorted(abs(error) for error in self.clock_error_ms)
        return {
            "kind": self.kind,
            "seed": self.seed,
            "semantic": self.semantic,
            "watched_s": self.watched_s,
            "wrong_s": round(self.wrong_s, 2),
            "seconds": {name: round(value, 2) for name, value in sorted(self.seconds.items())},
            "first_right_s": self.first_right_s,
            "recoveries_s": self.recoveries_s,
            "after_change_wrong_s": self.after_change_wrong_s,
            "clock_wrong_s": round(self.clock_wrong_s, 2),
            "wrong_by_clock": {k: round(v, 2) for k, v in sorted(self.wrong_by_clock.items())},
            "clock_p50_ms": errors[len(errors) // 2] if errors else None,
        }


def _rows(text: str) -> Counter[str]:
    # Two overlapping cues can carry the same text; both rows count.
    return Counter(row for row in text.split("\n") if row)


def _fewer(part: Counter[str], whole: Counter[str]) -> bool:
    return bool(whole) and part != whole and all(whole[row] >= n for row, n in part.items())


def classify(
    shown: str,
    viewing: Viewing,
    frame,
    tolerance_ms: int = TOLERANCE_MS,
    translated_from: dict[str, set[tuple[str, frozenset[int]]]] | None = None,
) -> str:
    allowed = viewing.acceptable(frame, tolerance_ms)
    if shown in allowed:
        return RIGHT
    expected = viewing.expected_at(frame)
    if shown.startswith(MACHINE_MARK):
        said = shown.removeprefix(MACHINE_MARK)
        origins = (translated_from or {}).get(machine_key(said))
        if origins:
            # The stand-in knows which dialogue its input came from, so a stale
            # line that merely resembles the current one is still wrong.
            near = any(
                viewing.on_screen_near(video, rows, frame, tolerance_ms) for video, rows in origins
            )
        else:
            near = viewing.translates_what_is_said(said, frame, tolerance_ms)
        if near:
            return MACHINE
        return WRONG if any(allowed) else EXTRA
    if not shown:
        return MISSING if expected else RIGHT
    if not any(allowed):
        return EXTRA
    shown_rows = _rows(shown)
    if any(_fewer(shown_rows, _rows(text)) for text in allowed):
        return MISSING_ROW
    if any(_fewer(_rows(text), shown_rows) for text in allowed):
        return EXTRA_ROW
    return WRONG


def clock_state(viewing: Viewing, frame, anchored: bool, predicted: int | None) -> str:
    """Whether the app's clock was the reason, for attributing wrong seconds."""
    truth = viewing.source_ms(frame)
    if not anchored or predicted is None:
        return "unanchored"
    if truth is None:
        return "clock_wrong_video"
    error = predicted - truth
    if error < -TOLERANCE_MS:
        return "clock_late"
    return "clock_early" if error > TOLERANCE_MS else "clock_on_time"


def score(viewing: Viewing, record: Record, semantic: bool) -> Score:
    result = Score(viewing.kind, viewing.seed, semantic, watched_s=viewing.duration_s)
    start = viewing.player.segments[0].wall
    times = [at for at, _ in record.broadcasts]
    clock_times = [at for at, _, _ in record.clock]
    # Each window waits for its first line before it starts counting.
    windows = [(start, "start"), *viewing.player.changes]
    due: list[float | None] = [None] * len(windows)
    recovered: list[float | None] = [None] * len(windows)
    after_wrong = [0.0] * len(windows)
    step = SAMPLE_MS / 1000
    for sample in range(int(viewing.duration_s * 1000 / SAMPLE_MS)):
        wall = start + sample * step
        index = bisect_right(times, wall) - 1
        shown = record.broadcasts[index][1] if index >= 0 else ""
        frame = viewing.player.at(wall)
        verdict = classify(shown, viewing, frame, translated_from=record.translated_from)
        result.seconds[verdict] = result.seconds.get(verdict, 0.0) + step
        if verdict in SEEN_WRONG:
            _, anchored, predicted = record.clock[max(0, bisect_right(clock_times, wall) - 1)]
            cause = clock_state(viewing, frame, anchored, predicted)
            result.wrong_by_clock[cause] = result.wrong_by_clock.get(cause, 0.0) + step
        has_line = bool(viewing.expected_at(frame))
        for position, (opened, _) in enumerate(windows):
            following = windows[position + 1][0] if position + 1 < len(windows) else None
            if wall < opened or (following is not None and wall >= following):
                continue
            if position and wall < opened + RECOVERY_WINDOW_S and verdict in SEEN_WRONG:
                after_wrong[position] += step
            # After a switch nothing belongs on the plate: recovery is clearing it.
            switch = windows[position][1] == "switch"
            if (has_line or switch) and due[position] is None:
                due[position] = wall
            if due[position] is None or recovered[position] is not None:
                continue
            if (switch and verdict in (RIGHT, MACHINE)) or (shown and verdict == RIGHT):
                recovered[position] = round(wall - due[position], 2)
    result.first_right_s = recovered[0]
    result.recoveries_s = recovered[1:]
    result.after_change_wrong_s = [round(value, 2) for value in after_wrong[1:]]
    for at, anchored, predicted in record.clock:
        frame = viewing.player.at(at)
        truth = viewing.source_ms(frame)
        if not anchored or predicted is None:
            continue
        if truth is None:
            result.clock_wrong_s += CLOCK_SAMPLE_S
            continue
        error = predicted - truth
        result.clock_error_ms.append(error)
        if abs(error) > CLOCK_WRONG_MS:
            result.clock_wrong_s += CLOCK_SAMPLE_S
    return result
