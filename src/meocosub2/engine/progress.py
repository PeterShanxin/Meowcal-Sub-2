"""Status and progress shared by translation setup and component repair."""

import re
import threading
from dataclasses import dataclass, field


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

    def report(self, message: str) -> None:
        self.message = message
        match = re.search(r"\b(\d{1,3})%", message)
        if match:
            self.percent = min(99, int(match.group(1)))
