"""The session on screen, whose target language can change while it runs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.live_translation import LiveTranslator, open_live_translator
from meocosub2.match_status import MatchReport
from meocosub2.models import PreparedRuntime
from meocosub2.overlay.target_language import Changed
from meocosub2.semantic import SemanticIndex
from meocosub2.sync import (
    MATCHED,
    Broadcast,
    CandidateSession,
    DebugBroadcast,
    DirectTranslationSession,
    Session,
    run_session_loop,
)


async def _open_index() -> SemanticIndex:
    return SemanticIndex(await engine.ensure_embedding_ready())


class LiveSession:
    def __init__(
        self, runtime: PreparedRuntime, config: AppConfig, settings: Callable[[], AppConfig]
    ) -> None:
        self._runtime = runtime
        self._config = config
        # The region and the offset are read from here as the viewer changes them.
        self._settings = settings
        # The languages it was in before, to go back to with their files and lines.
        self.languages: dict[str, Changed] = {}
        self._session: Session | None = None
        self._loop: asyncio.Task[None] | None = None
        self._restarting = False
        self._translators: dict[str, LiveTranslator] = {}
        self._opening = asyncio.Lock()

    async def run(
        self, broadcast: Broadcast, report: MatchReport, debug: DebugBroadcast | None
    ) -> None:
        try:
            while True:
                self._session, self._restarting = self._open(), False
                self._loop = asyncio.create_task(
                    run_session_loop(
                        self._session,
                        self._config,
                        broadcast,
                        debug_broadcast=debug,
                        region_source=lambda: tuple(self._settings().capture_region),
                        match_report=report,
                    )
                )
                try:
                    return await self._loop
                except asyncio.CancelledError:
                    task = asyncio.current_task()
                    if not self._restarting or (task is not None and task.cancelling()):
                        raise
                await broadcast("", MATCHED)
        finally:
            for translator in self._translators.values():
                await translator.close()

    def change_language(self, runtime: PreparedRuntime, language: str) -> None:
        """Answer from `runtime`, which holds the same source lines."""
        self._runtime = runtime
        self._config = replace(self._config, target_language=language)
        if isinstance(self._session, CandidateSession):
            self._session.change_answers(
                {candidate.result_id: candidate.pair for candidate in runtime.source_candidates}
            )
        elif self._loop is not None:
            # Without a source file the place on screen is found through the
            # translations, so another language starts from the next line.
            self._restarting = True
            self._loop.cancel()

    def _open(self) -> Session:
        def bias() -> int:
            return self._settings().sync_bias_ms

        if self._runtime.source_candidates:
            return CandidateSession(
                self._runtime.source_candidates,
                self._config,
                self._translator,
                _open_index,
                bias_source=bias,
            )
        return DirectTranslationSession(
            self._runtime.target_lines, self._config, self._translator, bias_source=bias
        )

    async def _translator(self) -> LiveTranslator:
        """Share one engine startup across simultaneous subtitle requests.

        One that was replaced stays open to the end, for the line it is still on.
        """
        config, runtime = self._config, self._runtime
        language = config.target_language
        async with self._opening:
            if language not in self._translators:
                _, self._translators[language] = await open_live_translator(config, runtime)
        return self._translators[language]
