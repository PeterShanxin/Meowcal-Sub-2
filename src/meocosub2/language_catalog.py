"""Subtitle language facts from the pinned Core process."""

from __future__ import annotations

import logging
import threading
from functools import cached_property

from pydantic import BaseModel, Field, TypeAdapter

from meocosub2.core_client import CoreClient, resolve_core_executable
from meocosub2.core_protocol import CoreClientError, CoreProtocolError


class Reader(BaseModel):
    kind: str
    evidence: str
    tag: str | None = None
    id: str | None = None


class PromptName(BaseModel):
    en: str
    zh: str


class Language(BaseModel):
    tag: str
    aliases: tuple[str, ...] = ()
    english_name: str = Field(alias="englishName")
    script: str
    prompt_name: PromptName = Field(alias="promptName")
    translation: bool
    readers: tuple[Reader, ...] = ()

    @property
    def code(self) -> str:
        # Sub 2 stores these spellings and uses them in provider results.
        return {"zh-Hans": "zh", "zh-Hant": "zht"}.get(self.tag, self.tag)

    @cached_property
    def windows_tag(self) -> str | None:
        return next(
            (
                r.tag
                for r in self.readers
                if r.kind == "windows" and r.tag and r.evidence in {"shipping", "admitted"}
            ),
            None,
        )

    @cached_property
    def embedded(self) -> bool:
        return any(
            r.kind == "embedded" and r.id == "ppOcrV6" and r.evidence in {"shipping", "admitted"}
            for r in self.readers
        )

    @cached_property
    def pack_ids(self) -> tuple[str, ...]:
        return tuple(
            r.id
            for r in self.readers
            if r.kind == "pack" and r.id and r.evidence in {"shipping", "admitted"}
        )

    @property
    def source(self) -> bool:
        return bool(self.windows_tag or self.embedded or self.pack_ids)


class LanguageCatalog:
    def __init__(
        self,
        languages: tuple[Language, ...],
        *,
        version: int | None = None,
        core_version: str = "unknown",
    ) -> None:
        self.version = version
        self.core_version = core_version
        self.languages = languages
        self.by_code = {code.casefold(): e for e in languages for code in (e.tag, *e.aliases)}

    def find(self, code: str) -> Language | None:
        return self.by_code.get(code.strip().casefold())


def read_catalog(client: CoreClient) -> LanguageCatalog:
    # Includes starting Core, which a virus scan or a slow disk can hold up after an update.
    reply = client.request_sync("languages", {}, timeout_s=15)
    entries = TypeAdapter(tuple[Language, ...]).validate_python(reply.get("languages"))
    if not entries:
        raise CoreProtocolError("Core returned an empty language catalog")
    version = reply.get("version")
    hello = getattr(client, "hello_result", None)
    return LanguageCatalog(
        entries,
        version=version if type(version) is int and version >= 0 else None,
        core_version=hello.get("version", "unknown") if isinstance(hello, dict) else "unknown",
    )


_catalog: LanguageCatalog | None = None
_catalog_lock = threading.Lock()


def language_catalog() -> LanguageCatalog:
    """The pin is fixed for this app run. No translation model is loaded."""
    global _catalog
    if _catalog is None:
        with _catalog_lock:
            if _catalog is None:
                _catalog = _load_catalog()
    return _catalog


def _load_catalog() -> LanguageCatalog:
    try:
        client = CoreClient(resolve_core_executable())
        try:
            return read_catalog(client)
        finally:
            client.close_sync()
    except (CoreClientError, OSError, ValueError) as error:
        logging.getLogger(__name__).warning("Language catalog unavailable: %s", error)
        return LanguageCatalog(())
