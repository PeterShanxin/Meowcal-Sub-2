"""Subtitle files already on this computer, so choosing one again needs no download."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path

from meocosub2.errors import SubtitleSourceError
from meocosub2.subtitle_sources.cache_paths import contained_path
from meocosub2.subtitle_sources.types import AggregatedSubtitleResult, ProviderSubtitleResult
from meocosub2.subtitles import load_subtitle_file

Download = Callable[[ProviderSubtitleResult], Awaitable[Path]]

logger = logging.getLogger(__name__)

#: Counted from the last time a file was chosen.
KEEP_S = 30 * 24 * 3600.0
KEEP_AT_MOST = 300


def default_folder() -> Path:
    return Path.home() / ".cache" / "meowcal-sub-2"


def _holds_subtitles(path: Path) -> bool:
    try:
        return bool(load_subtitle_file(path))
    except Exception:
        return False


class DownloadedFiles:
    """Which file each search result was saved as. Never the reason a download fails."""

    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder or default_folder()
        self._index = self._folder / "files.json"
        self._files = self._read()

    async def fetch(self, result: AggregatedSubtitleResult, download: Download) -> Path:
        source = result.provider_result
        key = sha256(f"{result.result_id}:{source.download_ref}".encode()).hexdigest()[:24]
        if saved := self.get(key):
            return saved
        path = await download(source)
        # A web page or an empty file saved in place of subtitles is asked for again.
        if await asyncio.to_thread(_holds_subtitles, path):
            self.keep(key, path)
        return path

    def get(self, key: str) -> Path | None:
        path = self._path(key)
        if path is None or not path.is_file():
            return None
        self._files[key]["used"] = time.time()
        self._save()
        return path

    def keep(self, key: str, path: Path) -> None:
        try:
            name = path.resolve().relative_to(self._folder.resolve()).as_posix()
        except ValueError:
            return
        self._files[key] = {"file": name, "used": time.time()}
        self._drop_old()
        self._save()

    def _read(self) -> dict[str, dict[str, object]]:
        try:
            saved = json.loads(self._index.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            logger.warning("The list of downloaded subtitles could not be read: %s", error)
            return {}
        entries = saved.items() if isinstance(saved, dict) else ()
        return {
            key: entry
            for key, entry in entries
            if isinstance(entry, dict)
            and isinstance(entry.get("file"), str)
            and isinstance(entry.get("used"), int | float)
        }

    def _path(self, key: str) -> Path | None:
        entry = self._files.get(key)
        if entry is None:
            return None
        try:
            return contained_path(self._folder, str(entry["file"]))
        except (OSError, SubtitleSourceError):
            return None

    def _drop_old(self) -> None:
        newest = sorted(self._files, key=lambda key: float(str(self._files[key]["used"])))[::-1]
        oldest_kept = time.time() - KEEP_S
        for place, key in enumerate(newest):
            if place < KEEP_AT_MOST and float(str(self._files[key]["used"])) >= oldest_kept:
                continue
            path = self._path(key)
            del self._files[key]
            if path is None or path == self._folder.resolve():
                continue
            # An archive has a folder of its own: <source>/<result>/<file>.
            if len(path.relative_to(self._folder.resolve()).parts) == 3:
                shutil.rmtree(path.parent, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)

    def _save(self) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            self._index.write_text(json.dumps(self._files), encoding="utf-8")
        except OSError as error:
            logger.warning("The list of downloaded subtitles could not be saved: %s", error)
