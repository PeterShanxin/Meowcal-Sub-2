"""Download and verify Sub2's independent BGE runtime and model."""

from __future__ import annotations

import asyncio
import logging
import shutil
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path
from time import monotonic

from meocosub2.core_process import resolve_core_executable
from meocosub2.core_protocol import CoreClientError
from meocosub2.engine.bundled_runtime import copy_bundled_archive
from meocosub2.engine.download import DownloadError, IntegrityError, fetch_verified
from meocosub2.engine.manifest import Artifact, Manifest, Runtime
from meocosub2.engine.paths import InstallPaths, file_matches, runtime_matches

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int], None]


class EngineInstallError(RuntimeError):
    """A BGE artifact could not be downloaded or failed verification."""


def _report(progress: ProgressCallback | None, message: str, percent: int) -> None:
    if progress is not None:
        progress(message, max(0, min(100, percent)))


def _download(
    artifact: Artifact,
    destination: Path,
    label: str,
    progress: ProgressCallback | None,
    percent_from: int,
    percent_to: int,
) -> None:
    started = monotonic()
    resumed_at: int | None = None
    percent = percent_from

    def received(held: int) -> None:
        nonlocal started, resumed_at, percent
        if resumed_at is None or held < resumed_at:
            started, resumed_at = monotonic(), held
        share = held / artifact.size_bytes
        elapsed = monotonic() - started
        gained = held - resumed_at
        remaining = int(elapsed * (artifact.size_bytes - held) / gained) if gained else 0
        eta = f" (ETA: {remaining}s)" if elapsed >= 2 and 0 < remaining < 100000 else ""
        percent = percent_from + int((percent_to - percent_from) * share)
        _report(progress, f"{label.capitalize()}: {int(100 * share)}%{eta}", percent)

    def stage(text: str) -> None:
        # What follows comes over a new connection, often from another source, at its own speed.
        nonlocal resumed_at
        resumed_at = None
        _report(progress, f"{label.capitalize()} {text}", percent)

    try:
        fetch_verified(artifact, destination, received, stage)
    except IntegrityError as error:
        raise EngineInstallError(f"The downloaded {label} failed its integrity check.") from error
    except DownloadError as error:
        raise EngineInstallError(f"Downloading the {label} failed: {error}") from error


def _archive_from_core(paths: InstallPaths, runtime: Runtime) -> bool:
    try:
        return copy_bundled_archive(
            resolve_core_executable(), runtime.archive, paths.runtime_archive
        )
    except (CoreClientError, OSError, ValueError) as error:
        logger.warning("The bundled matching runtime could not be read: %s", error)
        return False


def restore_previous_runtime(paths: InstallPaths, runtime: Runtime) -> bool:
    previous = paths.previous_runtime
    if paths.runtime_dir.exists() or not runtime_matches(previous, runtime):
        return False
    previous.replace(paths.runtime_dir)
    return True


def install_embedding(
    paths: InstallPaths,
    manifest: Manifest,
    runtime: Runtime,
    progress: ProgressCallback | None = None,
    *,
    allow_download: bool = True,
) -> bool:
    """Install the private BGE server tree without borrowing Core's runtime."""
    _check_disk_space(paths, manifest)
    paths.embedding_model_dir.mkdir(parents=True, exist_ok=True)
    restore_previous_runtime(paths, runtime)
    if not runtime_matches(paths.runtime_dir, runtime):
        if not file_matches(
            paths.runtime_archive, runtime.archive.size_bytes, runtime.archive.sha256
        ) and not _archive_from_core(paths, runtime):
            if not allow_download:
                return False
            _download(runtime.archive, paths.runtime_archive, "matching runtime", progress, 0, 35)
        _report(progress, "Installing the subtitle matching runtime...", 36)
        _extract(paths, runtime)

    artifact = manifest.embedding.artifact
    if not file_matches(paths.embedding_model, artifact.size_bytes, artifact.sha256):
        if not allow_download:
            return False
        _download(artifact, paths.embedding_model, "subtitle matching model", progress, 37, 99)
    _report(progress, "Subtitle matching model installed.", 100)
    return True


async def install_until_cancelled(
    lock: asyncio.Lock, paths: InstallPaths, manifest: Manifest, runtime: Runtime
) -> None:
    """Install for a caller that may leave. The partial download stays for the next one."""
    left = threading.Event()

    def stop_when_left(_message: str, _percent: int) -> None:
        if left.is_set():
            raise EngineInstallError

    async def install() -> None:
        # Not cancelled with the caller: the lock is held until the thread has stopped writing.
        async with lock:
            if left.is_set() or paths.embedding_is_complete(manifest, runtime):
                return
            try:
                await asyncio.to_thread(install_embedding, paths, manifest, runtime, stop_when_left)
            except (EngineInstallError, OSError):
                if not left.is_set():
                    raise

    try:
        await asyncio.shield(asyncio.create_task(install()))
    except asyncio.CancelledError:
        left.set()
        raise


def _extract(paths: InstallPaths, runtime: Runtime) -> None:
    staging = paths.runtime_dir.with_name(paths.runtime_dir.name + ".candidate")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(paths.runtime_archive) as archive:
            archive.extractall(staging)
    except (OSError, zipfile.BadZipFile) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise EngineInstallError(f"The matching runtime archive is unusable: {error}") from error

    if not runtime_matches(staging, runtime):
        shutil.rmtree(staging, ignore_errors=True)
        raise EngineInstallError("The extracted matching runtime failed its integrity check.")
    previous = paths.previous_runtime
    if paths.runtime_dir.exists():
        if previous.exists():
            shutil.rmtree(previous)
        paths.runtime_dir.replace(previous)
    try:
        staging.replace(paths.runtime_dir)
    except OSError:
        if previous.exists():
            previous.replace(paths.runtime_dir)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(previous, ignore_errors=True)


def _check_disk_space(paths: InstallPaths, manifest: Manifest) -> None:
    probe = paths.root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return
    if free < manifest.minimum_free_disk_bytes:
        needed = manifest.minimum_free_disk_bytes // (1 << 20)
        raise EngineInstallError(
            f"Installing subtitle matching needs about {needed} MB free on {probe.drive or probe}."
        )
