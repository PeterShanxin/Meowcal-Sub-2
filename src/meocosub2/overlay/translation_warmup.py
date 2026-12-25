"""Start the translation engine before the session that will use it.

A cold start loads a model of about a gigabyte, and the engine is released after a
few idle minutes, so most preparations would otherwise begin with one.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress

from meocosub2.live_translation import prepare_session_translation


class TranslationWarmup:
    def __init__(self) -> None:
        self._task: asyncio.Task[str] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> asyncio.Task[str]:
        """The start under way, or a new one. It answers with a warning if the engine cannot run."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(prepare_session_translation(required=False))
        return self._task

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
