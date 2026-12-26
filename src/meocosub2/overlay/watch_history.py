"""The titles the viewer started last, so the next episode needs no new search."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel, TypeAdapter

from meocosub2.config import default_config_path
from meocosub2.config_store import replace_file, retry
from meocosub2.subtitle_sources.utils import canonical_imdb_id

if TYPE_CHECKING:
    from meocosub2.overlay.controller import GuiController

logger = logging.getLogger(__name__)

KEPT_TITLES = 30


class NextEpisode(BaseModel):
    season: int
    episode: int


class WatchedTitle(BaseModel):
    id: str
    # What found the title, because a provider can list it under another name.
    query: str
    title: str
    mediaType: str
    year: int | None
    imdbId: str | None
    tmdbId: str | None
    posterUrl: str | None
    # The work in the search results that are open now, None when it is not in them.
    workId: str | None
    matchId: str
    # None for a film. A season pack has no episode either.
    season: int | None
    episode: int | None
    next: NextEpisode | None
    sourceResultId: str | None
    targetResultId: str | None


_stored = TypeAdapter(list[WatchedTitle])


def next_episode(
    work: dict[str, Any], season: int | None, episode: int | None
) -> NextEpisode | None:
    """The episode after this one, or None when the listing does not show that there is one."""
    if season is None or episode is None:
        return None
    listed = {
        item["seasonNumber"]: {ep["episode"] for ep in item["episodes"] if ep["episode"]}
        for item in work["seasons"]
    }
    here = listed.get(season, set())
    # Without TMDb the list holds only episodes that have subtitles. A later one
    # proves that the number after this one exists, listed or not.
    if any(number > episode for number in here):
        return NextEpisode(season=season, episode=episode + 1)
    # A gap means that the list is incomplete, so its end may not be the finale.
    # A season starts at 1 or, when numbering runs on, after the season before it.
    first = min(here, default=0)
    before = max((number for number in listed if 0 < number < season and listed[number]), default=0)
    runs_on = before > 0 and first == max(listed[before]) + 1
    complete = (first == 1 or runs_on) and here >= set(range(first, episode + 1))
    later = sorted(number for number in listed if number > season and listed[number])
    if season < 1 or not later or not complete:
        return None
    return NextEpisode(season=later[0], episode=min(listed[later[0]]))


def _is_same_title(watched: WatchedTitle, work: dict[str, Any]) -> bool:
    # Sources write one IMDb id with or without its "tt" and leading zeros.
    imdb_ids = (canonical_imdb_id(watched.imdbId), canonical_imdb_id(work["imdbId"]))
    for ours, theirs in ((watched.tmdbId, work["tmdbId"]), imdb_ids):
        if ours and theirs:
            return ours == theirs
    return (watched.title.casefold(), watched.mediaType) == (
        work["title"].casefold(),
        work["mediaType"],
    ) and (watched.mediaType == "series" or watched.year == work["year"])


def _find_watched(
    works: list[dict[str, Any]], match_id: str | None
) -> tuple[dict[str, Any], int | None, int | None] | None:
    if match_id is None:
        return None
    for work in works:
        for season in work["seasons"]:
            for episode in season["episodes"]:
                if episode["matchId"] == match_id:
                    return work, season["seasonNumber"], episode["episode"]
        if work["primaryMatchId"] == match_id:
            return work, None, None
    return None


class WatchHistory:
    def __init__(self, config_path: Path | None) -> None:
        self._path = (config_path or default_config_path()).with_name("watch-history.json")
        self._titles: list[WatchedTitle] = []
        self._unread = True
        self._load_if_needed()

    def _load_if_needed(self) -> None:
        if not self._unread:
            return
        try:
            stored = _stored.validate_json(retry(self._path.read_bytes))
        except FileNotFoundError:
            stored = []
        except (OSError, ValueError) as error:
            logger.warning("Could not read the watch history (%s)", type(error).__name__)
            self._unread = isinstance(error, OSError)
            return

        self._unread = False
        # Sessions started while the file was locked take precedence over older episodes.
        recent = [title.model_dump() for title in self._titles]
        older = [title for title in stored if not any(_is_same_title(title, w) for w in recent)]
        self._titles = [*self._titles, *older][:KEPT_TITLES]

    def _save(self) -> None:
        if self._unread:
            return
        content = json.dumps(_stored.dump_python(self._titles), ensure_ascii=False, indent=2)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            replace_file(self._path, lambda handle: handle.write(content.encode("utf-8")))
        except OSError as error:
            # Watching goes on without it.
            logger.warning("Could not save the watch history (%s)", type(error).__name__)

    def record(self, state: dict[str, Any]) -> None:
        """Put the title of the running session first. A session without one leaves no trace."""
        prepared = state["prepared_session"]
        if prepared is None:
            return
        match_id = prepared["feature_id"]
        found = _find_watched(state["search_works"], match_id)
        if found is None and match_id is not None:
            # A source that answers late can change a film's match id. Its files keep theirs.
            files = {prepared["source_file_id"], prepared["target_file_id"]}
            matches = (r["matchId"] for r in state["search_results"] if r["resultId"] in files)
            match_id = next(matches, None)
            found = _find_watched(state["search_works"], match_id)
        if found is None:
            return
        work, season, episode = found
        watched = WatchedTitle(
            **{key: work[key] for key in ("title", "mediaType", "year", "imdbId", "tmdbId")},
            id=uuid4().hex,
            query=state["title"],
            posterUrl=work["posterUrl"],
            workId=None,
            matchId=match_id,
            season=season,
            episode=episode,
            next=next_episode(work, season, episode),
            sourceResultId=prepared["source_file_id"],
            targetResultId=prepared["target_file_id"],
        )
        self._load_if_needed()
        others = [title for title in self._titles if not _is_same_title(title, work)]
        self._titles = [watched, *others][:KEPT_TITLES]
        self._save()

    def remove(self, title_id: str) -> None:
        self._load_if_needed()
        self._titles = [title for title in self._titles if title.id != title_id]
        self._save()

    def titles(self, works: list[dict[str, Any]]) -> list[WatchedTitle]:
        """Every title, placed in the open search results. Newer results know newer episodes."""
        return [self._placed(title, works) for title in self._titles]

    @staticmethod
    def _placed(title: WatchedTitle, works: list[dict[str, Any]]) -> WatchedTitle:
        work = next((work for work in works if _is_same_title(title, work)), None)
        if work is None:
            return title
        following = next_episode(work, title.season, title.episode) or title.next
        return title.model_copy(update={"workId": work["id"], "next": following})


def watch_history_router(controller: GuiController) -> APIRouter:
    router = APIRouter(prefix="/api/watch-history")

    @router.get("")
    async def list_titles() -> list[WatchedTitle]:
        return controller.watch_history.titles(controller.state_snapshot()["search_works"])

    @router.delete("/{title_id}")
    async def remove_title(title_id: str) -> list[WatchedTitle]:
        controller.watch_history.remove(title_id)
        return await list_titles()

    return router
