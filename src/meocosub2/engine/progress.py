"""Status and progress shared by translation setup and component repair."""

import re
import threading
from dataclasses import dataclass, field
from typing import Literal, NotRequired

from typing_extensions import TypedDict

State = Literal["healthy", "restored", "notInstalled", "needsDownload", "failed"]


class Component(TypedDict):
    state: State
    detail: NotRequired[str]
    # Recognizer pack id when the component needs that pack installed.
    pack: NotRequired[str]


class RepairSnapshot(TypedDict):
    message: str
    completed: dict[str, Component]


@dataclass(frozen=True)
class EngineStatus:
    phase: str
    message: str
    model: str = ""
    endpoint: str | None = None
    install_percent: int = 0
    accelerator: str = ""
    cpu_locked: bool = False

    @property
    def ready(self) -> bool:
        return self.phase == "ready"

    def payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "phase": self.phase,
            "message": self.message,
            "model": self.model,
            "endpoint": self.endpoint,
            "ready": self.ready,
            "installPercent": self.install_percent,
            "accelerator": self.accelerator,
        }
        if self.cpu_locked:
            payload["cpuLocked"] = True
        return payload


@dataclass
class InstallJob:
    message: str = "Preparing the translation engine..."
    percent: int = 0
    error: str = ""
    supersedes_previous: bool = False
    done: bool = False
    thread: threading.Thread | None = field(default=None, repr=False)
    operation_id: str | None = None
    _completed: dict[str, Component] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def advance(self, message: str, completed: dict[str, Component]) -> None:
        with self._lock:
            self._completed.update(completed)
            self.message = message
            self.percent = 0

    def snapshot(self) -> RepairSnapshot:
        with self._lock:
            return {"message": self.message, "completed": self._completed.copy()}

    def report(self, message: str) -> None:
        match = re.search(r"\b(\d{1,3})%", message)
        with self._lock:
            self.message = message
            if match:
                self.percent = min(99, int(match.group(1)))
            elif self.operation_id is not None:
                self.percent = 0
