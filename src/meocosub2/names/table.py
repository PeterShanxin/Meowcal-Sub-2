"""One session's names and what this translation calls them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from meocosub2.languages import is_chinese_family, subtitle_code
from meocosub2.names.carriers import carrier, read_rendering
from meocosub2.names.chinese import ChineseDetector
from meocosub2.names.detector import Detector, Kind
from meocosub2.names.english import EnglishDetector

MAX_NAMES = 400
MAX_NAMES_PER_LINE = 8


@dataclass(frozen=True)
class NameRequest:
    name: str
    kind: Kind
    # Translating this shows what the model calls the name.
    sentence: str


class NameTable:
    """Names read off the screen, each rendered once and then reused.

    It lives as long as the session and is never written to disk or to a log.
    """

    def __init__(self, *, chinese_source: bool) -> None:
        self._chinese_source = chinese_source
        self._detector: Detector = ChineseDetector() if chinese_source else EnglishDetector()
        self._last_line = ""
        # What each name is called, "" when the model gave nothing usable.
        self._renderings: dict[str, str] = {}

    @classmethod
    def for_languages(cls, source: str, target: str) -> NameTable | None:
        """A table for Chinese to English or English to Chinese, else None."""
        chinese_source, chinese_target = is_chinese_family(source), is_chinese_family(target)
        other = target if chinese_source else source
        if chinese_source == chinese_target or subtitle_code(other) != "en":
            return None
        return cls(chinese_source=chinese_source)

    def read(self, line: str) -> None:
        """Learn from one subtitle line. The same line read again straight away counts once."""
        line = _plain(line)
        if line != self._last_line:
            self._last_line = line
            self._detector.feed(line)

    def next_request(self) -> NameRequest | None:
        """The next name that has no rendering yet."""
        if len(self._renderings) >= MAX_NAMES:
            return None
        for name, kind in self._detector.accepted.items():
            if name not in self._renderings:
                sentence = carrier(name, kind, chinese=self._chinese_source)
                return NameRequest(name, kind, sentence)
        return None

    def settle(self, request: NameRequest, translated: str) -> None:
        """Keep what the translated sentence calls the name, or give the name up."""
        self._renderings[request.name] = read_rendering(
            translated, request.kind, chinese=not self._chinese_source
        )

    def names_in(self, line: str) -> list[tuple[str, str]]:
        """The settled names in `line` with their renderings, longest first."""
        line = _plain(line)
        found: list[tuple[str, str]] = []
        for name in sorted(self._detector.accepted, key=len, reverse=True):
            rendering = self._renderings.get(name)
            if (
                rendering
                and self._holds(line, name)
                and not any(self._holds(longer, name) for longer, _ in found)
            ):
                found.append((name, rendering))
        return found[:MAX_NAMES_PER_LINE]

    def _holds(self, line: str, name: str) -> bool:
        if self._chinese_source:
            return name in line
        return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", line) is not None


def _plain(line: str) -> str:
    """OCR reads an apostrophe either way; the rules know one."""
    return line.replace("’", "'").strip()
