"""Command line for the playback exam. See docs/PLAYBACK_EXAM.md."""

from __future__ import annotations

import argparse
import os
import sys
from bisect import bisect_right

from scripts.playback_exam import runner, scenarios, score, suite


def _seeds(text: str) -> list[int]:
    if text == "tuning":
        return list(suite.TUNING_SEEDS)
    if text == "holdout":
        return list(suite.HOLDOUT_SEEDS)
    low, _, high = text.partition(":")
    return list(range(int(low), int(high or low) + 1))


def trace(kind: str, seed: int, semantic: bool, shortest_s: float = 0.25) -> None:
    """Print every stretch the plate was not right, with the clock beside it."""
    viewing = scenarios.build(kind, seed)
    record = runner.run(viewing, semantic)
    start = viewing.player.segments[0].wall
    shown_at = [at for at, _ in record.broadcasts]
    clock_at = [at for at, _, _ in record.clock]
    stretches, current = [], None
    for sample in range(int(viewing.duration_s * 1000 / score.SAMPLE_MS) + 1):
        wall = start + sample * score.SAMPLE_MS / 1000
        index = bisect_right(shown_at, wall) - 1
        shown = record.broadcasts[index][1] if index >= 0 else ""
        frame = viewing.player.at(wall)
        verdict = score.classify(shown, viewing, frame, translated_from=record.translated_from)
        key = None if verdict == score.RIGHT else (verdict, shown, viewing.expected_at(frame))
        if current is None or key != current[0]:
            if current is not None and current[0] is not None:
                stretches.append((*current, wall))
            current = (key, wall)
    if current is not None and current[0] is not None:
        # A plate still wrong when the session ends is a stretch too.
        stretches.append((*current, wall))
    for (verdict, shown, expected), began, ended in stretches:
        if ended - began < shortest_s:
            continue
        frame = viewing.player.at(began)
        _, anchored, predicted = record.clock[max(0, bisect_right(clock_at, began) - 1)]
        truth = viewing.source_ms(frame)
        error = predicted - truth if anchored and predicted is not None and truth else None
        print(
            f"{began - start:7.2f}-{ended - start:7.2f} {verdict:11} media={frame.media} "
            f"clock_error={error} shown={shown[:32]!r} expected={expected[:32]!r}"
        )
    print(score.score(viewing, record, semantic).as_dict())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.playback_exam", description=__doc__)
    parser.add_argument("--small", action="store_true", help="the everyday one-minute check")
    parser.add_argument("--kinds", default="all", help="comma-separated situations, or all")
    parser.add_argument("--seeds", default="1", help="N, N:M, tuning or holdout")
    parser.add_argument("--matching", choices=["text", "semantic", "both"], default="both")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--out", default="", help="write results and summary as JSON")
    parser.add_argument("--trace", nargs=2, metavar=("KIND", "SEED"))
    arguments = parser.parse_args(argv)
    semantic = {"text": [False], "semantic": [True], "both": [False, True]}[arguments.matching]
    if arguments.trace:
        kind, seed = arguments.trace
        trace(kind, int(seed), semantic[-1])
        return 0
    kinds = list(scenarios.KINDS) if arguments.kinds == "all" else arguments.kinds.split(",")
    if arguments.small:
        results = suite.small()
    else:
        results = suite.run_all(
            suite.jobs(kinds, _seeds(arguments.seeds), semantic), arguments.jobs
        )
    if arguments.out:
        suite.write(arguments.out, results)
    sys.stdout.write(suite.markdown(suite.summarize(results)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
