"""Which subtitle sources could be reached lately."""

from __future__ import annotations

import time

import httpx

#: Failures to connect at all before a provider is left out of the next searches.
CONNECT_FAILURES_BEFORE_SKIP = 2

#: How long to leave it out before dialling it again.
PROVIDER_SKIP_COOLDOWN_S = 300.0


class ProviderAvailability:
    """Stops dialling a provider whose host has just proved unreachable.

    Browsing a series runs a lookup per season and per episode, and each one paid
    the full connect timeout for a provider that could not be reached at all. Only
    a failure to connect counts: an error response, a rate limit or a slow read all
    mean the host is answering, so it is still worth asking.
    """

    def __init__(self) -> None:
        self._failures: dict[str, int] = {}
        self._skip_until: dict[str, float] = {}

    def reset(self) -> None:
        self._failures.clear()
        self._skip_until.clear()

    def should_skip(self, provider_code: str) -> bool:
        until = self._skip_until.get(provider_code)
        if until is None:
            return False
        if time.monotonic() >= until:
            del self._skip_until[provider_code]
            self._failures.pop(provider_code, None)
            return False
        return True

    def record_success(self, provider_code: str) -> None:
        self._failures.pop(provider_code, None)
        self._skip_until.pop(provider_code, None)

    def record_failure(self, provider_code: str, exc: Exception) -> None:
        if not isinstance(exc, httpx.ConnectTimeout | httpx.ConnectError):
            self._failures.pop(provider_code, None)
            return
        failures = self._failures.get(provider_code, 0) + 1
        self._failures[provider_code] = failures
        if failures >= CONNECT_FAILURES_BEFORE_SKIP:
            self._skip_until[provider_code] = time.monotonic() + PROVIDER_SKIP_COOLDOWN_S


provider_availability = ProviderAvailability()


class ProviderUnreachable(Exception):
    """Raised in place of dialling a provider that is in its skip window.

    The label is added by the warning formatter, so it is left out here.
    """

    def __init__(self) -> None:
        super().__init__("could not be reached.")
