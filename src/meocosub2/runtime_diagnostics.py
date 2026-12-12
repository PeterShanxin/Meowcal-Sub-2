"""Runtime Diagnostics v1. Only code fields cross the session boundary."""

from __future__ import annotations

import os
import platform
import re
import sys
from collections import Counter, deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from math import ceil
from pathlib import Path
from statistics import median
from time import monotonic
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from meocosub2 import __version__

if TYPE_CHECKING:
    from meocosub2.capture import OcrResolution
    from meocosub2.config import AppConfig

Version = Annotated[str, Field(pattern=r"^[a-zA-Z0-9.+-]{1,32}$")]
Tag = Annotated[str, Field(pattern=r"^[a-zA-Z0-9-]{1,35}$")]
Milliseconds = Annotated[int, Field(ge=0, le=3600000)]
Failure = Literal["SESSION_FAILED", "TRANSLATION_FAILED", "OCR_FAILED", "CAPTURE_FAILED"]
Fallback = Literal[
    "packMissing", "packCorrupt", "initFailed", "windowsLanguageMissing", "readerUnavailable"
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Reader(_Strict):
    kind: Literal["embedded", "unknown"]


class _NamedReader(_Strict):
    kind: Literal["windows", "pack"]
    id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")]


class _Latency(_Strict):
    recognitionMs: Milliseconds | None
    translationMs: Milliseconds | None
    endToEndMs: Milliseconds | None


class Report(_Strict):
    """Wire names match the receiver schema. Validate again before copying from disk."""

    schemaVersion: Literal[1]
    appVersion: Version
    coreVersion: Version
    channel: Literal["direct", "store", "portable", "development"]
    architecture: Literal["x64", "arm64", "other"]
    windowsBuild: Annotated[int, Field(ge=1, le=1000000)]
    recognitionProfile: Literal["automatic", "compatibility", "custom"]
    profileChoiceOrigin: Literal["unknown"]
    routingOrigin: Literal["automatic", "explicit"]
    requestedReader: _Reader | _NamedReader
    actualReader: _Reader | _NamedReader
    languageRegistryVersion: Annotated[int, Field(ge=0)] | None
    sourceTag: Tag
    targetTag: Tag
    translationBackend: Literal["cpu", "gpu", "npu", "unknown"]
    backendReason: Literal["accelerated", "cpuLocked", "unknown"]
    modelId: Annotated[str, Field(pattern=r"^[A-Za-z0-9._+-]{1,96}$")]
    fallbackReasons: list[Fallback] = Field(max_length=8)
    errorCounts: dict[Failure, Annotated[int, Field(ge=1)]]
    latency: _Latency
    durationSeconds: Annotated[int, Field(ge=0, le=31622400)]

    @field_validator("fallbackReasons")
    @classmethod
    def unique_reasons(cls, reasons: list[Fallback]) -> list[Fallback]:
        if len(set(reasons)) != len(reasons):
            raise ValueError("Repeated fallback reason")
        return reasons


def _channel() -> str:
    if os.environ.get("MEOCOSUB2_DISTRIBUTION") == "store":
        return "store"
    directory = Path(sys.executable).parent
    if directory.name != "backend":
        return "development"
    return "portable" if (directory.parent / "release.json").is_file() else "direct"


def _windows_build() -> int:
    return sys.getwindowsversion().build


def _reader(kind: str, identifier: str | None = None) -> _Reader | _NamedReader:
    if kind == "embedded":
        return _Reader(kind="embedded")
    if kind in ("pack", "windows") and identifier:
        try:
            return _NamedReader(kind=kind, id=identifier)
        except ValidationError:
            pass
    return _Reader(kind="unknown")


def _actual(resolution: OcrResolution) -> _Reader | _NamedReader:
    if not resolution.available:
        return _reader("unknown")
    if resolution.recognizer:
        return _reader("pack", resolution.recognizer)
    if resolution.engine == "ppOcrV6":
        return _reader("embedded")
    return _reader("windows", resolution.resolved_language)


class Session:
    def __init__(self, config: AppConfig, resolution: OcrResolution, prefer_windows: bool):
        from meocosub2.capture import _readers
        from meocosub2.language_catalog import language_catalog

        self.started = monotonic()
        catalog = language_catalog()
        source = catalog.find(config.source_language)
        target = catalog.find(config.target_language)
        self.source = source.tag if source else "und"
        self.target = target.tag if target else "und"
        self.registry_version = catalog.version
        self.core_version = catalog.core_version
        self.profile = {"auto": "automatic", "windows": "compatibility"}.get(
            config.ocr_engine, "custom"
        )
        self.fallbacks: list[Fallback] = []
        self.errors: Counter[Failure] = Counter()
        self.samples: deque[tuple[int, int, int]] = deque(maxlen=5)
        self.backend = self.reason = self.model = "unknown"

        entry = catalog.find(config.ocr_source)
        readers = _readers(entry, config.ocr_engine) if entry else ()
        if config.ocr_engine == "windows" or (
            prefer_windows and config.ocr_engine == "auto" and (not entry or entry.windows_tag)
        ):
            self.requested = _reader("windows", resolution.requested_language)
        elif readers:
            first = readers[0]
            self.requested = _reader(first.kind, first.tag if first.kind == "windows" else first.id)
        else:
            self.requested = _actual(resolution)
        self.reader(resolution)

    def reader(self, resolution: OcrResolution) -> None:
        self.actual = _actual(resolution)
        if self.requested.kind == "windows" and self.requested != self.actual:
            self.fallback("windowsLanguageMissing")
        for reason in resolution.reason.split(","):
            if reason.startswith("pack-not-installed:"):
                self.fallback("packMissing")
            elif reason == "reader-start-failed":
                self.fallback("initFailed")
            elif reason:
                self.fallback("readerUnavailable")

    def fallback(self, reason: Fallback) -> None:
        if reason not in self.fallbacks:
            self.fallbacks.append(reason)

    def translated(self, model: str, acceleration: str, cpu_locked: bool) -> None:
        self.model = model if re.fullmatch(r"[A-Za-z0-9._+-]{1,96}", model) else "unknown"
        self.backend = (
            acceleration.lower() if acceleration.lower() in {"cpu", "gpu", "npu"} else "unknown"
        )
        self.reason = "unknown"
        if self.backend in {"gpu", "npu"}:
            self.reason = "accelerated"
        elif self.backend == "cpu" and cpu_locked:
            self.reason = "cpuLocked"

    def report(self) -> Report:
        def ms(index: int) -> int | None:
            return ceil(median(row[index] for row in self.samples)) if self.samples else None

        return Report(
            schemaVersion=1,
            appVersion=__version__,
            coreVersion=self.core_version,
            channel=_channel(),
            architecture={
                "amd64": "x64",
                "x86_64": "x64",
                "arm64": "arm64",
                "aarch64": "arm64",
            }.get(platform.machine().lower(), "other"),
            windowsBuild=_windows_build(),
            recognitionProfile=self.profile,
            profileChoiceOrigin="unknown",
            routingOrigin="automatic" if self.profile == "automatic" else "explicit",
            requestedReader=self.requested,
            actualReader=self.actual,
            languageRegistryVersion=self.registry_version,
            sourceTag=self.source,
            targetTag=self.target,
            translationBackend=self.backend,
            backendReason=self.reason,
            modelId=self.model,
            fallbackReasons=self.fallbacks,
            errorCounts=dict(self.errors),
            latency=_Latency(recognitionMs=ms(0), translationMs=ms(1), endToEndMs=ms(2)),
            durationSeconds=min(int(monotonic() - self.started), 31622400),
        )


# Session tasks inherit the collector, unrelated Studio requests do not.
current: ContextVar[Session | None] = ContextVar("runtime_diagnostics", default=None)


def failed(code: Failure) -> None:
    if session := current.get():
        session.errors[code] += 1


@dataclass
class CueTiming:
    started: float = field(default_factory=monotonic)
    recognition: float = 0
    translation: float = 0


# A translation spawned by a read retains that read's timing, even if new
# frames arrive before the answer. Clock-driven cues start at their own redraw.
cue: ContextVar[CueTiming | None] = ContextVar("cue_timing", default=None)


def displayed(timing: CueTiming | None) -> None:
    """Only a changed, nonempty cue that reached the overlay contributes a sample."""
    if (session := current.get()) and timing:

        def ms(seconds: float) -> int:
            return max(0, min(round(seconds * 1000), 3600000))

        session.samples.append(
            (ms(timing.recognition), ms(timing.translation), ms(monotonic() - timing.started))
        )
