"""Whether a search result is for the title and episode the viewer picked."""

from __future__ import annotations

from meocosub2.subtitle_sources import (
    AggregatedSearchCatalog,
    AggregatedSubtitleResult,
    AggregatedTitleMatch,
    AggregatedWork,
)


def collect_hydratable_episode_results(
    catalogs: list[AggregatedSearchCatalog],
    work: AggregatedWork | None,
    title: str,
    season: int,
) -> dict[int, list[AggregatedSubtitleResult]]:
    results_by_episode: dict[int, list[AggregatedSubtitleResult]] = {}
    for catalog in catalogs:
        for result in catalog.results:
            if (
                result.media_type != "episode"
                or result.season != season
                or result.episode is None
                or not episode_result_belongs_to_work(result, work, title)
            ):
                continue
            results_by_episode.setdefault(result.episode, []).append(result)
    return results_by_episode


def episode_without_subtitles(
    work: AggregatedWork, match_id: str, season: int, episode: int
) -> AggregatedTitleMatch:
    return AggregatedTitleMatch(
        id=match_id,
        title="",
        year=work.year,
        imdb_id=None,
        tmdb_id=None,
        media_type="episode",
        season=season,
        episode=episode,
        parent_title=work.title,
    )


def episode_match_belongs_to_work(
    match: AggregatedTitleMatch,
    work: AggregatedWork | None,
) -> bool:
    if work is None:
        return False
    if any(ep.match_id == match.id for season in work.seasons for ep in season.episodes):
        return True
    if match.id.startswith(f"hydrated:{work.id}:"):
        return True
    if work.tmdb_id and match.tmdb_id == work.tmdb_id:
        return True
    if same_imdb_id(work.imdb_id, match.imdb_id):
        return True
    if (work.imdb_id and match.imdb_id) or (work.tmdb_id and match.tmdb_id):
        return False
    return False


def episode_result_belongs_to_work(
    result: AggregatedSubtitleResult,
    work: AggregatedWork | None,
    title: str,
) -> bool:
    if work is None:
        return False
    if work.tmdb_id and result.tmdb_id == work.tmdb_id:
        return True
    if same_imdb_id(work.imdb_id, result.imdb_id):
        return True
    if (work.imdb_id and result.imdb_id) or (work.tmdb_id and result.tmdb_id):
        return False

    result_title = (result.parent_title or "").casefold()
    expected_title = (work.title or title).casefold()
    if not result_title or result_title != expected_title:
        return False
    if work.imdb_id or work.tmdb_id:
        return True
    return year_in_work_range(result.year, work)


def same_imdb_id(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return left.casefold().removeprefix("tt") == right.casefold().removeprefix("tt")


def year_in_work_range(year: int | None, work: AggregatedWork) -> bool:
    if year is None or work.year is None:
        return False
    return work.year <= year <= (work.year_end or work.year)


def result_belongs_to_match(result: AggregatedSubtitleResult, match: AggregatedTitleMatch) -> bool:
    if (result.season, result.episode) != (match.season, match.episode):
        return False
    if match.tmdb_id and result.tmdb_id:
        return match.tmdb_id == result.tmdb_id
    if match.imdb_id and result.imdb_id:
        return same_imdb_id(match.imdb_id, result.imdb_id)
    title = (match.parent_title or match.title).casefold()
    if (result.parent_title or result.title).casefold() != title:
        return False
    # An episode's own year differs between providers. A film's tells remakes apart.
    return match.episode is not None or match.year is None or match.year == result.year
