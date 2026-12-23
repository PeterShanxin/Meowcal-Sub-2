"""Fetch one pinned file, continuing what an interrupted download left behind.

The partial copies stay on disk between runs, one per source: a damaged copy
never ends up inside another source's file. Nothing is kept as the finished file
until its size and SHA-256 match the manifest.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from meocosub2.engine.manifest import Artifact
from meocosub2.engine.paths import file_matches

# Bounds the wait for a connection and for the next bytes, not the transfer.
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# Requests in a row that bring nothing new before a source is left for the next.
ATTEMPTS = 4
# Below this, a request counts as bringing nothing new. A server that ignores
# Range and keeps dropping the connection would otherwise never end.
MIN_PROGRESS = 64 << 10
FIRST_RETRY_DELAY_S = 2.0


class DownloadError(RuntimeError):
    """No source delivered the file. The text is a short technical reason."""


class IntegrityError(DownloadError):
    """A whole file arrived and did not match the manifest."""


@dataclass
class _Source:
    url: str
    partial: Path
    error: str = ""

    def held(self) -> int:
        try:
            return self.partial.stat().st_size
        except FileNotFoundError:
            return 0


def _request(source: _Source, size: int, received: Callable[[int], None]) -> None:
    offset = source.held()
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with httpx.stream(
        "GET", source.url, headers=headers, timeout=TIMEOUT, follow_redirects=True
    ) as response:
        response.raise_for_status()
        resumed = response.status_code == httpx.codes.PARTIAL_CONTENT
        if resumed and response.headers.get("Content-Range") != f"bytes {offset}-{size - 1}/{size}":
            source.partial.unlink(missing_ok=True)
            return
        held = offset if resumed else 0
        with source.partial.open("ab" if resumed else "wb") as handle:
            for chunk in response.iter_bytes():
                handle.write(chunk)
                held += len(chunk)
                if held > size:
                    return
                received(held)


def _fetch(
    source: _Source,
    size: int,
    patience: int,
    received: Callable[[int], None],
    stage: Callable[[str], None],
) -> bool:
    """Whether the whole file arrived.

    A source that has delivered nothing gets `patience` requests; one that holds
    part of the file gets all of them.
    """
    best = source.held()
    failures = 0
    delay = FIRST_RETRY_DELAY_S
    while source.held() < size:
        source.error = "Incomplete response"
        try:
            _request(source, size, received)
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            source.error = f"HTTP {status}"
            if status == httpx.codes.REQUESTED_RANGE_NOT_SATISFIABLE:
                source.partial.unlink(missing_ok=True)
            elif status < 500 and status not in (
                httpx.codes.REQUEST_TIMEOUT,
                httpx.codes.TOO_MANY_REQUESTS,
            ):
                return False
        except httpx.HTTPError as error:
            source.error = type(error).__name__
        held = source.held()
        if held >= size:
            break
        if held >= best + MIN_PROGRESS:
            best, failures, delay = held, 0, FIRST_RETRY_DELAY_S
        else:
            failures += 1
        if failures >= (ATTEMPTS if held else patience):
            return False
        stage("download reconnecting.")
        time.sleep(delay)
        delay *= 2
    return True


def fetch_verified(
    artifact: Artifact,
    destination: Path,
    received: Callable[[int], None],
    stage: Callable[[str], None],
) -> None:
    """Put the verified file at `destination`, from its own host or the mirror.

    Every source is asked once before an unresponsive one is retried, so a
    blocked host costs one connection.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    sources = [_Source(artifact.url, destination.with_name(destination.name + ".part"))]
    if artifact.mirror_url:
        mirror_partial = destination.with_name(destination.name + ".mirror.part")
        sources.append(_Source(artifact.mirror_url, mirror_partial))
    damaged = False
    previous = None
    for patience in (1, ATTEMPTS):
        for source in sources:
            if previous not in (None, source):
                stage("download trying another source.")
            previous = source
            if not _fetch(source, artifact.size_bytes, patience, received, stage):
                continue
            if file_matches(source.partial, artifact.size_bytes, artifact.sha256):
                source.partial.replace(destination)
                for other in sources:
                    other.partial.unlink(missing_ok=True)
                return
            source.partial.unlink(missing_ok=True)
            damaged = True
    # The file's own host explains the failure better than a mirror that may not
    # carry the file.
    raise IntegrityError if damaged else DownloadError(sources[0].error)
