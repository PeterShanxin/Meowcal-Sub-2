"""The key each subtitle site asks for, and whether the site accepts it."""

from __future__ import annotations

import asyncio
import time

import httpx

from meocosub2.config import AppConfig
from meocosub2.event_log import log_event
from meocosub2.http_timeouts import provider_timeout
from meocosub2.opensubtitles.client import BASE_URL as OPENSUBTITLES_URL
from meocosub2.subtitle_sources.assrt import API_BASE as ASSRT_URL
from meocosub2.subtitle_sources.assrt import read_answer as read_assrt_answer
from meocosub2.subtitle_sources.failures import SourceFailure, explain
from meocosub2.subtitle_sources.subdl import API_URL as SUBDL_URL
from meocosub2.subtitle_sources.subdl import read_answer as read_subdl_answer

SITE_LABELS = {"opensubtitles": "OpenSubtitles", "subdl": "SubDL", "assrt": "ASSRT"}
KEY_CHECK_DEADLINE_S = 15.0
#: Any title every catalog knows. A search is the cheapest question that needs a key.
PROBE_TITLE = "Titanic"


def saved_key(config: AppConfig, site: str) -> str:
    """The key or token the viewer saved for a site, whatever that site calls it."""
    return {
        "opensubtitles": config.opensubtitles_api_key,
        "subdl": config.subdl_api_key,
        "assrt": config.assrt_token,
    }.get(site, "")


async def check_key(site: str, key: str) -> SourceFailure | None:
    """Ask the site one question with this key. None means that the key works.

    No site is asked for a file, so the check never uses up a download. None of
    them says how many downloads are left until one is asked for.
    """
    key = key.strip()
    started = time.perf_counter()
    failure = None
    try:
        await asyncio.wait_for(_ask(site, key), KEY_CHECK_DEADLINE_S)
    except Exception as exc:
        failure = explain(site, SITE_LABELS[site], exc, key)
    log_event(
        "provider.key_check",
        layer="backend",
        provider=site,
        result=failure.kind if failure else "ok",
        error=failure.detail if failure else None,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    return failure


async def _ask(site: str, key: str) -> None:
    async with httpx.AsyncClient(timeout=provider_timeout(10.0), follow_redirects=True) as client:
        if site == "opensubtitles":
            response = await client.get(
                f"{OPENSUBTITLES_URL}/features",
                params={"query": PROBE_TITLE},
                headers={"Api-Key": key, "User-Agent": "Meowcal-Sub-2/0.1.0"},
            )
            response.raise_for_status()
            response.json()["data"]
        elif site == "subdl":
            read_subdl_answer(
                await client.get(SUBDL_URL, params={"api_key": key, "film_name": PROBE_TITLE})
            )
        else:
            read_assrt_answer(await client.get(f"{ASSRT_URL}/user/quota", params={"token": key}))
