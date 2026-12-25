"""Sub2 adapters for translation Core and the independent BGE matcher."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Literal

from typing_extensions import TypedDict

from meocosub2 import runtime_diagnostics
from meocosub2.core_client import CoreClient, CoreClientError, CoreError, resolve_core_executable
from meocosub2.engine import install as embedding_install
from meocosub2.engine import runtime as embedding_runtime
from meocosub2.engine.idle import TranslationCoreClient, TranslationIdle
from meocosub2.engine.manifest import load_manifest
from meocosub2.engine.paths import own_paths
from meocosub2.engine.progress import Component, RepairSnapshot
from meocosub2.engine.progress import EngineStatus as EngineStatus
from meocosub2.engine.progress import InstallJob as _InstallJob

logger = logging.getLogger(__name__)

STARTUP_TIMEOUT_S = 120.0
# Downloaded and verified bytes extend this limit (see RequestDeadline).
INSTALL_TIMEOUT_S = 1810.0
PROFILE_TIMEOUT_S = 3.0
PROFILE_DOWNLOAD_TIMEOUT_S = 3800.0
PROFILE_CALIBRATION_TIMEOUT_S = 330.0
REPAIR_REQUIRED_MESSAGE = (
    "Local translation files are incomplete or damaged. Run setup from Settings to repair them."
)


EngineInstallError = embedding_install.EngineInstallError
EngineStartError = embedding_runtime.EngineStartError


AutomaticAction = Literal["claim", "skip", "download", "calibrate"]


class AutomaticProfile(TypedDict):
    componentId: str | None
    downloadBytes: int
    canDownload: bool
    offer: bool
    canCalibrate: bool
    selected: str | None


_client: CoreClient | None = None
_client_lock = threading.Lock()
_install_job: _InstallJob | None = None
_install_lock = threading.Lock()
_repair_error = ""
_translation_ready_lock = asyncio.Lock()
_ready_generation: int | None = None
_embedding_start_lock = asyncio.Lock()
_embedding_install_lock = asyncio.Lock()


def _release_translation() -> None:
    global _released_ready
    with _client_lock:
        client = _client
    if client is not None and client.process_generation is not None:
        _released_ready |= _ready_generation is not None
        _invalidate_ready()
        client.close_sync()


_idle = TranslationIdle(_release_translation)
_released_ready = False


@asynccontextmanager
async def translation_use() -> AsyncIterator[None]:
    async with _idle.use():
        yield


def translation_was_released() -> bool:
    return _released_ready


def _core() -> CoreClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = TranslationCoreClient(resolve_core_executable(), _idle)
        return _client


def _model() -> str:
    hello = _core().hello_result
    if hello is None:
        _core().request_sync("status", {}, timeout_s=15.0)
        hello = _core().hello_result
    assert hello is not None
    return str(hello["model"])


def _status_from_result(result: dict[str, Any]) -> EngineStatus:
    model = str(result.get("model") or "")
    cpu_locked = result.get("cpuLocked") is True
    if result.get("ready") is True:
        acceleration = str(result.get("acceleration") or "").upper()
        suffix = f" ({acceleration})" if acceleration else ""
        return EngineStatus(
            "ready",
            f"Local translation is ready{suffix}.",
            model,
            install_percent=100,
            accelerator=acceleration,
            cpu_locked=cpu_locked,
        )
    if result.get("installed") is True:
        return EngineStatus(
            "idle",
            "Local translation is installed and starts with a session.",
            model,
            install_percent=100,
            cpu_locked=cpu_locked,
        )
    return EngineStatus(
        "needsSetup",
        "Local translation needs a one-time 1.1 GB download before it can run.",
        model,
    )


def status() -> EngineStatus:
    """Return a snapshot without starting or installing the HY-MT runtime."""
    with _install_lock:
        job = _install_job
        repair_error = _repair_error
    if job is not None and not job.done:
        return EngineStatus("installing", job.message, install_percent=job.percent)
    if job is not None and job.error:
        return EngineStatus("failed", job.error)
    if repair_error:
        return EngineStatus("failed", repair_error)
    try:
        return _status_from_result(_core().request_sync("status", {}, timeout_s=15.0))
    except CoreClientError as error:
        return EngineStatus("failed", str(error))


def install_engine() -> EngineStatus:
    """Start or report the one background Core installation request."""
    current = status()
    if current.phase in {"ready", "idle", "installing"}:
        return current

    with _install_lock:
        global _install_job
        if _install_job is not None and not _install_job.done:
            return EngineStatus(
                "installing", _install_job.message, install_percent=_install_job.percent
            )
        job = _InstallJob()
        _install_job = job
    _invalidate_ready()

    def run() -> None:
        global _repair_error
        try:
            _core().request_sync("install", {}, timeout_s=INSTALL_TIMEOUT_S, progress=job.report)
            job.percent = 100
            with _install_lock:
                _repair_error = ""
        except CoreClientError as error:
            logger.exception("Translation engine install failed")
            job.error = str(error)
        finally:
            job.done = True

    job.thread = threading.Thread(target=run, name="core-install", daemon=True)
    job.thread.start()
    return EngineStatus("installing", job.message, install_percent=job.percent)


@contextmanager
def setup_progress(message: str, operation_id: str | None = None) -> Iterator[_InstallJob]:
    global _install_job
    with _install_lock:
        if _install_job is not None and not _install_job.done:
            raise EngineStartError("Wait for the translation engine setup to finish.")
        previous_job = _install_job
        job = _InstallJob(message=message, operation_id=operation_id)
        _install_job = job
    _invalidate_ready()
    try:
        yield job
    finally:
        with _install_lock:
            _install_job = None if job.supersedes_previous else previous_job


def repair_progress(operation_id: str) -> RepairSnapshot | None:
    # Reading a repair must never wait for the serialized Core connection.
    with _install_lock:
        job = _install_job
        return job.snapshot() if job is not None and job.operation_id == operation_id else None


@translation_use()
async def check_repair(
    require_translation: bool, allow_download: bool, job: _InstallJob
) -> dict[str, Component]:
    from meocosub2.engine.repair import check_components

    global _repair_error, _ready_generation, _released_ready
    _released_ready = True
    rows = await check_components(
        _core, _embedding_install_lock, require_translation, allow_download, job
    )
    with _install_lock:
        state = rows["translation"]["state"]
        if state in {"healthy", "restored"}:
            # Core has confirmed readiness on this worker generation.
            _ready_generation = _core().process_generation
            _released_ready = False
        if state != "failed":
            job.supersedes_previous = True
            _repair_error = REPAIR_REQUIRED_MESSAGE if state == "needsDownload" else ""
    return rows


def _automatic_result(result: dict[str, Any]) -> AutomaticProfile:
    component = result.get("componentId")
    selected = result.get("selected")
    download_bytes = result.get("downloadBytes")
    return {
        "componentId": component if isinstance(component, str) else None,
        "downloadBytes": max(0, download_bytes) if type(download_bytes) is int else 0,
        "canDownload": result.get("canDownload") is True,
        "offer": result.get("offer") is True,
        "canCalibrate": result.get("canCalibrate") is True,
        "selected": selected
        if isinstance(selected, str) and selected in {"cpu", "gpu", "npu"}
        else None,
    }


async def automatic_profile(
    action: AutomaticAction | None = None, operation_id: str | None = None
) -> AutomaticProfile | None:
    """Query the optional profile or configure it with the owned translation Core."""
    global _released_ready
    client = _core()
    hello = client.hello_result
    if hello is not None and "automaticProfile" not in hello["capabilities"]:
        return None
    method = "automaticProfile" if action is None else "configureAutomatic"
    params = {} if action is None else {"action": action}
    try:
        if action in {"download", "calibrate"}:
            timeout_s = (
                PROFILE_DOWNLOAD_TIMEOUT_S
                if action == "download"
                else PROFILE_CALIBRATION_TIMEOUT_S
            )
            with setup_progress(
                "Checking Automatic translation performance...", operation_id
            ) as job:
                # Setup can leave Core without the warmed model, whether it succeeds or fails.
                _released_ready = True
                result = await client.request(
                    method, params, timeout_s=timeout_s, progress=job.report
                )
        else:
            # Use the same disk profile without queueing behind an in-flight
            # translation from subtitle prefill or changing the warmed worker.
            control = CoreClient(resolve_core_executable())
            try:
                result = await control.request(method, params, timeout_s=PROFILE_TIMEOUT_S)
            finally:
                await asyncio.to_thread(control.abort)
    except CoreError as error:
        if error.code == "UNKNOWN_METHOD":
            return None
        raise
    return _automatic_result(result)


@translation_use()
async def ensure_ready(timeout_s: float = STARTUP_TIMEOUT_S) -> None:
    """Ask Core to verify, start, and health-check the pinned HY-MT model."""
    global _ready_generation, _repair_error, _released_ready
    client = _core()
    async with _translation_ready_lock:
        generation = client.process_generation
        if generation is not None and generation == _ready_generation:
            return
        try:
            result = await client.request("ready", {}, timeout_s=timeout_s)
        except CoreError as error:
            if "ASSET" in error.code:
                with _install_lock:
                    _repair_error = REPAIR_REQUIRED_MESSAGE
                raise EngineInstallError(str(error)) from error
            raise EngineStartError(str(error)) from error
        except CoreClientError as error:
            raise EngineStartError(str(error)) from error
        generation = client.process_generation
        if result.get("ready") is not True or generation is None:
            raise EngineStartError("Core returned an invalid ready configuration.")
        _ready_generation = generation
        _released_ready = False
        with _install_lock:
            _repair_error = ""
            if _install_job is not None and _install_job.done:
                _install_job.error = ""


@translation_use()
async def complete(request: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    """Send one owned OpenAI-compatible request through Core."""
    await ensure_ready()
    request = dict(request)
    request["model"] = _model()
    timeout_ms = max(1, min(90_000, int(timeout_s * 1000)))
    try:
        client = _core()
        result = await client.request(
            "complete",
            {"request": request, "timeoutMs": timeout_ms},
            timeout_s=timeout_s + 2.0,
        )
        if (session := runtime_diagnostics.current.get()) and isinstance(
            client, TranslationCoreClient
        ):
            session.translated(request["model"], *client.backend_status)
        return result
    except CoreError as error:
        if error.code == "NOT_READY":
            _invalidate_ready()
        raise EngineStartError(str(error)) from error
    except CoreClientError as error:
        raise EngineStartError(str(error)) from error


def _invalidate_ready() -> None:
    global _ready_generation
    _ready_generation = None


async def ensure_embedding_ready(timeout_s: float = STARTUP_TIMEOUT_S) -> str:
    """Start Sub2's independent CPU BGE model from its own verified tree."""
    manifest = load_manifest()
    runtime = manifest.runtime_for_host()
    paths = own_paths(manifest, runtime)
    if not paths.embedding_is_complete(manifest, runtime):
        async with _embedding_install_lock:
            if not paths.embedding_is_complete(manifest, runtime):
                await asyncio.to_thread(
                    embedding_install.install_embedding, paths, manifest, runtime
                )
    async with _embedding_start_lock:
        return await embedding_runtime.ensure_embedding_ready(paths, manifest, timeout_s)


def shutdown() -> None:
    """Stop every Core process and BGE process owned by this backend."""
    global _client
    _idle.stop()
    with _client_lock:
        client, _client = _client, None
    _invalidate_ready()
    if client is not None:
        client.close_sync()
    embedding_runtime.shutdown()
    from meocosub2 import native_ocr

    native_ocr.shutdown()


__all__ = [
    "EngineInstallError",
    "EngineStartError",
    "EngineStatus",
    "automatic_profile",
    "complete",
    "ensure_embedding_ready",
    "ensure_ready",
    "install_engine",
    "shutdown",
    "status",
    "translation_use",
    "translation_was_released",
]
