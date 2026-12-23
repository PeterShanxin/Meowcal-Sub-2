"""Collect evidence for names across subtitle lines and accept the ones that hold up."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# One strong cue ("X, wait!") or two weaker ones on different lines make a name.
ACCEPT_SCORE = 2.0
# Bounds a session left running for hours. One film stays far below it.
MAX_CANDIDATES = 20_000


class Kind(Enum):
    """What a name stands for, as far as the sentence that renders it cares."""

    PERSON = "person"
    PLACE = "place"
    THING = "thing"


@dataclass
class Candidate:
    kind: Kind = Kind.PERSON
    # English only: how often a cue shows an everyday word used as a name ("Mark, ...").
    strong: int = 0
    # The best score per line, so repeating a name inside one line counts once.
    scores: dict[int, float] = field(default_factory=dict)

    @property
    def score(self) -> float:
        return sum(self.scores.values())


class Detector:
    """Base for the per-language rules. `accepted` maps each name to its kind."""

    def __init__(self) -> None:
        self.accepted: dict[str, Kind] = {}
        self._candidates: dict[str, Candidate] = {}
        # Only a candidate this line added evidence to can become acceptable.
        self._touched: dict[str, None] = {}
        self._line = 0

    def feed(self, line: str) -> None:
        self._line += 1
        self._read(line)
        if len(self._candidates) > MAX_CANDIDATES:
            self._candidates = {
                text: candidate
                for text, candidate in self._candidates.items()
                if text in self.accepted or len(candidate.scores) > 1 or candidate.score >= 1.5
            }

    def _read(self, line: str) -> None:
        raise NotImplementedError

    def _candidate(self, text: str) -> Candidate:
        return self._candidates.setdefault(text, Candidate())

    def _score(self, text: str, weight: float, kind: Kind) -> None:
        candidate = self._candidate(text)
        candidate.scores[self._line] = max(weight, candidate.scores.get(self._line, 0.0))
        if kind is not Kind.PERSON:
            candidate.kind = kind
        if text in self.accepted:
            self.accepted[text] = candidate.kind
        else:
            self._touched[text] = None

    def _ready(self) -> list[str]:
        """Touched candidates with enough evidence, longest first."""
        ready = [text for text in self._touched if self._candidates[text].score >= ACCEPT_SCORE]
        self._touched.clear()
        return sorted(ready, key=len, reverse=True)

    def _accept(self, text: str) -> None:
        self.accepted[text] = self._candidates[text].kind
