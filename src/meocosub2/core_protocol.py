"""Pinned Meowcal Core protocol constants and typed failures."""

import asyncio
import json
import re
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from time import monotonic
from typing import Any, BinaryIO

CORE_API_VERSION = 1
CORE_VERSION = "0.1.4"
CORE_CAPABILITIES = frozenset(
    {
        "status",
        "install",
        "ready",
        "complete",
        "shutdown",
        "ocrInitialize",
        "ocrLanguages",
        "languageCatalog",
        "ocrRecognizeBgra",
    }
)
FRAME_BYTES = 256 * 1024
OCR_PAYLOAD_BYTES = 64 * 1024 * 1024
PROGRESS_CHARS = 4096
# After the last byte, Core still starts the engine, translates a sample and may
# measure performance. Each of those steps has its own limit inside Core.
TRANSFER_GRACE_S = 330.0
_TRANSFER_ACTIVITY = re.compile(r"CORE_INSTALL_BYTES: 0*[1-9]\d*")


class CoreClientError(RuntimeError):
    """The Core process or its protocol could not satisfy a request."""


class CoreError(CoreClientError):
    """A typed error returned by Core."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CoreTimeoutError(TimeoutError, CoreClientError):
    """Core or its owned native operation exceeded a bounded deadline."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CoreProtocolError(CoreClientError):
    """Core ended or returned a frame outside the pinned protocol."""


class RequestDeadline:
    """The latest moment a request may run. Core's transfer reports push it back."""

    def __init__(self, method: str, timeout_s: float) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self._method = method
        self._timeout_s = timeout_s
        self._at = monotonic() + timeout_s
        self._extended = False

    def remaining(self) -> float:
        return self._at - monotonic()

    def transferred(self) -> None:
        at = monotonic() + TRANSFER_GRACE_S
        if at > self._at:
            self._at = at
            self._extended = True

    def error(self) -> CoreTimeoutError:
        message = (
            "Setup stopped because no more data arrived. Try again to continue the download."
            if self._extended
            else f"Core {self._method} exceeded {self._timeout_s:.3g}s"
        )
        return CoreTimeoutError("CLIENT_TIMEOUT", message)


def is_transfer_activity(message: str) -> bool:
    """Report whether Core wrote or verified bytes. The message is not display text."""
    return _TRANSFER_ACTIVITY.fullmatch(message) is not None


def decode_error(value: Any) -> CoreError | CoreTimeoutError:
    if not isinstance(value, dict):
        raise CoreProtocolError("Core returned an invalid error")
    code, message = value.get("code"), value.get("message")
    if not isinstance(code, str) or not isinstance(message, str):
        raise CoreProtocolError("Core returned an invalid error")
    if code.endswith("TIMEOUT"):
        return CoreTimeoutError(code, message)
    return CoreError(code, message)


def hello_params(
    client: str,
    profile: str,
    expected_version: str,
    legacy_roots: Iterable[Path],
    storage_root: Path | None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "client": client,
        "profile": profile,
        "expectedVersion": expected_version,
        "legacyRoots": [str(path) for path in legacy_roots],
    }
    if storage_root is not None:
        params["storageRoot"] = str(storage_root)
    return params


def validate_hello(value: Any, expected_version: str) -> None:
    if not isinstance(value, dict):
        raise CoreProtocolError("Core hello result must be an object")
    capabilities = value.get("capabilities")
    if (
        value.get("version") != expected_version
        or value.get("api") != CORE_API_VERSION
        or not isinstance(capabilities, list)
        or not all(isinstance(capability, str) for capability in capabilities)
        or not CORE_CAPABILITIES.issubset(capabilities)
        or not isinstance(value.get("model"), str)
        or not value["model"]
        or not isinstance(value.get("storageRoot"), str)
        or not Path(value["storageRoot"]).is_absolute()
    ):
        raise CoreProtocolError("Core hello does not match the pinned contract")


async def settle_core_task(task: asyncio.Task[dict[str, Any]]) -> None:
    with suppress(CoreClientError, OSError, ValueError):
        await task


def validate_payload(method: str, params: dict[str, Any], payload: bytes) -> None:
    if method != "ocrRecognizeBgra":
        if payload:
            raise CoreProtocolError("Only OCR requests accept a binary payload")
        return
    width, height = params.get("width"), params.get("height")
    stride, timeout = params.get("stride"), params.get("timeoutMs")
    engine = params.get("engine", "windows")
    threads = params.get("maxThreads")
    recognizer = params.get("recognizer")
    required = {"width", "height", "stride", "timeoutMs"}
    options_valid = (
        isinstance(params.get("language"), str)
        and "maxThreads" not in params
        and "recognizer" not in params
        if engine == "windows"
        else engine == "ppOcrV6"
        and "language" not in params
        and ("recognizer" not in params or (isinstance(recognizer, str) and bool(recognizer)))
        and ("maxThreads" not in params or (type(threads) is int and 1 <= threads <= 4))
    )
    if (
        not required.issubset(params)
        or set(params) - required - {"language", "engine", "maxThreads", "recognizer"}
        or not options_valid
        or any(type(value) is not int for value in (width, height, stride, timeout))
        or not (0 < width <= 4096 and 0 < height <= 4096)
        or stride != width * 4
        or not 1 <= timeout <= 30000
        or len(payload) != stride * height
        or len(payload) > OCR_PAYLOAD_BYTES
    ):
        raise CoreProtocolError("Invalid packed BGRA OCR request")


def write_request(
    stream: BinaryIO, request_id: int, method: str, params: dict[str, Any], payload: bytes
) -> None:
    frame = json.dumps(
        {
            "id": request_id,
            "api": CORE_API_VERSION,
            "method": method,
            "params": params,
            "payloadBytes": len(payload),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    header = (frame + "\n").encode("utf-8")
    if len(header) > FRAME_BYTES:
        raise CoreProtocolError(f"Core {method} request exceeds the protocol limit")
    # Unbuffered stdin lets termination unblock a full pipe; slices share pixels.
    for part in (header, payload):
        remaining = memoryview(part)
        while remaining:
            written = stream.write(remaining)
            if written is None or written <= 0:
                raise CoreProtocolError("Core request write made no progress")
            remaining = remaining[written:]
