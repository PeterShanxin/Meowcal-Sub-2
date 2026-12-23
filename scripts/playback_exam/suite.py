"""Run many sessions and summarize them per situation as distributions."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from scripts.playback_exam import runner, scenarios, score

# Seeds fixes are tuned on. The holdout seeds stay unseen until a fix is final.
TUNING_SEEDS = range(1, 101)
HOLDOUT_SEEDS = range(1_001, 1_101)
SMALL_KINDS = (
    "clean",
    "missed_reads",
    "pauses",
    "seek_forward",
    "next_episode",
    "target_offset",
)


@dataclass(frozen=True)
class Job:
    kind: str
    seed: int
    semantic: bool


def run_job(job: Job) -> dict:
    viewing = scenarios.build(job.kind, job.seed)
    record = runner.run(viewing, job.semantic)
    return score.score(viewing, record, job.semantic).as_dict()


def jobs(kinds: Iterable[str], seeds: Iterable[int], semantic: Iterable[bool]) -> list[Job]:
    return [Job(kind, seed, flag) for kind in kinds for seed in seeds for flag in semantic]


def run_all(planned: list[Job], workers: int = 1) -> list[dict]:
    if workers <= 1:
        return [run_job(job) for job in planned]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_job, planned, chunksize=4))


def small() -> list[dict]:
    """The everyday check: one session per situation, text matching only."""
    return run_all(jobs(SMALL_KINDS, [1], [False]))


def _percentiles(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p90": None, "max": None}
    ordered = sorted(values)

    def pick(share: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(share * len(ordered)))], 2)

    return {"p50": pick(0.5), "p90": pick(0.9), "max": round(ordered[-1], 2)}


def _per_minute(group: list[dict], *names: str) -> list[float]:
    return [
        sum(result["seconds"].get(name, 0.0) for name in names) * 60 / result["watched_s"]
        for result in group
    ]


def _shares(group: list[dict]) -> dict[str, float]:
    """Total wrong seconds by where the clock stood, across every run."""
    totals: dict[str, float] = {}
    for result in group:
        for cause, seconds in result["wrong_by_clock"].items():
            totals[cause] = totals.get(cause, 0.0) + seconds
    return {cause: round(seconds, 1) for cause, seconds in sorted(totals.items())}


def _summary(kind: str, semantic: bool, group: list[dict]) -> dict:
    recoveries = [value for result in group for value in result["recoveries_s"]]
    firsts = [result["first_right_s"] for result in group]
    return {
        "kind": kind,
        "semantic": semantic,
        "runs": len(group),
        "wrong_s_per_min": _percentiles(_per_minute(group, *score.SEEN_WRONG)),
        "extra_s_per_min": _percentiles(_per_minute(group, score.EXTRA)),
        "missing_s_per_min": _percentiles(_per_minute(group, score.MISSING, score.MISSING_ROW)),
        "machine_s_per_min": _percentiles(_per_minute(group, score.MACHINE)),
        "first_right_s": _percentiles([value for value in firsts if value is not None]),
        "never_right": sum(value is None for value in firsts),
        "recovery_s": _percentiles([value for value in recoveries if value is not None]),
        "unrecovered": sum(value is None for value in recoveries),
        "after_change_wrong_s": _percentiles(
            [value for result in group for value in result["after_change_wrong_s"]]
        ),
        "wrong_s_by_clock": _shares(group),
        "clock_wrong_s_per_min": _percentiles(
            [result["clock_wrong_s"] * 60 / result["watched_s"] for result in group]
        ),
    }


def summarize(results: list[dict]) -> list[dict]:
    groups: dict[tuple[str, bool], list[dict]] = {}
    for result in results:
        groups.setdefault((result["kind"], result["semantic"]), []).append(result)
    return [_summary(kind, semantic, group) for (kind, semantic), group in sorted(groups.items())]


def markdown(rows: list[dict]) -> str:
    """One line per situation; the JSON keeps the full distributions."""

    def cell(stats: dict) -> str:
        return "-" if stats["p50"] is None else f"{stats['p50']} / {stats['p90']}"

    header = (
        "| Situation | Matching | Runs | Wrong s/min | Should be empty s/min | Missing s/min "
        "| First right line s | Recovery after jump s | Clock wrong s/min |\n"
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
    )
    lines = [
        f"| {row['kind']} | {'text + stand-in' if row['semantic'] else 'text'} | {row['runs']} "
        f"| {cell(row['wrong_s_per_min'])} | {cell(row['extra_s_per_min'])} "
        f"| {cell(row['missing_s_per_min'])} | {cell(row['first_right_s'])} "
        f"| {cell(row['recovery_s'])} | {cell(row['clock_wrong_s_per_min'])} |"
        for row in sorted(rows, key=lambda row: -(row["wrong_s_per_min"]["p50"] or 0))
    ]
    return header + "\n".join(lines) + "\n"


def write(path: str, results: list[dict]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"results": results, "summary": summarize(results)}, handle, indent=1)
