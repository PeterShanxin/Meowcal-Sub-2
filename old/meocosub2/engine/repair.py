"""Deep, opt-in repair of the Core translation engine and independent BGE matcher."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any, cast

from meocosub2.core_client import CoreClient, CoreClientError
from meocosub2.engine import PROFILE_DOWNLOAD_TIMEOUT_S, install
from meocosub2.engine import runtime as bge_runtime
from meocosub2.engine.manifest import load_manifest
from meocosub2.engine.paths import file_matches, own_paths, runtime_matches
from meocosub2.engine.progress import Component, InstallJob, State

logger = logging.getLogger(__name__)
STATES = {"healthy", "restored", "notInstalled", "needsDownload", "failed"}


def _component(value: Any) -> Component:
    if isinstance(value, dict) and isinstance(value.get("state"), str) and value["state"] in STATES:
        item = Component(state=cast(State, value["state"]))
        if isinstance(value.get("detail"), str) and value["detail"]:
            item["detail"] = value["detail"]
        return item
    return {"state": "failed", "detail": "Core returned an incomplete repair result."}


def _check_bge(allow_download: bool, progress: Callable[[str], None]) -> Component:
    manifest = load_manifest()
    runtime = manifest.runtime_for_host()
    paths = own_paths(manifest, runtime)
    # Legacy translation installations can contain this same runtime without ever using BGE.
    if (
        not paths.embedding_model_dir.exists()
        and not paths.previous_runtime.exists()
        and not (paths.runtime_dir / "embedding-server.log").is_file()
    ):
        return {"state": "notInstalled"}
    if paths.previous_runtime.exists():
        # The backup is written only by the matcher. Keep that evidence after moving it.
        paths.embedding_model_dir.mkdir(parents=True, exist_ok=True)
    recovered = install.restore_previous_runtime(paths, runtime)
    model = manifest.embedding.artifact
    # Count only files whose stat/hash check finished, including a failed check.
    total = len(runtime.libraries) + 2
    checked = 0

    def checked_file() -> None:
        nonlocal checked
        checked += 1
        progress(f"Matching files: {checked}/{total}")

    progress(f"Matching files: 0/{total}")
    runtime_ok = runtime_matches(paths.runtime_dir, runtime, checked_file)
    if runtime_ok:
        model_ok = file_matches(paths.embedding_model, model.size_bytes, model.sha256)
        checked_file()
        if model_ok:
            return {"state": "restored" if recovered else "healthy"}
    progress("Checking the matching runtime cache…")
    if not allow_download and (
        runtime_ok
        or not file_matches(
            paths.runtime_archive, runtime.archive.size_bytes, runtime.archive.sha256
        )
    ):
        return {"state": "needsDownload"}
    progress("Restoring subtitle matching files…")
    bge_runtime.shutdown()
    installed = install.install_embedding(
        paths,
        manifest,
        runtime,
        lambda msg, _percent: progress(msg),
        allow_download=allow_download,
    )
    return {"state": "restored" if installed else "needsDownload"}


async def check_components(
    core: Callable[[], CoreClient],
    bge_lock: asyncio.Lock,
    require_translation: bool,
    allow_download: bool,
    job: InstallJob,
) -> dict[str, Component]:
    try:
        result = await core().request(
            "checkRepair",
            {"requireTranslation": require_translation, "allowDownload": allow_download},
            timeout_s=PROFILE_DOWNLOAD_TIMEOUT_S,
            progress=job.report,
        )
        rows = {key: _component(result.get(key)) for key in ("translation", "acceleration")}
    except (CoreClientError, OSError) as error:
        rows = {
            key: Component(state="failed", detail=str(error))
            for key in ("translation", "acceleration")
        }
    job.advance("Checking subtitle matching files…", rows)
    try:
        async with bge_lock:
            work = asyncio.create_task(asyncio.to_thread(_check_bge, allow_download, job.report))
            try:
                rows["matching"] = await asyncio.shield(work)
            except asyncio.CancelledError:
                # The file writer keeps running in its thread; retain ownership until it exits.
                await work
                raise
    except (RuntimeError, OSError) as error:
        logger.warning("Subtitle matching repair failed: %s", error)
        rows["matching"] = {"state": "failed", "detail": str(error)}
    return rows
