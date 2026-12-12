"""Idle lifetime of the HY-MT worker shared by preparation and live translation."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import Future
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Timer
from time import monotonic
from typing import Any

from meocosub2.core_client import CoreClient
from meocosub2.core_protocol import CoreTimeoutError

logger = logging.getLogger(__name__)
WARM_IDLE_SECONDS = 5 * 60


class TranslationIdle:
    def __init__(self, close: Callable[[], None]) -> None:
        self._close = close
        self._lock = threading.Lock()
        self._owners = 0
        self._readers = 0
        self._deadline: float | None = None
        self._timer: Timer | None = None
        self._closing: Future[None] | None = None
        self._stopped = False

    def _enter(self, active: bool) -> Future[None] | None:
        with self._lock:
            if active:
                self._owners += 1
                self._deadline = None
                self._cancel_timer()
            else:
                self._readers += 1
            return self._closing

    def _leave(self, active: bool) -> None:
        with self._lock:
            if active:
                self._owners -= 1
                if not self._owners:
                    self._deadline = monotonic() + WARM_IDLE_SECONDS
            else:
                self._readers -= 1
            if (
                self._deadline is not None
                and not self._readers
                and not self._timer
                and not self._stopped
            ):
                timer = Timer(max(0, self._deadline - monotonic()), lambda: self._expire(timer))
                timer.daemon = True
                self._timer = timer
                timer.start()

    @contextmanager
    def request(self, method: str, timeout_s: float) -> Iterator[float]:
        if method == "shutdown":
            # The idle closer itself sends this request.
            yield timeout_s
            return
        active = method != "status"
        closing = self._enter(active)
        try:
            if closing is not None:
                deadline = monotonic() + timeout_s
                try:
                    closing.result(timeout=timeout_s)
                except TimeoutError as error:
                    raise CoreTimeoutError(
                        "CLIENT_TIMEOUT", f"Core {method} waited for idle shutdown"
                    ) from error
                timeout_s = deadline - monotonic()
                if timeout_s <= 0:
                    raise CoreTimeoutError(
                        "CLIENT_TIMEOUT", f"Core {method} waited for idle shutdown"
                    )
            yield timeout_s
        finally:
            self._leave(active)

    @asynccontextmanager
    async def use(self) -> AsyncIterator[None]:
        closing = self._enter(True)
        try:
            if closing is not None:
                await asyncio.shield(asyncio.wrap_future(closing))
            yield
        finally:
            self._leave(True)

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _expire(self, timer: Timer) -> None:
        with self._lock:
            if self._timer is not timer:
                return
            self._timer = None
            if self._readers:
                return
            self._deadline = None
            self._closing = closing = Future()
        try:
            self._close()
        except Exception:
            logger.exception("Could not release idle local translation")
        finally:
            with self._lock:
                self._closing = None
            closing.set_result(None)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._cancel_timer()
            closing = self._closing
        if closing is not None:
            closing.result()


class TranslationCoreClient(CoreClient):
    def __init__(self, executable: Path, idle: TranslationIdle) -> None:
        super().__init__(executable)
        self._idle = idle
        self.backend_status = ("unknown", False)

    def _request_sync(
        self, method: str, params: dict[str, Any], *, timeout_s: float, **options: Any
    ) -> dict[str, Any]:
        # The worker can still be draining a completion after its asyncio caller was cancelled.
        with self._idle.request(method, timeout_s) as remaining:
            result = super()._request_sync(method, params, timeout_s=remaining, **options)
            if method in {"ready", "status"}:
                self.backend_status = (
                    (
                        str(result.get("acceleration") or "unknown"),
                        result.get("cpuLocked") is True,
                    )
                    if result.get("ready") is True
                    else ("unknown", False)
                )
            return result
