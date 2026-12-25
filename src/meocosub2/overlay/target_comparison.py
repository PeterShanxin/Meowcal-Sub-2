"""How the chosen target file compares with the others for the same episode.

Target files differ by more than an order of magnitude in how much of the source
they answer, and every cue they do not answer is one the local model writes
instead of a translator. The viewer's choice is never overridden: the comparison
is reported and they decide what to do.
"""

from __future__ import annotations

import asyncio
import heapq
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path

from meocosub2.models import SubtitleLine, TargetAlignment
from meocosub2.subtitle_sources import AggregatedSubtitleResult
from meocosub2.subtitles import alignment_report, load_subtitle_file

logger = logging.getLogger(__name__)
# How many target files the viewer did not choose are weighed against the source.
# Each is tens of kilobytes; the point is a comparison, not a survey.
TARGET_ALIGNMENT_SAMPLE = 3
# As many as the studio marks as recommended.
RECOMMENDED_TARGETS = 3
# Whatever is weighed inside this budget is reported; the rest is not mentioned.
TARGET_ALIGNMENT_BUDGET_S = 15.0
# Downloads left with a metered provider below which none are spent on advice.
# A session costs a source file and a target file, so this keeps back enough for
# the viewer to start one after the comparison decides against running.
DOWNLOADS_KEPT_FOR_WATCHING = 2


def advice_is_worth_a_download(remaining: int | None) -> bool:
    """Whether weighing a rival is worth what the download may cost.

    OpenSubtitles meters downloads by the day. Weighing a rival is advice about a
    session the viewer can already run, so it must never be what uses up an
    allowance they need in order to watch something. The provider's own count of
    what is left decides; `None` is a provider that has reported no count.

    A file already in the cache costs no allowance, but saying which ones those
    are means knowing how each provider names them, so this does not try - the
    reserve is what a cache miss is measured against.
    """
    return remaining is None or remaining > DOWNLOADS_KEPT_FOR_WATCHING


def likely_choices(
    candidates: Iterable[AggregatedSubtitleResult],
) -> list[AggregatedSubtitleResult]:
    """The files the studio lists first and marks as recommended (`byRank` in mappers.ts)."""
    return heapq.nsmallest(
        RECOMMENDED_TARGETS,
        candidates,
        key=lambda entry: (-entry.match_score, entry.provider_rank, -entry.download_count),
    )


def weigh(
    entry: AggregatedSubtitleResult,
    source_lines: list[SubtitleLine],
    target_lines: list[SubtitleLine],
    carried: list[str],
    *,
    chosen: bool = False,
) -> TargetAlignment:
    report = alignment_report(source_lines, target_lines, carried)
    return TargetAlignment(
        result_id=entry.result_id,
        file_name=entry.file_name,
        unpaired_cues=report.unpaired_cues,
        unpaired_ms=report.unpaired_ms,
        chosen=chosen,
    )


async def weigh_rivals(
    chosen: TargetAlignment,
    rivals: Iterable[AggregatedSubtitleResult],
    download: Callable[[AggregatedSubtitleResult], Awaitable[Path]],
    source_lines: list[SubtitleLine],
    carried: list[str],
) -> list[TargetAlignment]:
    """The chosen file among its rivals, best first.

    One at a time, because `rivals` may stop offering a metered provider's files
    once a download has shown how little of the day's allowance is left.
    """
    weighed = [chosen]
    deadline = time.monotonic() + TARGET_ALIGNMENT_BUDGET_S
    for entry in rivals:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            path = await asyncio.wait_for(download(entry), remaining)
            weighed.append(weigh(entry, source_lines, load_subtitle_file(path), carried))
        except Exception as error:
            # Deliberately without a traceback: a subtitle that fails to parse
            # can carry the offending line into one, and this log records
            # whatever the viewer is watching.
            logger.debug(
                "Could not weigh target candidate %s: %s", entry.result_id, type(error).__name__
            )
    weighed.sort(key=lambda item: (item.unpaired_ms, item.unpaired_cues))
    return weighed
