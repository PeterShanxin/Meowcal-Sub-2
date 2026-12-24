"""Why a site refused, where its answer says so and the HTTP status does not."""

from __future__ import annotations

import re

import httpx

from meocosub2.subtitle_sources.failures import FailureKind

# ASSRT answers a refused request with a code of its own under HTTP 200.
ASSRT_REFUSALS: dict[object, FailureKind] = {
    101: "short",
    20000: "key",
    20001: "key",
    20900: "missing",
    # The allowance is counted by the minute, so waiting is all it takes.
    30900: "busy",
}


def subdl_refusal(reason: str) -> FailureKind | None:
    """What SubDL means. Its wording is the only sign of it."""
    if re.search(r"rate limit|too many", reason, re.IGNORECASE):
        return "busy"
    if "limit" in reason.casefold():
        return "limit"
    if re.search(r"(?:\b|_)key\b", reason, re.IGNORECASE):
        return "key"
    return None


def error_body(response: httpx.Response) -> dict[str, object]:
    """The JSON under an error status, or nothing when there is none."""
    if response.is_success:
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
