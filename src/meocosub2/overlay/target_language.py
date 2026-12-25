"""The same session in another target language."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal
from uuid import uuid4

from meocosub2.bilingual import is_written_in, split_bilingual
from meocosub2.languages import expand_search_languages, is_target, subtitle_code
from meocosub2.models import (
    PreparedRuntime,
    PreparedSession,
    SourceSubtitleCandidate,
    SubtitleCheck,
    SubtitleLine,
)
from meocosub2.overlay.title_identity import result_belongs_to_match
from meocosub2.subtitle_sources import (
    AggregatedSubtitleResult,
    AggregatedTitleMatch,
    SubtitleSearchAggregator,
)
from meocosub2.subtitles import align_subtitles, load_subtitle_file

logger = logging.getLogger(__name__)

# Stands where a target file id would, for the translation a bilingual source
# already carries. It names no downloadable file, so it never reaches a provider.
SOURCE_OWN_TRANSLATION = "__source__"
# The viewer is watching the old language meanwhile. AI translation is ready
# sooner than a provider this slow.
SEARCH_BUDGET_S = 15.0
DOWNLOAD_BUDGET_S = 10.0

SessionMode = Literal["subtitle_pair", "auto_candidates", "ocr_fallback"]


@dataclass
class Target:
    """A subtitle file in the new language."""

    entry: AggregatedSubtitleResult
    path: Path
    lines: list[SubtitleLine]
    checks: list[SubtitleCheck] = field(default_factory=list)


@dataclass
class Changed:
    session: PreparedSession
    runtime: PreparedRuntime


def target_mode(mode: SessionMode, has_file: bool, own_translation: bool = False) -> str:
    """Where a session's translations come from, for the studio to report."""
    if mode == "auto_candidates":
        return "auto_subtitle_file" if has_file else "auto_live_translation"
    if mode == "ocr_fallback":
        return "target_subtitle_match" if has_file else "direct_translation"
    if own_translation:
        return "source_own_translation"
    return "subtitle_file" if has_file else "local_translation"


def check_target(language: str, source_language: str) -> None:
    if not is_target(language):
        raise ValueError("AI cannot translate into this language.")
    if language == subtitle_code(source_language):
        raise ValueError("The subtitles on screen are already in this language.")


async def search_title(
    aggregator: SubtitleSearchAggregator, match: AggregatedTitleMatch, language: str
) -> list[AggregatedSubtitleResult]:
    """Files for this title in `language`, listed under the match they belong to."""
    query = match.parent_title or match.title
    if match.season is not None and match.episode is not None:
        query = f"{query} S{match.season:02d}E{match.episode:02d}"
    elif match.year:
        query = f"{query} {match.year}"
    try:
        async with asyncio.timeout(SEARCH_BUDGET_S):
            found = await aggregator.search_catalog(
                query, expand_search_languages(language, language)
            )
    except Exception as error:
        logger.warning("Searching the new language failed (%s)", type(error).__name__)
        return []
    return [
        replace(result, match_id=match.id)
        for result in found.results
        if result_belongs_to_match(result, match)
    ]


def list_found(
    listed: list[AggregatedSubtitleResult], found: list[AggregatedSubtitleResult]
) -> None:
    """Add the files that are not listed yet. Another search can score the same file differently."""
    known = {(result.result_id, result.match_id) for result in listed}
    listed.extend(item for item in found if (item.result_id, item.match_id) not in known)


async def fetch_target(
    entry: AggregatedSubtitleResult | None, language: str, aggregator: SubtitleSearchAggregator
) -> Target | None:
    # The lists offer both Chinese scripts together. Here nobody sees which one it is.
    if entry is None or subtitle_code(entry.language) != language:
        return None
    checks: list[SubtitleCheck] = []
    try:
        path = await asyncio.wait_for(aggregator.download(entry), DOWNLOAD_BUDGET_S)
        return Target(entry, path, load_subtitle_file(path, checks=checks), checks)
    except Exception as error:
        # Without a traceback: a file that fails to parse can carry the offending
        # line into one.
        logger.warning("Opening the new language failed (%s)", type(error).__name__)
        return None


def in_language(
    session: PreparedSession, runtime: PreparedRuntime, language: str, target: Target | None
) -> Changed:
    """The session with the same source lines and their answers in `language`."""
    target_lines = target.lines if target else []
    candidates = [
        replace(
            candidate,
            pair=align_subtitles(
                _source_lines(candidate, session.source_language, language), target_lines
            ),
        )
        for candidate in runtime.source_candidates
    ]
    changed = replace(runtime, target_lines=target_lines, source_candidates=candidates)
    carried = any(line.translated for item in candidates for line in item.pair.source_lines)
    own = carried and target is None and runtime.session_mode == "subtitle_pair"
    file_id = target.entry.result_id if target else SOURCE_OWN_TRANSLATION if own else None
    provider = (target.entry.provider_label or target.entry.provider) if target else None
    old_target = Path(session.target_path).name if session.target_path else None
    checks = [check for check in session.subtitle_checks if check.file_name != old_target]
    return Changed(
        replace(
            session,
            session_id=uuid4().hex[:8],
            target_language=language,
            target_match_mode=target_mode(runtime.session_mode, bool(target_lines), own),
            target_file_id=file_id,
            target_file_name=target.entry.file_name
            if target
            else (session.source_file_name if own else None),
            target_provider=provider,
            target_path=str(target.path) if target else None,
            target_line_count=len(target_lines),
            translated_line_count=sum(
                item.pair.presentation.has_answer(line)
                for item in candidates
                for line in item.pair.source_lines
            ),
            used_translation=runtime.session_mode == "ocr_fallback"
            or not (target_lines or carried),
            target_candidate_count=int(target is not None),
            target_alignment=[],
            target_clock_unverified=bool(target_lines)
            and any(not item.pair.presentation.offset_corroborated for item in candidates),
            subtitle_checks=[*checks, *(target.checks if target else [])],
        ),
        changed,
    )


def _source_lines(
    candidate: SourceSubtitleCandidate, source_language: str, language: str
) -> list[SubtitleLine]:
    """The lines being matched, with what their own file says in `language`."""
    carried: dict[tuple[int, int], str] = {}
    with suppress(OSError, ValueError):
        fresh = load_subtitle_file(Path(candidate.path))
        split_bilingual(fresh, source_language, language)
        if is_written_in([line.translated for line in fresh], language):
            carried = {(line.start_ms, line.end_ms): line.translated for line in fresh}
    return [
        replace(
            line,
            translated=carried.get((line.start_ms, line.end_ms), ""),
            translation_source="human",
        )
        for line in candidate.pair.source_lines
    ]
