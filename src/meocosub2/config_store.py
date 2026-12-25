"""Read and write the settings file so that a crash or a lock cannot lose it."""

from __future__ import annotations

import logging
import os
import shutil
import tomllib
from collections.abc import Callable
from pathlib import Path
from time import sleep
from typing import Any, BinaryIO, TypeVar

import tomli_w

logger = logging.getLogger(__name__)

# A backup agent or a virus scanner can hold the file for a moment.
ATTEMPTS = 4
RETRY_DELAY_S = 0.05

T = TypeVar("T")


class _DamagedError(Exception):
    """The file was read, and its content is not a settings document."""


class SettingsSaveError(RuntimeError):
    """The settings were not written, and the file on disk was left as it was."""


# For a settings path, the files that could not be read at startup: the settings themselves, the
# backup that should have replaced them, or both. Either may hold the only good copy, so nothing
# is saved over the pair until every one of them proves missing or damaged.
_unread: dict[Path, list[Path]] = {}


def backup_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.bak{path.suffix}")


def damaged_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.corrupt{path.suffix}")


def _retry(action: Callable[[], T]) -> T:
    for _ in range(ATTEMPTS - 1):
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            sleep(RETRY_DELAY_S)
    return action()


def _read(path: Path) -> dict[str, Any]:
    content = _retry(path.read_bytes)
    try:
        document = tomllib.loads(content.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise _DamagedError(type(error).__name__) from error
    if not document:
        # An interrupted write leaves an empty file. The app never writes one.
        raise _DamagedError("empty")
    return document


def replace_file(path: Path, write: Callable[[BinaryIO], object]) -> None:
    """Publish a complete file or keep the previous one."""
    # A linked settings file stays a link.
    target = path.resolve()
    staged = target.with_name(target.name + ".tmp")
    try:
        with staged.open("wb") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        _retry(lambda: os.replace(staged, target))
    finally:
        staged.unlink(missing_ok=True)


def _refresh_backup(path: Path) -> None:
    backup = backup_path(path)
    try:
        content = path.read_bytes()
        if backup.is_file() and backup.read_bytes() == content:
            return
        replace_file(backup, lambda handle: handle.write(content))
    except OSError as error:
        logger.warning("Could not refresh the settings backup (%s)", type(error).__name__)


def load_document(path: Path) -> dict[str, Any]:
    """Return the stored settings, the backup's when the file is unusable, or an empty document."""
    _unread.pop(path, None)
    try:
        document = _read(path)
    except FileNotFoundError:
        return {}
    except OSError as error:
        _unread[path] = [path]
        logger.warning("Could not read the settings file (%s)", type(error).__name__)
        return _read_backup(path) or {}
    except _DamagedError as error:
        logger.warning("The settings file is damaged (%s)", error)
        return _recover(path)
    _refresh_backup(path)
    return document


def _read_backup(path: Path) -> dict[str, Any] | None:
    try:
        return _read(backup_path(path))
    except (FileNotFoundError, _DamagedError):
        return None
    except OSError as error:
        _unread.setdefault(path, []).append(backup_path(path))
        logger.warning("Could not read the settings backup (%s)", type(error).__name__)
        return None


def _recover(path: Path) -> dict[str, Any]:
    try:
        shutil.copyfile(path, damaged_path(path))
    except OSError as error:
        logger.warning("Could not keep the damaged settings file (%s)", type(error).__name__)
    document = _read_backup(path)
    if document is None:
        logger.error("No usable settings backup. Starting with the default settings.")
        return {}
    try:
        # Write it now: nothing guarantees a later save.
        replace_file(path, lambda handle: tomli_w.dump(document, handle))
    except OSError as error:
        logger.warning("Could not write the recovered settings (%s)", type(error).__name__)
    logger.warning("Restored the settings from the backup")
    return document


def save_document(path: Path, document: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for unread in _unread.get(path, []):
            _require_unusable(unread)
        _unread.pop(path, None)
        replace_file(path, lambda handle: tomli_w.dump(document, handle))
    except OSError as error:
        logger.warning("Could not save the settings (%s)", type(error).__name__)
        raise SettingsSaveError(
            "Could not save settings. Check the free disk space, and close other programs that use the settings file."
        ) from error
    _refresh_backup(path)


def _require_unusable(path: Path) -> None:
    try:
        _read(path)
    except (FileNotFoundError, _DamagedError):
        return
    raise SettingsSaveError(
        "Your saved settings could not be read when the app started. Restart the app to load them, then change settings."
    )
