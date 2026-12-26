"""GUI session controller for the local web dashboard."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, replace
from itertools import islice
from pathlib import Path
from uuid import uuid4

from meocosub2 import engine, runtime_diagnostics
from meocosub2.bilingual import split_bilingual
from meocosub2.capture import prepare_ocr
from meocosub2.config import AppConfig, config_to_payload, overlay_style_payload, save_config
from meocosub2.core_client import CoreClientError
from meocosub2.errors import OcrUnavailableError, TranslationError
from meocosub2.event_log import log_event, start_session_task
from meocosub2.gapfill import unanswered
from meocosub2.language_catalog import language_catalog
from meocosub2.languages import (
    expand_search_languages,
    source_language_mode,
    source_result_matches_requested_language,
    subtitle_code,
)
from meocosub2.live_translation import (
    prepare_session_translation,
    restore_session_translation,
)
from meocosub2.match_status import MatchState
from meocosub2.models import (
    AppProgress,
    AppStateSnapshot,
    GapFillProgress,
    PreparedRuntime,
    PreparedSession,
    SearchRequest,
    SourceSubtitleCandidate,
    SubtitleCheck,
    SubtitlePair,
)
from meocosub2.overlay.asset_repair import RepairReport, repair_assets
from meocosub2.overlay.live_session import LiveSession
from meocosub2.overlay.ocr_maintenance import install_ocr_language
from meocosub2.overlay.search_inputs import languages_changed, search_warning, sources_changed
from meocosub2.overlay.subtitle_downloads import SubtitleDownloads
from meocosub2.overlay.subtitle_editor import (
    SaveEdits,
    editor_files,
    stage_tracks,
    track_paths,
    validate_revisions,
)
from meocosub2.overlay.target_comparison import (
    TARGET_ALIGNMENT_SAMPLE,
    advice_is_worth_a_download,
    likely_choices,
    weigh,
    weigh_rivals,
)
from meocosub2.overlay.target_language import (
    SOURCE_OWN_TRANSLATION,
    Changed,
    check_target,
    fetch_target,
    in_language,
    list_found,
    search_title,
    target_mode,
)
from meocosub2.overlay.title_identity import (
    collect_hydratable_episode_results,
    episode_match_belongs_to_work,
    episode_without_subtitles,
)
from meocosub2.overlay.translation_warmup import TranslationWarmup
from meocosub2.overlay.watch_history import WatchHistory
from meocosub2.prefill import fill_before_the_session
from meocosub2.subtitle_sources import (
    AggregatedEpisode,
    AggregatedSearchCatalog,
    AggregatedSeason,
    AggregatedSubtitleResult,
    AggregatedTitleMatch,
    AggregatedWork,
    SubtitleSearchAggregator,
)
from meocosub2.subtitle_sources.utils import result_id_for
from meocosub2.subtitles import align_subtitles, load_subtitle_file
from meocosub2.sync import MATCHED

logger = logging.getLogger(__name__)
AUTO_SOURCE_CANDIDATE_LIMIT = 3
AUTO_TARGET_CANDIDATE_LIMIT = 1


def search_result_payload(result: AggregatedSubtitleResult) -> dict[str, object]:
    language = language_catalog().find(result.language)
    return {
        "id": result.result_id,
        "resultId": result.result_id,
        "matchId": result.match_id,
        "provider": result.provider,
        "providerLabel": result.provider_label,
        "title": result.title,
        "year": result.year,
        "imdbId": result.imdb_id,
        "mediaType": result.media_type,
        "season": result.season,
        "episode": result.episode,
        "parentTitle": result.parent_title,
        "language": result.language,
        "downloadCount": result.download_count,
        "fileName": result.file_name,
        "matchScore": result.match_score,
        "providerRank": result.provider_rank,
        "displayLabel": result.display_label(),
        "languageLabel": language.english_name if language else result.language,
        "languageTag": language.tag if language else None,
    }


def search_work_payload(work: AggregatedWork) -> dict[str, object]:
    return {
        "id": work.id,
        "workId": work.id,
        "title": work.title,
        "mediaType": work.media_type,
        "year": work.year,
        "yearEnd": work.year_end,
        "displayYear": work.display_year(),
        "imdbId": work.imdb_id,
        "tmdbId": work.tmdb_id,
        "posterUrl": work.poster_url,
        "providers": list(work.providers),
        "providerLabels": list(work.provider_labels),
        "primaryMatchId": work.primary_match_id,
        "expandable": work.expandable,
        "totalEpisodes": work.total_episodes,
        "totalSubtitles": work.total_subtitles,
        "matchScore": work.match_score,
        "seasons": [
            {
                "seasonNumber": season.season_number,
                "subtitlesCount": season.subtitles_count,
                "episodes": [
                    {
                        "season": episode.season,
                        "episode": episode.episode,
                        "title": episode.title,
                        "matchId": episode.match_id,
                        "year": episode.year,
                        "subtitlesCount": episode.subtitles_count,
                        "providers": list(episode.providers),
                    }
                    for episode in season.episodes
                ],
            }
            for season in work.seasons
        ],
        "infoChips": [
            {"kind": chip.kind, "label": chip.label, "tone": chip.tone} for chip in work.info_chips
        ],
    }


def search_match_payload(match: AggregatedTitleMatch) -> dict[str, object]:
    return {
        "id": match.id,
        "matchId": match.id,
        "title": match.title,
        "year": match.year,
        "imdbId": match.imdb_id,
        "tmdbId": match.tmdb_id,
        "mediaType": match.media_type,
        "season": match.season,
        "episode": match.episode,
        "parentTitle": match.parent_title,
        "subtitlesCount": match.subtitles_count,
        "matchScore": match.match_score,
        "providerCount": match.provider_count,
        "providers": list(match.providers),
        "providerLabels": list(match.provider_labels),
        "displayLabel": match.display_label(),
    }


class GuiController:
    def __init__(
        self,
        config: AppConfig,
        app_event_emitter,
        config_path: Path | None = None,
    ) -> None:
        self.config = config
        self._emit_app_event = app_event_emitter
        self._config_path = config_path
        self.watch_history = WatchHistory(config_path)
        self._lock = asyncio.Lock()
        self._sync_task: asyncio.Task[None] | None = None
        self._live: LiveSession | None = None
        self._language_choice: object = None
        self._start_generation = 0
        self._starts_requested = 0
        self._translation_setup = False
        # Answers the target file's gaps while the app is idle, so the session
        # starts with fewer of them left to answer against the viewer's reads.
        self._prefill_task: asyncio.Task[None] | None = None
        self._prepared_runtime: PreparedRuntime | None = None
        self._downloads = SubtitleDownloads()
        self._warmup = TranslationWarmup()
        # What the viewer need not wait for once a session is prepared.
        self._comparison: asyncio.Task[None] | None = None
        self._engine_check: asyncio.Task[None] | None = None
        self._prepare_owner: asyncio.Task | None = None
        self._runtime_port = config.overlay_port
        self._aggregator = SubtitleSearchAggregator(config)
        self._search_catalog: AggregatedSearchCatalog | None = None
        # Guards progressive search updates: a slow provider from an earlier
        # search must not clobber the state of a search the user has since
        # retyped past.
        self._active_search_id: str | None = None
        self._state = AppStateSnapshot(
            source_language=config.source_language,
            target_language=config.target_language,
        )

    def state_snapshot(self) -> dict[str, object]:
        snapshot = asdict(self._state)
        snapshot["start_generation"] = self._start_generation
        snapshot["config"] = config_to_payload(self.config)
        return snapshot

    async def get_config_payload(self) -> dict[str, object]:
        return config_to_payload(self.config)

    async def get_engine_status_payload(self) -> dict[str, object]:
        status = await asyncio.to_thread(engine.status)
        return status.payload()

    async def install_engine_payload(self) -> dict[str, object]:
        async with self._exclusive_setup("Finish preparing or stop sync before repairing files."):
            status = await asyncio.to_thread(engine.install_engine)
            return status.payload()

    async def automatic_profile(
        self,
        action: engine.AutomaticAction | None = None,
        session_id: str | None = None,
        start_generation: int | None = None,
        operation_id: str | None = None,
    ) -> engine.AutomaticProfile | None:
        has_start_intent = session_id is not None or start_generation is not None
        if action == "claim" or has_start_intent:
            self._ready_to_start(session_id, start_generation)
        if action not in {"download", "calibrate"}:
            return await engine.automatic_profile(action)
        async with self._exclusive_setup(
            "Finish preparing or stop sync before changing acceleration."
        ):
            generation = self._start_generation
            try:
                return await engine.automatic_profile(action, operation_id)
            except (CoreClientError, TimeoutError):
                if (
                    action == "download"
                    and has_start_intent
                    and self._start_generation == generation
                ):
                    # Core stops the warmed worker for setup. Restore it before
                    # the first subtitle starts its shorter per-line deadline.
                    await prepare_session_translation(required=False)
                raise

    @asynccontextmanager
    async def _exclusive_setup(self, message: str) -> AsyncIterator[None]:
        if (
            self._translation_setup
            or self._prepare_owner is not None
            or self._state.status == "stopping"
            or (self._sync_task is not None and not self._sync_task.done())
        ):
            raise RuntimeError(message)
        self._translation_setup = True
        try:
            await self._stop_prefill()
            await self._warmup.stop()
            yield
        finally:
            self._translation_setup = False

    async def check_repair(
        self,
        allow_download: bool,
        require_translation: bool,
        ocr_pack: str | None = None,
        operation_id: str | None = None,
    ) -> RepairReport:
        if self._prefill_task is not None and not self._prefill_task.done():
            raise RuntimeError(
                "Wait for background subtitle translation to finish before checking files."
            )
        async with self._exclusive_setup("Finish preparing or stop sync before repairing files."):
            prepared = self._state.prepared_session
            required = require_translation or (
                prepared is not None
                and (prepared.used_translation or prepared.session_mode == "ocr_fallback")
            )
            return await repair_assets(
                self.config, required, allow_download, ocr_pack, operation_id
            )

    async def install_ocr_language(self, language_tag: str) -> dict[str, object]:
        async with self._exclusive_setup("Finish preparing or stop sync before repairing files."):
            return await install_ocr_language(language_tag)

    async def save_config_payload(self, payload: dict[str, object]) -> dict[str, object]:
        logger.info("Saving config")
        log_event(
            "config.save.requested",
            layer="backend",
            sections=sorted(str(key) for key in payload),
        )
        from meocosub2.config import config_from_payload

        # Always merge against the in-memory config so partial dashboard saves do
        # not silently reset unrelated settings.
        new_config = config_from_payload(payload, fallback=self.config)
        save_config(new_config, self._config_path)
        previous_config = self.config
        self.config = new_config
        self._aggregator = SubtitleSearchAggregator(new_config)
        if sources_changed(previous_config, new_config):
            self._clear_search_state()
            await self._stop_prefill()
        elif languages_changed(previous_config, new_config):
            self._keep_titles()
            await self._stop_prefill()
        self._state.source_language = new_config.source_language
        self._state.target_language = new_config.target_language
        await self._emit_app_state()
        await self._emit_app_event("style", {"style": overlay_style_payload(self.config)})
        return config_to_payload(self.config)

    def _clear_search_state(self) -> None:
        """Drop the catalog and everything derived from it.

        The results the UI offers and the catalog a session is prepared from have
        to describe the same search. Dropping only the catalog left the studio
        showing titles whose candidates no longer existed, and preparing one of
        them fell through to OCR translation while reporting that no subtitle
        matched the language.
        """
        self._active_search_id = None
        self._start_generation += 1
        self._prepare_owner = None
        self._drop_comparison()
        self._downloads.clear()
        self._search_catalog = None
        self._state.search_results = []
        self._state.search_matches = []
        self._state.search_works = []
        self._state.selected_feature_id = None
        self._state.selected_source_file_id = None
        self._state.selected_target_file_id = None
        if self._sync_task is None or self._sync_task.done():
            self._prepared_runtime = None
            self._state.prepared_session = None
            self._state.status = "idle"
            self._state.progress = AppProgress()
            self._state.gap_fill = None

    def _keep_titles(self) -> None:
        """Keep what the last search found when only the languages change.

        A title is the same one in every language. Only its files have to be
        looked up again, and the session prepared from the old ones cannot start.
        """
        if self._search_catalog is None or self._state.status == "searching":
            return self._clear_search_state()
        # Lookups still running asked for the old languages.
        self._active_search_id = uuid4().hex
        self._start_generation += 1
        self._prepare_owner = None
        self._drop_comparison()
        if self._sync_task is None or self._sync_task.done():
            self._prepared_runtime = None
            self._state.status = "idle"
            self._state.progress = AppProgress()
            self._state.gap_fill = None

    async def find_files(self, match_id: str) -> dict[str, object]:
        """List this title's files in the chosen languages, searching for missing ones."""
        match = self._search_catalog.find_match(match_id) if self._search_catalog else None
        if match is None:
            raise ValueError("Selected title was not found in the current search matches.")
        source, target = self._state.source_language, self._state.target_language
        if not all(self._results_in(match.id, language) for language in (source, target)):
            await self._list_files(match, expand_search_languages(source, target))
        return self.state_snapshot()

    async def _list_files(self, match: AggregatedTitleMatch, languages: str) -> bool:
        """Search for this title's files, unless a later search takes over meanwhile."""
        catalog, search_id = self._search_catalog, self._active_search_id
        found = await search_title(self._aggregator, match, languages)
        replaced = self._search_catalog is not catalog or self._active_search_id != search_id
        if catalog is None or replaced:
            return False
        list_found(catalog.results, found)
        self._state.search_results = [*map(search_result_payload, catalog.results)]
        return True

    async def search(self, request: SearchRequest) -> dict[str, object]:
        request = replace(
            request,
            source_language=subtitle_code(request.source_language),
            target_language=subtitle_code(request.target_language),
        )
        correlation_id = request.correlation_id or f"search-{uuid4().hex[:12]}"
        started = time.perf_counter()
        logger.info(
            "Search: title=%r source=%s target=%s correlation_id=%s",
            request.title,
            request.source_language,
            request.target_language,
            correlation_id,
        )
        log_event(
            "search.requested",
            layer="backend",
            correlation_id=correlation_id,
            title=request.title,
            source_language=request.source_language,
            target_language=request.target_language,
        )
        self._clear_search_state()
        self._active_search_id = search_id = uuid4().hex
        async with self._lock:
            self._state.status = "searching"
            self._state.title = request.title
            self._state.source_language = request.source_language
            self._state.target_language = request.target_language
            self._state.error_message = ""
            self._state.warning_message = ""
            self._state.progress = AppProgress(
                stage="search", message="Searching subtitle sources..."
            )
        await self._stop_prefill()
        await self._emit_app_state()
        await self._emit_app_progress()

        async def on_provider_update(
            succeeded_codes: list[str], settled_codes: list[str], interim: AggregatedSearchCatalog
        ) -> None:
            if self._active_search_id != search_id:
                return  # A newer search has already replaced this one.
            done_labels = [
                provider.provider_label
                for provider in self._aggregator.providers
                if provider.provider_code in succeeded_codes
            ]
            # A provider that failed is still settled — it must not linger in
            # "waiting on..." after it has already given up.
            pending_labels = [
                provider.provider_label
                for provider in self._aggregator.providers
                if provider.provider_code not in settled_codes
            ]
            total = len(self._aggregator.providers)
            if not pending_labels:
                message = (
                    f"{', '.join(done_labels)} answered — finishing up…"
                    if done_labels
                    else "Finishing up…"
                )
            elif done_labels:
                message = (
                    f"{', '.join(done_labels)} answered — waiting on {', '.join(pending_labels)}…"
                )
            else:
                message = f"Waiting on {', '.join(pending_labels)}…"
            async with self._lock:
                if self._active_search_id != search_id:
                    return
                # Stored with the results it describes, not when the search
                # finishes. These results are selectable the moment they are
                # shown, and every lookup behind that click reads the catalog.
                self._search_catalog = interim
                self._state.search_results = [
                    search_result_payload(result) for result in interim.results
                ]
                self._state.search_matches = [
                    search_match_payload(match) for match in interim.matches
                ]
                self._state.search_works = [search_work_payload(work) for work in interim.works]
                if self._state.status == "searching":
                    self._state.progress = AppProgress(
                        stage="search", message=message, current=len(settled_codes), total=total
                    )
            await self._emit_app_state()
            await self._emit_app_progress()

        languages = expand_search_languages(request.source_language, request.target_language)
        try:
            catalog = await self._aggregator.search_catalog(
                request.title,
                languages,
                correlation_id=correlation_id,
                on_provider_update=on_provider_update,
            )
        except Exception as exc:
            log_event(
                "search.failed",
                layer="backend",
                level="error",
                correlation_id=correlation_id,
                title=request.title,
                duration_ms=round((time.perf_counter() - started) * 1000),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            if self._active_search_id == search_id:
                await self._set_error(str(exc))
            raise

        payload = [search_result_payload(result) for result in catalog.results]
        matches = [search_match_payload(match) for match in catalog.matches]
        works = [search_work_payload(work) for work in catalog.works]
        # A newer search may have already replaced this one's state; still hand
        # the caller its own results, just don't clobber the newer state with them.
        if self._active_search_id == search_id:
            async with self._lock:
                self._search_catalog = catalog
                self._state.search_results = payload
                self._state.search_matches = matches
                self._state.search_works = works
                if self._state.status == "searching":
                    self._state.status = "idle"
                    self._state.progress = AppProgress()
                    self._state.warning_message = search_warning(request, catalog.warnings)
            await self._emit_app_state()
            log_event(
                "search.completed",
                layer="backend",
                correlation_id=correlation_id,
                title=request.title,
                duration_ms=round((time.perf_counter() - started) * 1000),
                results=len(payload),
                matches=len(matches),
                works=len(works),
                warnings=len(catalog.warnings),
            )
        return {
            "results": payload,
            "matches": matches,
            "works": works,
            "warnings": catalog.warnings,
        }

    async def hydrate_episode(
        self,
        *,
        work_id: str,
        title: str,
        season: int,
        episode: int,
        correlation_id: str | None = None,
    ) -> dict[str, object]:
        if self._search_catalog is None:
            raise ValueError("Search before hydrating an episode.")
        search_id = self._active_search_id
        search_catalog = self._search_catalog
        chosen = self._state.prepared_session, self._prepare_owner, self._starts_requested
        if season < 0 or episode < 1:
            raise ValueError("Episode hydration needs a valid season and episode.")

        work = next((item for item in self._search_catalog.works if item.id == work_id), None)
        query_title = title or (work.title if work is not None else self._state.title)
        if not query_title:
            raise ValueError("Episode hydration needs a title.")

        query = f"{query_title} S{season:02d}E{episode:02d}"
        languages = expand_search_languages(
            self._state.source_language, self._state.target_language
        )
        log_event(
            "search.episode_hydrate.requested",
            layer="backend",
            correlation_id=correlation_id,
            work_id=work_id,
            title=query_title,
            season=season,
            episode=episode,
        )

        catalog = await self._aggregator.search_catalog(
            query, languages, correlation_id=correlation_id
        )
        catalogs = [catalog]
        if _should_hydrate_season_neighbors(work, season):
            season_query = f"{query_title} S{season:02d}"
            season_catalog = await self._aggregator.search_catalog(
                season_query,
                languages,
                correlation_id=correlation_id,
            )
            catalogs.append(season_catalog)

        if self._active_search_id != search_id or self._search_catalog is not search_catalog:
            return {
                "hydrated": False,
                "matchId": None,
                "results": self._state.search_results,
                "matches": self._state.search_matches,
                "works": self._state.search_works,
            }

        results_by_episode = collect_hydratable_episode_results(catalogs, work, query_title, season)
        if work is not None:
            # An episode without a subtitle file can still be watched with OCR.
            results_by_episode.setdefault(episode, [])

        all_matches = [match for item in catalogs for match in item.matches]
        match_id: str | None = None
        hydrated_count = 0
        for episode_no, episode_results in sorted(results_by_episode.items()):
            hydrated_count += len(episode_results)
            hydrated_match_id = self._merge_hydrated_episode(
                work_id=work_id,
                title=query_title,
                season=season,
                episode=episode_no,
                results=episode_results,
                matches=all_matches,
            )
            if episode_no == episode:
                match_id = hydrated_match_id

        def replaces_session() -> bool:
            # What the viewer prepared or started during the lookup stays.
            now = self._state.prepared_session, self._prepare_owner, self._starts_requested
            running = self._sync_task is not None and not self._sync_task.done()
            return match_id is not None and not running and now == chosen

        if replaces_session():
            await self._stop_prefill()
        async with self._lock:
            if self._active_search_id != search_id or self._search_catalog is not search_catalog:
                return {
                    "hydrated": False,
                    "matchId": None,
                    "results": self._state.search_results,
                    "matches": self._state.search_matches,
                    "works": self._state.search_works,
                }
            self._state.search_results = [
                search_result_payload(result) for result in self._search_catalog.results
            ]
            self._state.search_matches = [
                search_match_payload(match) for match in self._search_catalog.matches
            ]
            self._state.search_works = [
                search_work_payload(work) for work in self._search_catalog.works
            ]
            if replaces_session():
                self._prepare_owner = None
                self._state.selected_feature_id = match_id
                self._state.selected_source_file_id = None
                self._state.selected_target_file_id = None
                self._state.prepared_session = None
                self._prepared_runtime = None
                self._state.gap_fill = None
        await self._emit_app_state()
        log_event(
            "search.episode_hydrate.completed",
            layer="backend",
            correlation_id=correlation_id,
            work_id=work_id,
            match_id=match_id,
            season=season,
            episode=episode,
            results=hydrated_count,
            hydrated_episodes=len(results_by_episode),
        )
        return {
            "hydrated": bool(results_by_episode.get(episode)),
            "matchId": match_id,
            "results": self._state.search_results,
            "matches": self._state.search_matches,
            "works": self._state.search_works,
        }

    async def hydrate_season(
        self,
        *,
        work_id: str,
        title: str,
        season: int,
        correlation_id: str | None = None,
    ) -> dict[str, object]:
        if self._search_catalog is None:
            raise ValueError("Search before hydrating a season.")
        search_id = self._active_search_id
        search_catalog = self._search_catalog
        if season < 0:
            raise ValueError("Season hydration needs a valid season.")

        work = next((item for item in self._search_catalog.works if item.id == work_id), None)
        query_title = title or (work.title if work is not None else self._state.title)
        if not query_title:
            raise ValueError("Season hydration needs a title.")

        query = f"{query_title} S{season:02d}"
        languages = expand_search_languages(
            self._state.source_language, self._state.target_language
        )
        log_event(
            "search.season_hydrate.requested",
            layer="backend",
            correlation_id=correlation_id,
            work_id=work_id,
            title=query_title,
            season=season,
        )

        catalog = await self._aggregator.search_catalog(
            query, languages, correlation_id=correlation_id
        )
        if self._active_search_id != search_id or self._search_catalog is not search_catalog:
            return {
                "hydrated": False,
                "hydratedEpisodes": 0,
                "results": self._state.search_results,
                "matches": self._state.search_matches,
                "works": self._state.search_works,
            }
        results_by_episode = collect_hydratable_episode_results(
            [catalog], work, query_title, season
        )
        if not results_by_episode:
            log_event(
                "search.season_hydrate.empty",
                layer="backend",
                correlation_id=correlation_id,
                work_id=work_id,
                season=season,
            )
            return {
                "hydrated": False,
                "hydratedEpisodes": 0,
                "results": self._state.search_results,
                "matches": self._state.search_matches,
                "works": self._state.search_works,
            }

        hydrated_count = 0
        for episode_no, episode_results in sorted(results_by_episode.items()):
            hydrated_count += len(episode_results)
            self._merge_hydrated_episode(
                work_id=work_id,
                title=query_title,
                season=season,
                episode=episode_no,
                results=episode_results,
                matches=catalog.matches,
            )

        async with self._lock:
            if self._active_search_id != search_id or self._search_catalog is not search_catalog:
                return {
                    "hydrated": False,
                    "hydratedEpisodes": 0,
                    "results": self._state.search_results,
                    "matches": self._state.search_matches,
                    "works": self._state.search_works,
                }
            self._state.search_results = [
                search_result_payload(result) for result in self._search_catalog.results
            ]
            self._state.search_matches = [
                search_match_payload(match) for match in self._search_catalog.matches
            ]
            self._state.search_works = [
                search_work_payload(work) for work in self._search_catalog.works
            ]
        await self._emit_app_state()
        log_event(
            "search.season_hydrate.completed",
            layer="backend",
            correlation_id=correlation_id,
            work_id=work_id,
            season=season,
            results=hydrated_count,
            hydrated_episodes=len(results_by_episode),
        )
        return {
            "hydrated": True,
            "hydratedEpisodes": len(results_by_episode),
            "results": self._state.search_results,
            "matches": self._state.search_matches,
            "works": self._state.search_works,
        }

    def _merge_hydrated_episode(
        self,
        *,
        work_id: str,
        title: str,
        season: int,
        episode: int,
        results: list[AggregatedSubtitleResult],
        matches: list[AggregatedTitleMatch],
    ) -> str:
        if self._search_catalog is None:
            raise ValueError("Search before hydrating an episode.")

        target_work = next(
            (work for work in self._search_catalog.works if work.id == work_id), None
        )
        existing_match = next(
            (
                match
                for match in self._search_catalog.matches
                if (
                    match.media_type == "episode"
                    and match.season == season
                    and match.episode == episode
                    and episode_match_belongs_to_work(match, target_work)
                )
            ),
            None,
        )
        match_id = (
            existing_match.id
            if existing_match is not None
            else f"hydrated:{work_id}:{season}:{episode}"
        )
        existing_keys = {
            (
                result.provider,
                getattr(result.provider_result, "id", result.file_name),
                result.language,
            )
            for result in self._search_catalog.results
            if result.match_id == match_id
        }

        appended: list[AggregatedSubtitleResult] = []
        for result in results:
            key = (
                result.provider,
                getattr(result.provider_result, "id", result.file_name),
                result.language,
            )
            if key in existing_keys:
                continue
            existing_keys.add(key)
            appended.append(
                replace(
                    result,
                    result_id=result_id_for(*key),
                    match_id=match_id,
                )
            )
        match_results = [
            result for result in self._search_catalog.results if result.match_id == match_id
        ]
        if not appended:
            if target_work is not None and existing_match is None:
                self._search_catalog.matches.append(
                    episode_without_subtitles(target_work, match_id, season, episode)
                )
            if match_results or existing_match is None:
                self._search_catalog.works = [
                    self._replace_work_episode(
                        work, match_id, title, season, episode, match_results
                    )
                    if work.id == work_id
                    else work
                    for work in self._search_catalog.works
                ]
            return match_id

        providers = tuple(sorted({result.provider for result in appended}))
        provider_labels = tuple(sorted({result.provider_label for result in appended}))
        best_match = next(
            (
                match
                for match in matches
                if (
                    match.media_type == "episode"
                    and match.season == season
                    and match.episode == episode
                    and episode_match_belongs_to_work(match, target_work)
                )
            ),
            None,
        )
        if existing_match is None:
            hydrated_match = AggregatedTitleMatch(
                id=match_id,
                title=best_match.title if best_match else appended[0].title,
                year=best_match.year if best_match else appended[0].year,
                imdb_id=best_match.imdb_id if best_match else appended[0].imdb_id,
                tmdb_id=best_match.tmdb_id if best_match else appended[0].tmdb_id,
                media_type="episode",
                season=season,
                episode=episode,
                parent_title=(best_match.parent_title if best_match else appended[0].parent_title)
                or title,
                subtitles_count=len(appended),
                match_score=max([result.match_score for result in appended], default=0.0),
                provider_count=len(providers),
                providers=providers,
                provider_labels=provider_labels,
            )
            self._search_catalog.matches.append(hydrated_match)
        else:
            merged_providers = tuple(sorted({*existing_match.providers, *providers}))
            merged_labels = tuple(sorted({*existing_match.provider_labels, *provider_labels}))
            self._search_catalog.matches = [
                replace(
                    match,
                    subtitles_count=match.subtitles_count + len(appended),
                    provider_count=len(merged_providers),
                    providers=merged_providers,
                    provider_labels=merged_labels,
                    match_score=max(
                        match.match_score, max(result.match_score for result in appended)
                    ),
                )
                if match.id == match_id
                else match
                for match in self._search_catalog.matches
            ]

        self._search_catalog.results.extend(appended)
        self._search_catalog.works = [
            self._replace_work_episode(
                work, match_id, title, season, episode, [*match_results, *appended]
            )
            if work.id == work_id
            else work
            for work in self._search_catalog.works
        ]
        return match_id

    def _replace_work_episode(
        self,
        work: AggregatedWork,
        match_id: str,
        title: str,
        season: int,
        episode: int,
        results: list[AggregatedSubtitleResult],
    ) -> AggregatedWork:
        providers = tuple(sorted({result.provider for result in results}))
        listed = (ep for item in work.seasons for ep in item.episodes)
        listed_title = next(
            (ep.title for ep in listed if (ep.season, ep.episode) == (season, episode)), ""
        )
        hydrated = AggregatedEpisode(
            season=season,
            episode=episode,
            title=results[0].title if results else listed_title,
            match_id=match_id,
            year=results[0].year if results else work.year,
            subtitles_count=len(results),
            providers=providers,
        )
        seasons: list[AggregatedSeason] = []
        replaced = False
        for item in work.seasons:
            if item.season_number != season:
                seasons.append(item)
                continue
            episodes = [hydrated if ep.episode == episode else ep for ep in item.episodes]
            if not any(ep.episode == episode for ep in item.episodes):
                episodes.append(hydrated)
                episodes.sort(key=lambda ep: (ep.episode is None, ep.episode or 0, ep.match_id))
            replaced = True
            seasons.append(
                replace(
                    item,
                    episodes=episodes,
                    subtitles_count=sum(ep.subtitles_count for ep in episodes),
                )
            )
        if not replaced:
            seasons.append(
                AggregatedSeason(
                    season_number=season, episodes=[hydrated], subtitles_count=len(results)
                )
            )
            seasons.sort(key=lambda item: item.season_number)
        episode_keys = {
            (ep.season, ep.episode)
            for season_item in seasons
            for ep in season_item.episodes
            if ep.season is not None
            and ep.episode is not None
            and not ep.match_id.startswith("skeleton:")
        }
        return replace(
            work,
            title=work.title or title,
            seasons=seasons,
            total_episodes=len(episode_keys),
            total_subtitles=sum(season_item.subtitles_count for season_item in seasons),
        )

    async def prepare_session(
        self,
        mode: str,
        feature_id: str | None = None,
        source_file_id: str | None = None,
        target_file_id: str | None = None,
    ) -> dict[str, object]:
        logger.info(
            "Prepare session: mode=%s feature_id=%s source_file_id=%s target_file_id=%s",
            mode,
            feature_id,
            source_file_id,
            target_file_id,
        )
        log_event(
            "session.prepare.requested",
            layer="backend",
            mode=mode,
            match_id=feature_id,
            source_result_id=source_file_id,
            target_result_id=target_file_id,
        )
        if self._sync_task and not self._sync_task.done():
            await self._set_error("Stop the active session before preparing another one.")
            raise RuntimeError("A session is already running.")
        if self._translation_setup:
            raise RuntimeError("Wait for translation acceleration setup to finish.")
        owner = asyncio.current_task()
        self._prepare_owner = owner
        self._start_generation += 1
        try:
            self._drop_comparison()
            await self._stop_prefill()
            async with self._prepare_write():
                self._state.gap_fill = None
            if mode == "subtitle_pair":
                if source_file_id is None:
                    raise ValueError(
                        "Select a source subtitle before preparing a subtitle-pair session."
                    )
                return await self._prepare_subtitle_pair_session(
                    feature_id, source_file_id, target_file_id
                )
            feature_id = feature_id or self._state.selected_feature_id
            if mode == "auto_candidates":
                return await self._prepare_auto_candidate_session(feature_id)
            if mode == "ocr_fallback":
                return await self._prepare_ocr_fallback_session(feature_id, target_file_id)
            raise ValueError(f"Unsupported session mode: {mode}")
        except Exception as exc:
            self._require_current_prepare()
            await self._set_error(str(exc), preparing=True)
            raise
        finally:
            if self._prepare_owner is owner:
                self._prepare_owner = None

    def _require_current_prepare(self) -> None:
        if self._prepare_owner is not asyncio.current_task():
            raise RuntimeError("Subtitle selection changed. Use the current selection.")

    @asynccontextmanager
    async def _prepare_write(self) -> AsyncIterator[None]:
        async with self._lock:
            self._require_current_prepare()
            yield

    async def _begin_prepare(
        self,
        feature_id: str | None,
        source_id: str | None,
        target_id: str | None,
        progress: AppProgress,
    ) -> None:
        async with self._prepare_write():
            self._state.status = "preparing"
            self._state.selected_feature_id = feature_id
            self._state.selected_source_file_id = source_id
            self._state.selected_target_file_id = target_id
            self._state.error_message = ""
            self._state.warning_message = ""
            self._state.progress = progress
        await self._emit_app_state()
        await self._emit_app_progress()
        self._require_current_prepare()

    async def _commit_prepare(
        self, session: PreparedSession, runtime: PreparedRuntime, message: str, warning: str
    ) -> None:
        async with self._prepare_write():
            self._prepared_runtime = runtime
            self._state.prepared_session = session
            self._state.status = "idle"
            self._state.progress = AppProgress(stage="ready", message=message, current=1, total=1)
            self._state.warning_message = warning
            self._prepare_owner = None
        await self._emit_app_state()
        await self._emit_app_progress()

    async def inspect_source(
        self, source_file_id: str, feature_id: str | None = None
    ) -> dict[str, object]:
        """Whether the chosen source carries its own translation.

        Asked when the viewer reaches the target step, because that is the first
        moment the answer is knowable and the last moment it is useful. Provider
        metadata names one language; only the file says whether its cues carry a
        second script, so this downloads it - which the session was going to do
        anyway, so the answer costs nothing extra and nothing from a metered
        provider's daily allowance.

        The viewer reads the target list next, so what every target needs starts
        here too: the translation engine, and the files most likely to be picked.
        """
        entry = self._catalog_result(source_file_id)
        if entry is None:
            raise ValueError(
                "Selected source subtitle was not found in the current search results."
            )
        if feature_id and entry.match_id != feature_id:
            raise ValueError("Selected source subtitle does not belong to the chosen title.")
        if not self._translation_setup:
            self._warmup.start()
        path = await self._downloads.get(entry, self._aggregator.download)
        lines = load_subtitle_file(path)
        report = split_bilingual(lines, self._state.source_language, self._state.target_language)
        if not report.is_bilingual:
            self._fetch_likely_targets(entry.match_id)
        return {
            "sourceFileId": source_file_id,
            "fileName": entry.file_name,
            "featureId": entry.match_id,
            "carriesTranslation": report.is_bilingual,
            "totalCues": report.total_cues,
            "translatedCues": report.split_cues,
        }

    async def _prepare_subtitle_pair_session(
        self,
        feature_id: str | None,
        source_file_id: str,
        target_file_id: str | None,
    ) -> dict[str, object]:
        source_entry = self._catalog_result(source_file_id)
        if source_entry is None:
            raise ValueError(
                "Selected source subtitle was not found in the current search results."
            )
        effective_feature_id = feature_id or source_entry.match_id
        if source_entry.match_id != effective_feature_id:
            raise ValueError("Selected source subtitle does not belong to the chosen title.")
        own_translation = target_file_id == SOURCE_OWN_TRANSLATION
        target_entry = (
            None if own_translation else self._selected_target(target_file_id, effective_feature_id)
        )
        await self._begin_prepare(
            effective_feature_id,
            source_file_id,
            target_file_id,
            AppProgress(
                stage="download", message="Downloading subtitle files...", current=0, total=2
            ),
        )
        for entry in filter(None, (source_entry, target_entry)):
            self._downloads.start(entry, self._aggregator.download)
        source_path = await self._downloads.get(source_entry, self._aggregator.download)
        await self._set_progress("download", "Downloaded source subtitles.", 1, 2)
        target_path: Path | None = None
        if target_entry is not None:
            target_path = await self._downloads.get(target_entry, self._aggregator.download)
        await self._set_progress("download", "Downloaded subtitle files.", 2, 2)

        checks: list[SubtitleCheck] = []
        source_lines = load_subtitle_file(source_path, checks=checks)
        target_lines = load_subtitle_file(target_path, checks=checks) if target_path else []

        # Split first, whatever the viewer chose. It leaves every cue's text
        # in one language, which is what the plate draws and what the model
        # is asked to translate - an unsplit bilingual cue put both scripts
        # on the plate and handed the model a string containing its own
        # answer. Carried translations remain source-aligned fallbacks;
        # a separate target file keeps its own cue identity and timing.
        bilingual = split_bilingual(
            source_lines, self._state.source_language, self._state.target_language
        )
        # Taken before anything is paired, so it holds only what the file
        # answers by itself - the floor every candidate is measured over,
        # since each of them falls back to it alike.
        carried = [line.translated for line in source_lines]

        # Matched lines are translated as they appear rather than up front:
        # a local 1.8B model needs hours for a whole subtitle file. The viewer
        # waits for it only where nothing else answered - neither a target file
        # nor the source's own rows.
        used_translation = not target_lines and not bilingual.split_cues
        if used_translation:
            await prepare_session_translation(required=True)
        chosen = (
            weigh(target_entry, source_lines, target_lines, carried, chosen=True)
            if target_entry is not None
            else None
        )
        pair = align_subtitles(source_lines, target_lines)
        session = PreparedSession(
            session_id=uuid4().hex[:8],
            title=self._state.title,
            source_language=self._state.source_language,
            target_language=self._state.target_language,
            resolved_source_language=source_entry.language or self._state.source_language,
            source_language_mode=source_language_mode(
                self._state.source_language,
                source_entry.language or self._state.source_language,
            ),
            session_mode="subtitle_pair",
            target_match_mode=target_mode("subtitle_pair", bool(target_lines), own_translation),
            feature_id=effective_feature_id,
            source_file_id=source_file_id,
            source_file_name=source_entry.file_name,
            source_provider=source_entry.provider_label or source_entry.provider,
            source_path=str(source_path),
            source_line_count=len(source_lines),
            target_file_id=target_file_id,
            target_file_name=source_entry.file_name
            if own_translation
            else (target_entry.file_name if target_entry else None),
            target_provider=(target_entry.provider_label or target_entry.provider)
            if target_entry
            else None,
            target_path=str(target_path) if target_path is not None else None,
            target_line_count=bilingual.split_cues if own_translation else len(target_lines),
            translated_line_count=sum(pair.presentation.has_answer(line) for line in source_lines),
            used_translation=used_translation,
            target_alignment=[chosen] if chosen else [],
            target_clock_unverified=bool(target_lines)
            and not pair.presentation.offset_corroborated,
            subtitle_checks=checks,
        )

        runtime = PreparedRuntime(
            session_mode="subtitle_pair",
            target_lines=target_lines,
            feature_id=effective_feature_id,
            source_candidates=[
                SourceSubtitleCandidate(
                    result_id=source_file_id,
                    file_name=source_entry.file_name,
                    provider=source_entry.provider_label or source_entry.provider,
                    language=source_entry.language,
                    path=str(source_path),
                    pair=pair,
                )
            ],
        )
        warnings = []
        if session.source_language_mode != "exact":
            warnings.append(
                "Using a Chinese-family source subtitle fallback because no exact source language match was available."
            )
        # Before the commit: once the session is published, engine setup may begin
        # and must find this start to end it.
        warming = self._warmup.start()
        await self._commit_prepare(session, runtime, "Session prepared.", " ".join(warnings))
        prepared = asdict(session)
        if self._is_waiting_to_start(runtime, warming):
            self._engine_check = asyncio.create_task(
                self._warn_without_translation(runtime, warming)
            )
            self._comparison = asyncio.create_task(self._compare_targets(session, runtime, carried))
        await self._start_prefill(pair, expected_runtime=runtime, warming=warming)
        return prepared

    def _drop_comparison(self) -> None:
        if self._comparison is not None:
            self._comparison.cancel()
            self._comparison = None

    async def _compare_targets(
        self, session: PreparedSession, runtime: PreparedRuntime, carried: list[str]
    ) -> None:
        """Report target files that would leave the model less to write than the chosen one."""
        chosen = next(iter(session.target_alignment), None)
        if chosen is None or not chosen.unpaired_cues:
            return
        weighed = await weigh_rivals(
            chosen,
            self._rival_targets(session.feature_id, chosen.result_id),
            lambda entry: self._downloads.get(entry, self._aggregator.download),
            runtime.source_candidates[0].pair.source_lines,
            carried,
        )
        async with self._lock:
            if self._state.prepared_session is not session:
                return
            # In place: a Start that is under way holds this same session.
            session.target_alignment = weighed
        await self._emit_app_state()

    async def _warn_without_translation(
        self, runtime: PreparedRuntime, warming: asyncio.Task[str]
    ) -> None:
        """Say that gaps stay blank, once the engine turns out not to start."""
        warning = await asyncio.shield(warming)
        if not warning:
            return
        async with self._lock:
            if self._prepared_runtime is not runtime or warning in self._state.warning_message:
                return
            self._state.warning_message = " ".join(
                filter(None, (self._state.warning_message, warning))
            )
        await self._emit_app_state()

    def _fetch_likely_targets(self, feature_id: str) -> None:
        """Download the top of the target list while the viewer reads it.

        A provider with a small daily allowance is left out: these are files the
        viewer may not pick.
        """
        in_language = self._results_in(feature_id, self._state.target_language)
        for entry in likely_choices(in_language):
            if not self._aggregator.has_small_allowance(entry.provider):
                self._downloads.start(entry, self._aggregator.download)

    async def _prepare_auto_candidate_session(self, feature_id: str | None) -> dict[str, object]:
        if feature_id is None:
            raise ValueError("Select a matched title before preparing an automatic session.")
        feature = self._find_search_match(feature_id)
        if feature is None:
            raise ValueError("Selected title was not found in the current search matches.")
        if self._search_catalog is None:
            raise ValueError("These results are out of date. Search again to pick a title.")

        source_entries = self._candidate_results_for_feature(
            feature_id,
            self._state.source_language,
            AUTO_SOURCE_CANDIDATE_LIMIT,
        )
        target_entries = self._candidate_results_for_feature(
            feature_id,
            self._state.target_language,
            AUTO_TARGET_CANDIDATE_LIMIT,
        )
        target_entry = target_entries[0] if target_entries else None
        if not source_entries:
            return await self._prepare_ocr_fallback_session(
                feature_id, target_entry.result_id if target_entry else None
            )

        total_downloads = len(source_entries) + (1 if target_entry is not None else 0)
        await self._begin_prepare(
            feature_id,
            None,
            target_entry.result_id if target_entry else None,
            AppProgress(
                stage="download",
                message="Downloading subtitle candidates...",
                current=0,
                total=total_downloads,
            ),
        )

        downloaded = 0
        source_candidates: list[SourceSubtitleCandidate] = []
        checks: list[SubtitleCheck] = []
        target_path: Path | None = None
        target_lines = []

        for entry in source_entries:
            source_path = await self._downloads.get(entry, self._aggregator.download)
            downloaded += 1
            await self._set_progress(
                "download",
                "Downloaded source subtitle candidates.",
                downloaded,
                total_downloads,
            )
            source_lines = load_subtitle_file(source_path, checks=checks)
            # Every candidate gets the same reading a manually chosen source
            # does: one language per cue before anything else looks at it,
            # and its own translation kept where it carries one.
            split_bilingual(source_lines, self._state.source_language, self._state.target_language)
            source_candidates.append(
                SourceSubtitleCandidate(
                    result_id=entry.result_id,
                    file_name=entry.file_name,
                    provider=entry.provider_label or entry.provider,
                    language=entry.language,
                    path=str(source_path),
                    pair=SubtitlePair(source_lines=source_lines),
                )
            )

        if target_entry is not None:
            target_path = await self._aggregator.download(target_entry)
            downloaded += 1
            await self._set_progress(
                "download", "Downloaded target subtitles.", downloaded, total_downloads
            )
            target_lines = load_subtitle_file(target_path, checks=checks)
            for candidate in source_candidates:
                candidate.pair = align_subtitles(candidate.pair.source_lines, target_lines)
        # A candidate that answered itself needs the model no more than a
        # paired target file does.
        answered = any(
            line.translated
            for candidate in source_candidates
            for line in candidate.pair.source_lines
        )
        engine_warning = await prepare_session_translation(
            required=not target_lines and not answered
        )

        title = str(feature.get("displayLabel") or feature.get("title") or self._state.title)
        primary_source = source_entries[0]
        session = PreparedSession(
            session_id=uuid4().hex[:8],
            title=title,
            source_language=self._state.source_language,
            target_language=self._state.target_language,
            resolved_source_language=primary_source.language,
            source_language_mode=source_language_mode(
                self._state.source_language, primary_source.language
            ),
            session_mode="auto_candidates",
            target_match_mode=target_mode("auto_candidates", bool(target_lines)),
            feature_id=feature_id,
            source_file_id=None,
            source_file_name=None,
            source_summary=f"{len(source_candidates)} source candidates",
            source_provider=", ".join(
                dict.fromkeys(candidate.provider for candidate in source_candidates)
            ),
            source_path=None,
            source_line_count=sum(
                len(candidate.pair.source_lines) for candidate in source_candidates
            ),
            target_file_id=target_entry.result_id if target_entry else None,
            target_file_name=target_entry.file_name if target_entry else None,
            target_provider=(target_entry.provider_label or target_entry.provider)
            if target_entry
            else None,
            target_path=str(target_path) if target_path is not None else None,
            target_line_count=len(target_lines),
            translated_line_count=sum(
                1
                for candidate in source_candidates
                for line in candidate.pair.source_lines
                if candidate.pair.presentation.has_answer(line)
            ),
            used_translation=not bool(target_lines),
            source_candidate_count=len(source_candidates),
            target_candidate_count=len(target_entries),
            target_clock_unverified=bool(target_lines)
            and any(
                not candidate.pair.presentation.offset_corroborated
                for candidate in source_candidates
            ),
            subtitle_checks=checks,
        )

        runtime = PreparedRuntime(
            session_mode="auto_candidates",
            target_lines=target_lines,
            feature_id=feature_id,
            source_candidates=source_candidates,
        )
        warnings = []
        if session.source_language_mode != "exact":
            warnings.append(
                "Using Chinese-family source subtitle candidates because no exact source language match was available."
            )
        if target_entry is None:
            warnings.append(
                "No target subtitle matched the requested language. The session will translate matched source lines live."
            )
        if engine_warning:
            warnings.append(engine_warning)
        await self._commit_prepare(
            session, runtime, "Automatic subtitle session prepared.", " ".join(warnings)
        )
        return asdict(session)

    async def _prepare_ocr_fallback_session(
        self,
        feature_id: str | None,
        target_file_id: str | None,
    ) -> dict[str, object]:
        feature = self._find_search_match(feature_id) or {}
        if feature_id is not None and not feature:
            raise ValueError("Selected title was not found in the current search matches.")

        target_entry = self._selected_target(target_file_id, feature_id)
        await self._begin_prepare(
            feature_id,
            None,
            target_file_id,
            AppProgress(
                stage="prepare", message="Preparing OCR fallback session...", current=0, total=1
            ),
        )

        await prepare_session_translation(required=True)
        self._require_current_prepare()

        checks: list[SubtitleCheck] = []
        target_path: Path | None = None
        target_lines = []
        if target_entry is not None:
            target_path = await self._aggregator.download(target_entry)
            target_lines = load_subtitle_file(target_path, checks=checks)

        title = str(feature.get("displayLabel") or feature.get("title") or self._state.title)
        session = PreparedSession(
            session_id=uuid4().hex[:8],
            title=title,
            source_language=self._state.source_language,
            target_language=self._state.target_language,
            resolved_source_language=self._state.source_language,
            source_language_mode="exact",
            session_mode="ocr_fallback",
            target_match_mode=target_mode("ocr_fallback", bool(target_lines)),
            source_summary="On-screen OCR",
            feature_id=feature_id,
            target_file_id=target_file_id,
            target_file_name=target_entry.file_name if target_entry else None,
            target_provider=(target_entry.provider_label or target_entry.provider)
            if target_entry
            else None,
            target_path=str(target_path) if target_path is not None else None,
            target_line_count=len(target_lines),
            used_translation=True,
            subtitle_checks=checks,
        )

        runtime = PreparedRuntime(
            session_mode="ocr_fallback",
            target_lines=target_lines,
            feature_id=feature_id,
        )
        await self._commit_prepare(
            session,
            runtime,
            "OCR fallback session prepared.",
            "No source subtitle matched the requested language. The session will use OCR plus live AI translation.",
        )
        return asdict(session)

    def _ready_to_start(
        self, session_id: str | None, start_generation: int | None
    ) -> tuple[PreparedSession, PreparedRuntime]:
        if start_generation is not None and start_generation != self._start_generation:
            raise RuntimeError("This start was interrupted. Press Start again.")
        if self._state.status == "stopping":
            raise RuntimeError("Wait for the session to finish stopping.")
        if self._translation_setup:
            raise RuntimeError("Wait for translation acceleration setup to finish.")
        if (
            self._prepare_owner is not None
            or self._prepared_runtime is None
            or self._state.prepared_session is None
        ):
            raise ValueError("Prepare a session before starting sync.")
        if session_id and session_id != self._state.prepared_session.session_id:
            raise ValueError("Prepared session does not match the requested session ID.")
        if self._sync_task and not self._sync_task.done():
            raise RuntimeError("A session is already running.")
        if len(self.config.capture_region) != 4 or self.config.capture_region[2] <= 0:
            raise ValueError("Select the capture region before starting sync.")
        return self._state.prepared_session, self._prepared_runtime

    async def start_session(
        self, session_id: str | None = None, start_generation: int | None = None
    ) -> dict[str, object]:
        logger.info("Start session: session_id=%s", session_id)
        log_event("session.start.requested", layer="backend", session_id=session_id)
        prepared, runtime = self._ready_to_start(session_id, start_generation)
        self._starts_requested += 1
        config = self.config
        generation = self._start_generation

        def check_selection() -> None:
            if (
                self._state.prepared_session is not prepared
                or self._prepared_runtime is not runtime
                or self._start_generation != generation
            ):
                raise ValueError("Subtitles changed. Start the newly prepared session.")
            self._ready_to_start(session_id, generation)

        async with engine.translation_use():
            resolution = await prepare_ocr(
                config.ocr_source,
                config.ocr_engine,
                prefer_windows=not runtime.source_candidates,
                refresh_packs=True,
            )
            if not resolution.available:
                raise OcrUnavailableError(resolution.warning_message)
            self._drop_comparison()
            await self._stop_prefill()
            check_selection()
            warning = resolution.warning_message
            if self._warmup.unfinished or engine.translation_was_released():
                # Through the shared start, which engine setup knows to end.
                warming = self._warmup.start()
                await asyncio.wait({warming})
                check_selection()
                warning = await restore_session_translation(runtime, warning, warming)
            async with self._lock:
                check_selection()
                self._state.status = "running"
                followed = runtime.source_candidates or runtime.target_lines
                self._state.subtitle_match = "matching" if followed else "translating"
                self._state.error_message = ""
                self._state.warning_message = warning
                self._state.progress = AppProgress(
                    stage="sync", message=_running_message(runtime), current=1, total=1
                )
                self._sync_task = start_session_task(
                    self._run_sync_loop(runtime, replace(config, ocr_engine=resolution.engine)),
                    config,
                    resolution,
                    prefer_windows=not runtime.source_candidates,
                )
        self.watch_history.record(self.state_snapshot())
        log_event(
            "ocr.engine.ready",
            layer="backend",
            session_id=prepared.session_id,
            data={"requested": config.ocr_engine, "engine": resolution.engine},
        )
        await self._emit_app_state()
        await self._emit_app_progress()

        return {"status": self._state.status}

    def _editable_session(self, session_id: str) -> tuple[PreparedSession, PreparedRuntime]:
        session, runtime = self._state.prepared_session, self._prepared_runtime
        if session is None or runtime is None or session.session_id != session_id:
            raise ValueError("The prepared session changed. Reopen the subtitle editor.")
        if self._state.status not in {"idle", "error"} or (
            self._sync_task and not self._sync_task.done()
        ):
            raise RuntimeError("Stop sync and finish preparing before editing subtitles.")
        return session, runtime

    def read_subtitle_editor(self, session_id: str) -> dict[str, object]:
        return editor_files(*self._editable_session(session_id))

    async def save_subtitle_edits(self, body: SaveEdits) -> PreparedSession:
        from meocosub2.config import default_config_path

        self._editable_session(body.sessionId)
        await self._stop_prefill()
        async with self._lock:
            session, runtime = self._editable_session(body.sessionId)
            directory = (
                (self._config_path or default_config_path()).parent / "subtitles" / "corrected"
            )
        with stage_tracks(session, runtime, body, directory) as (updated, rebuilt):
            engine_warning = await prepare_session_translation(required=updated.used_translation)
            async with self._lock:
                self._editable_session(body.sessionId)
                validate_revisions(track_paths(session, runtime), body.revisions)
                config = replace(self.config, sync_bias_ms=0)
                save_config(config, self._config_path)
                self._prepared_runtime = rebuilt
                self._state.prepared_session = updated
                self.config = config
                self._state.gap_fill = None
                self._state.last_subtitle = ""
                self._state.status = "idle"
                self._state.error_message = ""
                self._state.warning_message = engine_warning
                self._state.progress = AppProgress(
                    stage="ready",
                    message="Corrected subtitles ready. Playback offset reset.",
                    current=1,
                    total=1,
                )
        await self._emit_app_state()
        await self._emit_app_event("subtitle", {"text": "", "source": MATCHED})
        if not engine_warning and len(rebuilt.source_candidates) == 1:
            pair = rebuilt.source_candidates[0].pair
            await self._start_prefill(pair, expected_runtime=rebuilt)
        return updated

    async def stop_session(self) -> dict[str, object]:
        self._start_generation += 1
        logger.info("Stop session requested")
        log_event("session.stop.requested", layer="backend")
        task = self._sync_task
        if task is None or task.done():
            async with self._lock:
                self._state.status = "idle"
                self._state.last_subtitle = ""
                self._state.progress = AppProgress()
                self._recount_gaps()
            await self._emit_app_state()
            await self._emit_app_event("subtitle", {"text": "", "source": MATCHED})
            return {"status": self._state.status}

        async with self._lock:
            self._state.status = "stopping"
            self._state.progress = AppProgress(
                stage="stopping", message="Stopping session...", current=0, total=1
            )
        await self._emit_app_state()
        await self._emit_app_progress()

        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            self._sync_task = None

        async with self._lock:
            self._state.status = "idle"
            self._state.last_subtitle = ""
            self._state.progress = AppProgress()
            self._recount_gaps()
        await self._emit_app_state()
        await self._emit_app_event("subtitle", {"text": "", "source": MATCHED})
        return {"status": self._state.status}

    def _recount_gaps(self) -> None:
        """Read the gaps still unanswered off the lines themselves.

        The session's own filler writes onto the same lines and reports nothing,
        so the count the prep card comes back to after a stop would otherwise
        still be the one the fill-ahead pass left behind. Caller holds the lock.
        """
        runtime = self._prepared_runtime
        current = self._state.gap_fill
        if runtime is None or current is None or len(runtime.source_candidates) != 1:
            return
        pair = runtime.source_candidates[0].pair
        remaining = len(unanswered(pair.source_lines, pair.presentation.has_answer))
        self._state.gap_fill = replace(current, filled=current.total - remaining, active=False)

    def _make_debug_broadcast(self) -> Callable[[dict[str, object]], Awaitable[None]]:
        async def cb(data: dict[str, object]) -> None:
            await self._emit_app_event("debug", {"data": data})

        return cb

    async def broadcast_overlay_subtitle(self, subtitle_text: str, source: str = MATCHED) -> None:
        """Put a line on the plate, saying whether it came from a file or the model."""
        async with self._lock:
            self._state.last_subtitle, self._state.last_subtitle_source = subtitle_text, source
        await self._emit_app_event("subtitle", {"text": subtitle_text, "source": source})

    async def _report_match(self, state: MatchState) -> None:
        self._state.subtitle_match = state
        await self._emit_app_state()

    async def shutdown(self) -> None:
        self._prepare_owner = None
        self._drop_comparison()
        self._downloads.clear()
        await self._stop_prefill()
        await self._warmup.stop()
        task = self._sync_task
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    def _is_waiting_to_start(
        self, runtime: PreparedRuntime, warming: asyncio.Task[str] | None
    ) -> bool:
        return (
            self._prepared_runtime is runtime
            and self._state.status == "idle"
            and self._prepare_owner is None
            and not self._translation_setup
            and not (warming is not None and warming.cancelled())
        )

    async def _start_prefill(
        self,
        pair: SubtitlePair,
        *,
        expected_runtime: PreparedRuntime | None = None,
        warming: asyncio.Task[str] | None = None,
    ) -> None:
        """Use idle engine time to prepare the target or fill a partially covered track."""
        has_answer = pair.presentation.has_answer
        if pair.source_translation is None and not any(map(has_answer, pair.source_lines)):
            return
        gaps = len(unanswered(pair.source_lines, has_answer))
        if not gaps:
            return
        async with self._lock:
            if self._translation_setup or (
                expected_runtime is not None
                and not self._is_waiting_to_start(expected_runtime, warming)
            ):
                return
            self._state.gap_fill = GapFillProgress(filled=0, total=gaps, active=True)
        # Registered before the state saying it is running is published, and it
        # cancels whatever it replaces in the same step. A target chosen, or
        # Start pressed, during that broadcast would otherwise find no task to
        # stop; and two target picks can be in flight at once, where overwriting
        # the handle without cancelling would leave the earlier fill running
        # untracked, holding the engine's one slot for a file nobody chose.
        previous = self._prefill_task
        self._prefill_task = asyncio.create_task(self._run_prefill(pair, warming))
        if previous is not None and not previous.done():
            previous.cancel()
            with suppress(asyncio.CancelledError):
                await previous
        await self._emit_app_state()

    @engine.translation_use()
    async def _run_prefill(self, pair: SubtitlePair, warming: asyncio.Task[str] | None) -> None:
        try:
            if warming is not None and await asyncio.shield(warming):
                await self._prefill_finished(unavailable=True)
                return
            await fill_before_the_session(pair, self.config, self._report_prefill)
        except asyncio.CancelledError:
            # The state is settled by whoever cancelled, which can await this
            # task where a callback running under cancellation could not.
            raise
        except Exception:
            # Nothing is blocked by this: the session still plays off the target
            # file, and its own filler meets the same engine and says so there.
            logger.exception("Answering the target file's gaps before the session failed")
        await self._prefill_finished()

    async def _report_prefill(self, filled: int) -> None:
        async with self._lock:
            current = self._state.gap_fill
            if self._prefill_task is not asyncio.current_task() or current is None:
                return
            self._state.gap_fill = replace(current, filled=filled)
        await self._emit_app_state()

    async def _prefill_finished(self, *, unavailable: bool = False) -> None:
        """Say this pass is over, unless a later preparation has taken over.

        A fill that ends after being replaced is reporting on a file the app has
        moved on from; letting it publish would say the current fill had stopped.
        """
        async with self._lock:
            if self._prefill_task is not asyncio.current_task():
                return
            self._prefill_task = None
            if unavailable:
                self._state.gap_fill = None
            elif self._state.gap_fill is not None:
                self._state.gap_fill = replace(self._state.gap_fill, active=False)
        await self._emit_app_state()

    async def _stop_prefill(self) -> None:
        task = self._prefill_task
        self._prefill_task = None
        if task is None or task.done():
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        async with self._lock:
            if self._prefill_task is None and self._state.gap_fill is not None:
                self._state.gap_fill = replace(self._state.gap_fill, active=False)
        await self._emit_app_state()

    @engine.translation_use()
    async def _run_sync_loop(self, runtime: PreparedRuntime, config: AppConfig) -> None:
        self._live = live = LiveSession(runtime, config, lambda: self.config)
        try:
            await live.run(
                self.broadcast_overlay_subtitle,
                self._report_match,
                self._make_debug_broadcast() if config.debug_mode else None,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            runtime_diagnostics.failed("SESSION_FAILED")
            await self._set_error(str(exc))
        finally:
            if self._live is live:
                self._live = None
            if self._sync_task is asyncio.current_task():
                self._sync_task = None

    async def change_target_language(self, code: str) -> dict[str, object]:
        """Translate the running session into another language.

        The lines on screen and the place in their file stay as they are. The old
        language stays on the plate until the new one is ready.
        """
        language = subtitle_code(code)
        task, live = self._sync_task, self._live
        prepared, runtime = self._state.prepared_session, self._prepared_runtime
        if live is None or prepared is None or runtime is None or self._state.status != "running":
            raise RuntimeError("Start a session before changing its language.")
        check_target(language, prepared.source_language)
        # A later choice, or a stop, wins over one that is still being prepared.
        self._language_choice = choice = object()
        log_event("session.language.requested", layer="backend", language=language)
        live.languages[subtitle_code(prepared.target_language)] = Changed(prepared, runtime)
        changed = live.languages.get(language)
        warning = await prepare_session_translation(required=False)
        if changed is None:
            entry = await self._target_in(language, prepared.feature_id)
            target = await fetch_target(entry, language, self._aggregator)
            changed = await asyncio.to_thread(in_language, prepared, runtime, language, target)
        if warning and changed.session.used_translation:
            raise TranslationError(warning)
        async with self._lock:
            if self._sync_task is not task or self._language_choice is not choice:
                raise RuntimeError("The session changed before the new language was ready.")
            config = replace(self.config, target_language=language)
            save_config(config, self._config_path)
            self.config = config
            self._prepared_runtime = changed.runtime
            self._state.prepared_session = changed.session
            self._state.target_language = language
            self._state.selected_target_file_id = changed.session.target_file_id
            self._state.gap_fill = None
            self._state.warning_message = warning
            self._state.progress = AppProgress(
                stage="sync", message=_running_message(changed.runtime), current=1, total=1
            )
            if not runtime.source_candidates:
                followed = changed.runtime.target_lines
                self._state.subtitle_match = "matching" if followed else "translating"
            live.change_language(changed.runtime, language)
        await self._emit_app_state()
        return {
            "language": language,
            "targetFileId": changed.session.target_file_id,
            "usesFile": changed.session.translated_line_count > 0
            or bool(changed.runtime.target_lines),
        }

    async def _target_in(
        self, language: str, feature_id: str | None
    ) -> AggregatedSubtitleResult | None:
        """The best file for the title being watched, searching if none is known yet."""
        match = self._search_catalog.find_match(feature_id) if self._search_catalog else None
        if match is None:
            return None
        known = self._candidate_results_for_feature(match.id, language, 1)
        languages = expand_search_languages(language, language)
        if not known and not await self._list_files(match, languages):
            return None
        return next(iter(self._candidate_results_for_feature(match.id, language, 1)), None)

    def _catalog_result(self, result_id: str | None) -> AggregatedSubtitleResult | None:
        return self._search_catalog.find_result(result_id) if self._search_catalog else None

    def _selected_target(
        self, file_id: str | None, feature_id: str | None
    ) -> AggregatedSubtitleResult | None:
        if file_id is None:
            return None
        entry = self._catalog_result(file_id)
        if entry is None:
            raise ValueError(
                "Selected target subtitle was not found in the current search results."
            )
        if entry.match_id != feature_id:
            raise ValueError("Selected target subtitle does not belong to the chosen title.")
        return entry

    def _find_search_match(self, feature_id: str | None) -> dict[str, object] | None:
        if feature_id is None:
            return None
        for item in self._state.search_matches:
            if str(item.get("matchId") or item.get("id") or "") == str(feature_id):
                return item
        return None

    def _results_in(self, feature_id: str, language: str) -> list[AggregatedSubtitleResult]:
        return [
            result
            for result in (self._search_catalog.results if self._search_catalog else [])
            if str(result.match_id) == str(feature_id)
            and source_result_matches_requested_language(language, result.language)
        ]

    def _candidate_results_for_feature(
        self,
        feature_id: str,
        language: str,
        limit: int,
    ) -> list[AggregatedSubtitleResult]:
        matches = self._results_in(feature_id, language)
        requested = subtitle_code(language)
        matches.sort(
            key=lambda result: (
                subtitle_code(result.language) != requested,
                result.provider_rank,
                -result.match_score,
                -result.download_count,
                result.result_id,
            )
        )
        return matches[:limit]

    def _rival_targets(
        self, feature_id: str | None, chosen_id: str
    ) -> Iterator[AggregatedSubtitleResult]:
        if feature_id is None:
            return
        candidates = self._candidate_results_for_feature(
            feature_id, self._state.target_language, TARGET_ALIGNMENT_SAMPLE + 1
        )
        rivals = (
            entry
            for entry in candidates
            if entry.result_id != chosen_id
            and advice_is_worth_a_download(self._aggregator.downloads_remaining(entry.provider))
        )
        yield from islice(rivals, TARGET_ALIGNMENT_SAMPLE)

    async def _set_progress(self, stage: str, message: str, current: int, total: int) -> None:
        async with self._prepare_write():
            self._state.progress = AppProgress(
                stage=stage, message=message, current=current, total=total
            )
        await self._emit_app_progress()
        self._require_current_prepare()

    async def _set_error(self, message: str, *, preparing: bool = False) -> None:
        async with self._lock:
            if preparing:
                self._require_current_prepare()
            self._state.status = "error"
            self._state.error_message = message
            self._state.warning_message = ""
            self._state.progress = AppProgress()
        await self._emit_app_state()
        if preparing:
            self._require_current_prepare()
        await self._emit_app_event("error", {"message": message})

    async def _emit_app_state(self) -> None:
        await self._emit_app_event("state", {"state": self.state_snapshot()})

    async def _emit_app_progress(self) -> None:
        await self._emit_app_event("progress", {"progress": asdict(self._state.progress)})


def _running_message(runtime: PreparedRuntime) -> str:
    """What the running session is doing, in the viewer's terms."""
    if not runtime.source_candidates:
        return "Reading the screen and translating on this device."
    if runtime.needs_live_translation:
        return "Matching downloaded subtitles, translating new lines on this device."
    return "Matching downloaded subtitles."


def _should_hydrate_season_neighbors(work: AggregatedWork | None, season: int) -> bool:
    if work is None or season <= 0:
        return False
    season_item = next((item for item in work.seasons if item.season_number == season), None)
    if season_item is None:
        return False
    skeletons = [
        episode
        for episode in season_item.episodes
        if episode.episode is not None and episode.match_id.startswith("skeleton:")
    ]
    return len(skeletons) > 1
