"""Download and verify Sub2's independent BGE runtime and model."""

from __future__ import annotations

import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from time import monotonic

import httpx

from meocosub2.engine.manifest import Artifact, Manifest, Runtime
from meocosub2.engine.paths import InstallPaths, file_matches, runtime_matches

DOWNLOAD_TIMEOUT_S = 60.0
CHUNK_BYTES = 1 << 20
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
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    partial.unlink(missing_ok=True)
    downloaded = 0
    started = monotonic()
    try:
        with httpx.stream(
            "GET", artifact.url, timeout=DOWNLOAD_TIMEOUT_S, follow_redirects=True
        ) as response:
            response.raise_for_status()
            with partial.open("wb") as handle:
                for chunk in response.iter_bytes(CHUNK_BYTES):
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if downloaded > artifact.size_bytes:
                        raise EngineInstallError(
                            f"The downloaded {label} failed its integrity check."
                        )
                    if monotonic() - started > 1800:
                        raise TimeoutError
                    if artifact.size_bytes:
                        share = downloaded / artifact.size_bytes
                        elapsed = monotonic() - started
                        remaining = int(elapsed * (1 - share) / share) if share > 0 else 0
                        eta = (
                            f" (ETA: {remaining}s)"
                            if elapsed >= 2 and 0 < remaining < 100000
                            else ""
                        )
                        _report(
                            progress,
                            f"{label.capitalize()}: {min(100, int(100 * share))}%{eta}",
                            percent_from + int((percent_to - percent_from) * share),
                        )
        if not file_matches(partial, artifact.size_bytes, artifact.sha256):
            raise EngineInstallError(f"The downloaded {label} failed its integrity check.")
        partial.replace(destination)
    except (httpx.HTTPError, TimeoutError) as error:
        detail = (
            f"HTTP {error.response.status_code}"
            if isinstance(error, httpx.HTTPStatusError)
            else type(error).__name__
        )
        raise EngineInstallError(f"Downloading the {label} failed: {detail}") from error
    finally:
        partial.unlink(missing_ok=True)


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
        ):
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
