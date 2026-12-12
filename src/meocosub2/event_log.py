"""Structured cross-layer event logging for app diagnostics."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import stat
import threading
import time
from collections.abc import Coroutine, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token, copy_context
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from meocosub2 import runtime_diagnostics as diagnostics

if TYPE_CHECKING:
    from meocosub2.capture import OcrResolution
    from meocosub2.config import AppConfig

logger = logging.getLogger(__name__)

MAX_EVENT_LOG_BYTES = 5 * 1024 * 1024
REDACTED = "[redacted]"
MAX_STRING_LENGTH = 500
SENSITIVE_KEY_PARTS = (
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "download_ref",
    "link",
    "password",
    "secret",
    "token",
)
RESERVED_KEYS = frozenset({"correlation_id", "event", "layer", "level", "ts", "ts_ms"})
URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+")
CURRENT_CORRELATION_ID: ContextVar[str | None] = ContextVar(
    "meocosub2_correlation_id", default=None
)
# Two threads that both see a full log would otherwise both rename, and the
# second would replace the previous file with the first line of the new one.
_ROTATION_LOCK = threading.Lock()

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _FILE_APPEND_DATA = 0x0004
    _FILE_SHARE_READ_WRITE_DELETE = 0x0007
    _OPEN_ALWAYS = 4
    _FILE_ATTRIBUTE_NORMAL = 0x0080
    _INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.CloseHandle.restype = wintypes.BOOL


def event_log_path() -> Path:
    override = os.environ.get("MEOCOSUB2_EVENT_LOG_PATH")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA", str(Path.home()))
    return Path(appdata) / "meowcal-sub-2" / "logs" / "meowcal-sub-2.events.jsonl"


def log_event(
    event: str,
    *,
    layer: str = "backend",
    level: str = "info",
    correlation_id: str | None = None,
    **fields: Any,
) -> None:
    correlation_id = correlation_id or CURRENT_CORRELATION_ID.get()
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "ts_ms": round(time.time() * 1000),
        "layer": layer,
        "level": level,
        "event": event,
    }
    if correlation_id:
        record["correlation_id"] = correlation_id
    for key, value in fields.items():
        if key in RESERVED_KEYS:
            record.setdefault("data", {})[key] = _sanitize(value, key)
        else:
            record[key] = _sanitize(value, key)

    try:
        path = event_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_full(path)
        with open(path, "a", encoding="utf-8", opener=_open_append_only) as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except Exception as exc:  # pragma: no cover - diagnostics must not break app flow
        logger.debug("Event log write failed: %s", exc)


@contextmanager
def event_span(
    event: str,
    *,
    layer: str = "backend",
    correlation_id: str | None = None,
    **fields: Any,
) -> Iterator[None]:
    start = time.perf_counter()
    log_event(f"{event}.start", layer=layer, correlation_id=correlation_id, **fields)
    try:
        yield
    except Exception as exc:
        log_event(
            f"{event}.error",
            layer=layer,
            level="error",
            correlation_id=correlation_id,
            duration_ms=_elapsed_ms(start),
            error_type=type(exc).__name__,
            error=str(exc),
            **fields,
        )
        raise
    else:
        log_event(
            f"{event}.done",
            layer=layer,
            correlation_id=correlation_id,
            duration_ms=_elapsed_ms(start),
            **fields,
        )


@contextmanager
def event_correlation(correlation_id: str | None) -> Iterator[None]:
    token: Token[str | None] | None = None
    if correlation_id:
        token = CURRENT_CORRELATION_ID.set(correlation_id)
    try:
        yield
    finally:
        if token is not None:
            CURRENT_CORRELATION_ID.reset(token)


def _open_append_only(path: str, flags: int) -> int:
    # The C runtime emulates O_APPEND by seeking to the end before each write,
    # so two writers can land on one offset and the second line overwrites the
    # first. With append-only access, Windows puts every write at the end.
    if os.name != "nt":
        return os.open(path, flags, 0o666)
    handle = _kernel32.CreateFileW(
        path,
        _FILE_APPEND_DATA,
        _FILE_SHARE_READ_WRITE_DELETE,
        None,
        _OPEN_ALWAYS,
        _FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, 0)
    except OSError:
        # The descriptor never took ownership, so nothing else will close it.
        _kernel32.CloseHandle(handle)
        raise


def _rotate_if_full(path: Path) -> None:
    # The backend is the only writer that rotates; the shell and the launcher
    # append a few lifecycle events to whichever file is current. A rename that
    # meets a handle opened without delete sharing fails, and the next event
    # retries it.
    with _ROTATION_LOCK:
        try:
            if path.stat().st_size < MAX_EVENT_LOG_BYTES:
                return
            path.replace(path.with_name(path.name + ".1"))
        except FileNotFoundError:
            return
        except OSError as exc:
            logger.debug("Event log rotation deferred: %s", exc)


def _elapsed_ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def _sanitize(value: Any, key: str = "") -> Any:
    if _is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize(item, key) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item, key) for item in value]
    if isinstance(value, str):
        value = URL_PATTERN.sub(lambda match: _redact_url(match.group(0)), value)
        return value if len(value) <= MAX_STRING_LENGTH else value[:MAX_STRING_LENGTH] + "..."
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return str(value)


def _is_sensitive_key(key: str) -> bool:
    normalized = key.replace("-", "_").replace(" ", "_").casefold()
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def _redact_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.query:
        return url
    query = [
        (key, REDACTED if _is_sensitive_key(key) else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


# The rotating event stream may last months on a quiet installation. Keep
# these reports separate, with their expiry determined solely by age.
_RETENTION_NS = 7 * 86400 * 1_000_000_000


def _runtime_directory() -> Path:
    path = event_log_path()
    directory = path.with_name(path.name + ".runtime")
    # Do not prune files through a redirected directory or junction.
    try:
        info = directory.lstat()
    except FileNotFoundError:
        return directory
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError("Redirected runtime directory")
    return directory


def _recent_reports() -> list[Path]:
    kept = []
    try:
        for path in _runtime_directory().glob("*.json"):
            if not re.fullmatch(r"[0-9]{19}-[0-9]{4}", path.stem) or path.is_symlink():
                continue
            age = time.time_ns() - int(path.stem[:19])
            if 0 <= age < _RETENTION_NS:
                kept.append(path)
            else:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove an expired runtime report")
    except OSError:
        logger.warning("Could not read the runtime report directory")
    return sorted(kept, reverse=True)


async def expire_runtime_reports() -> None:
    """Also expire reports while Studio sits idle, even with no more sessions."""
    while True:
        paths = await asyncio.to_thread(_recent_reports)
        delay = 86400.0
        if paths:
            until_expiry = (int(paths[-1].stem[:19]) + _RETENTION_NS - time.time_ns()) / 1e9
            delay = min(delay, max(0.01, until_expiry))
        await asyncio.sleep(delay)


def latest_runtime_report() -> dict[str, Any] | None:
    for path in _recent_reports():
        try:
            if path.stat().st_size <= 16384:
                report = diagnostics.Report.model_validate_json(path.read_bytes())
                return report.model_dump()
        except (OSError, ValueError):
            continue
    return None


def _save_runtime_report(session: diagnostics.Session) -> None:
    try:
        payload = session.report().model_dump_json()
        directory = _runtime_directory()
        directory.mkdir(parents=True, exist_ok=True)
        _recent_reports()
        # On Windows successive sessions can finish within one clock tick.
        # Keep the timestamp intact for expiry and order ties by a local counter.
        stamp = time.time_ns()
        for index in range(10000):
            path = directory / f"{stamp}-{index:04d}.json"
            try:
                with path.open("x", encoding="utf-8") as stream:
                    stream.write(payload)
                return
            except FileExistsError:
                continue
        raise FileExistsError("Too many reports for one tick")
    except Exception:
        # Never write exception details. A validation error can echo its input.
        logger.warning("Could not save runtime diagnostics")


def start_session_task(
    run: Coroutine[Any, Any, None],
    config: AppConfig,
    resolution: OcrResolution,
    *,
    prefer_windows: bool,
) -> asyncio.Task[None]:
    """Bind the collector to just this task tree. Even immediate Stop gets a report."""
    try:
        session = diagnostics.Session(config, resolution, prefer_windows)
    except Exception:
        logger.warning("Could not start runtime diagnostics")
        return asyncio.create_task(run)
    context = copy_context()
    context.run(diagnostics.current.set, session)
    task = asyncio.create_task(run, context=context)
    task.add_done_callback(lambda _: _save_runtime_report(session))
    return task
