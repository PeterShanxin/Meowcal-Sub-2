"""Chinese name rules over one subtitle line, simplified or traditional."""

from __future__ import annotations

import re

from meocosub2.names import chinese_people, chinese_places
from meocosub2.names.chinese_people import splits_into_common_words
from meocosub2.names.chinese_sets import LOANWORDS, OPENS_SPEECH, TO_SIMPLIFIED
from meocosub2.names.detector import Detector, Kind
from meocosub2.names.lexicon import HAN, in_dictionary

_WRAPPED = re.compile(r"[（(【\[](.*)[）)】\]]")
_DIALOGUE_DASH = re.compile(r"(?:^|\s)-\s*")
_BETWEEN_CLAUSES = re.compile(rf"(?<=[{HAN}？！…，。])\s+(?=[{HAN}])")
_RULES = (
    chinese_people.cues,
    chinese_people.surnames,
    chinese_places.places,
    chinese_people.named_things,
    chinese_people.transliterated,
    chinese_people.titled,
    chinese_places.regions,
)
# A place suffix may run into the next word: 湖水 after 尼斯湖.
_PLACE_RULES = (chinese_places.suffixed_places, chinese_places.reached_places)


def clauses(line: str) -> list[str]:
    line = line.strip()
    if wrapped := _WRAPPED.fullmatch(line):
        line = wrapped[1]
    return [
        clause.strip()
        for speaker in _DIALOGUE_DASH.split(line)
        for clause in _BETWEEN_CLAUSES.split(speaker.strip())
        if clause.strip()
    ]


def _starts_inside_word(clause: str, start: int) -> bool:
    """王大人 in 魔王大人."""
    return any(start >= size and in_dictionary(clause[start - size : start + 1]) for size in (1, 2))


def _ends_inside_word(clause: str, end: int) -> bool:
    return any(
        end + size <= len(clause) and in_dictionary(clause[end - 1 : end + size]) for size in (1, 2)
    )


def _is_ordinary_speech(text: str) -> bool:
    return (
        text[0] in OPENS_SPEECH
        or text in LOANWORDS
        or (len(text) >= 3 and splits_into_common_words(text))
    )


class ChineseDetector(Detector):
    def _read(self, line: str) -> None:
        for clause in clauses(line):
            simplified = clause.translate(TO_SIMPLIFIED)
            for rule in (*_RULES, *_PLACE_RULES):
                for text, weight, kind in rule(simplified):
                    start = simplified.find(text)
                    end = start + len(text)
                    if _starts_inside_word(simplified, start):
                        continue
                    if rule in _RULES and (
                        _ends_inside_word(simplified, end)
                        or (kind is Kind.PERSON and _is_ordinary_speech(text))
                    ):
                        continue
                    self._score(clause[start:end], weight, kind)
            self._accept_ready()

    def _accept_ready(self) -> None:
        """Accept names, letting a longer one replace the shorter ones inside it."""
        for text in self._ready():
            if any(text in name for name in self.accepted):
                continue
            for name in [name for name in self.accepted if name in text]:
                del self.accepted[name]
            self._accept(text)
