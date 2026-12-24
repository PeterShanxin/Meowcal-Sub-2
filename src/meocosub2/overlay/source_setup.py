"""Setting up a subtitle site: whether its key works, and why it failed last."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from meocosub2.subtitle_sources.aggregator import provider_availability
from meocosub2.subtitle_sources.failures import recent_failures
from meocosub2.subtitle_sources.site_keys import check_key


class CheckKeyBody(BaseModel):
    site: Literal["opensubtitles", "subdl", "assrt"]
    key: str = Field(min_length=1, max_length=512)


router = APIRouter()
# A corrected key can be answered before the one it replaced.
_newest_check: dict[str, object] = {}


@router.post("/api/sources/check")
async def check_source_key(body: CheckKeyBody) -> dict[str, dict[str, str] | None]:
    this_check = _newest_check[body.site] = object()
    failure = await check_key(body.site, body.key)
    if _newest_check[body.site] is not this_check:
        return {"failure": failure.payload() if failure else None}
    if failure is None:
        # The site just answered, so the next search must not skip it.
        provider_availability.record_success(body.site)
        recent_failures.pop(body.site, None)
    else:
        recent_failures[body.site] = failure
    return {"failure": failure.payload() if failure else None}


@router.get("/api/sources/failures")
def list_source_failures() -> list[dict[str, str]]:
    return [failure.payload() for failure in recent_failures.values()]


async def refuse_malformed_request(_request: Request, _error: Exception) -> JSONResponse:
    """The default answer repeats what was sent, and that can hold a key."""
    return JSONResponse({"detail": "The studio sent a request it should not send."}, 422)
