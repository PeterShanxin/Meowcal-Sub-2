"""Session translation with recent screen context and source-file examples."""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict, deque

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.errors import TranslationError
from meocosub2.matcher import SubtitleMatcher
from meocosub2.models import PreparedRuntime
from meocosub2.names.table import NameTable
from meocosub2.translator import TranslationClient, open_translation_client

logger = logging.getLogger(__name__)

TRANSLATION_CACHE_SIZE = 64
CONTEXT_LINES = 3
# How long after a line is answered before the engine is asked about a name. The
# next line usually comes later than this, so it rarely waits for the answer.
NAME_PAUSE_S = 0.25
# Human tracks can carry a session without the optional translation engine.
_NO_ENGINE_WARNING = (
    "Local translation is not installed. Human subtitles remain available after a match, "
    "but untranslated gaps cannot be filled. Run setup from Settings to add it."
)


class LiveTranslator:
    """Caches translations, and keeps names or recent lines for the lines that follow.

    A session has one or the other. With recent lines in the prompt, HY-MT sometimes answers
    with an earlier line or with the instruction itself, and the viewer sees nothing.
    """

    def __init__(
        self,
        client: TranslationClient,
        source_language: str,
        target_language: str,
        names: NameTable | None = None,
    ) -> None:
        self._client = client
        self._source_language = source_language
        self._target_language = target_language
        self._cache: OrderedDict[tuple[str, tuple[tuple[str, str], ...]], str] = OrderedDict()
        self._context: deque[str] = deque(maxlen=CONTEXT_LINES)
        self._names = names
        self._naming: asyncio.Task[None] | None = None
        self._translating = 0

    async def translate_from_file(self, text: str, pairs: list[tuple[str, str]]) -> str:
        """Translate a line of the subtitle file, in the voice the file already uses.

        Deliberately outside the cache and the rolling context: both describe
        what has been on screen, and a cue being answered ahead of time has not.
        The pairs carry their own echo context, so none is passed here.
        """
        return await self._client.translate(
            text,
            self._source_language,
            self._target_language,
            pairs=pairs,
        )

    async def translate(self, text: str) -> str:
        names: list[tuple[str, str]] = []
        if self._names is not None:
            self._names.read(text)
            names = self._names.names_in(text)
        # A line answered before one of its names was settled is answered again.
        key = (SubtitleMatcher.normalize_text(text), tuple(names))
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        self._translating += 1
        try:
            translated = await self._client.translate(
                text,
                self._source_language,
                self._target_language,
                list(self._context) if self._names is None else None,
                names=names,
            )
        finally:
            self._translating -= 1
            self._name_in_the_pause()
        if translated:
            self._cache[key] = translated
            while len(self._cache) > TRANSLATION_CACHE_SIZE:
                self._cache.popitem(last=False)
            self._context.append(translated)
        return translated

    def _name_in_the_pause(self) -> None:
        if self._names is not None and (self._naming is None or self._naming.done()):
            self._naming = asyncio.create_task(self._settle_names(self._names))

    async def _settle_names(self, names: NameTable) -> None:
        """Ask what the model calls each new name while no line is waiting for it."""
        while (request := names.next_request()) is not None:
            await asyncio.sleep(NAME_PAUSE_S)
            if self._translating:
                return  # The end of that translation starts this again.
            try:
                answer = await self._client.translate(
                    request.sentence, self._source_language, self._target_language
                )
            except Exception as error:
                # Lines still translate without the name, and report a broken engine themselves.
                logger.warning("A name could not be settled (%s)", type(error).__name__)
                answer = ""
            names.settle(request, answer)

    async def close(self) -> None:
        if self._naming is not None:
            self._naming.cancel()
            await asyncio.gather(self._naming, return_exceptions=True)
        await self._client.close()


async def prepare_session_translation(*, required: bool) -> str:
    """Warm local translation before the first subtitle needs it.

    Where a human track can carry the session, return a warning if the
    engine cannot start. Sessions that depend on local translation need
    the startup error to propagate.
    """
    try:
        await engine.ensure_ready()
    except (engine.EngineStartError, engine.EngineInstallError) as exc:
        if required:
            raise TranslationError(str(exc)) from exc
        logger.warning("Preparing without local translation: %s", exc)
        return _NO_ENGINE_WARNING
    return ""


async def restore_session_translation(
    runtime: PreparedRuntime, ocr_warning: str, warming: asyncio.Task[str]
) -> str:
    """Settle a session that starts after `warming`, which has ended, tried to start the engine."""
    has_file_answer = bool(runtime.target_lines) or any(
        line.translated
        for candidate in runtime.source_candidates
        for line in candidate.pair.source_lines
    )
    required = not runtime.source_candidates or not has_file_answer
    warning = "" if warming.cancelled() else warming.result()
    if warming.cancelled() or (warning and required):
        warning = await prepare_session_translation(required=required)
    return " ".join(filter(None, (ocr_warning, warning)))


async def open_live_translator(
    config: AppConfig, runtime: PreparedRuntime | None = None
) -> tuple[TranslationClient, LiveTranslator]:
    """Open the translator, with a name table for a session that has no source file.

    A source file already shows the model its neighbouring answers.
    """
    client = await open_translation_client(config)
    source, target = config.source_language, config.target_language
    names = None
    if runtime is not None and not runtime.source_candidates:
        names = NameTable.for_languages(source, target)
    return client, LiveTranslator(client, source, target, names)
