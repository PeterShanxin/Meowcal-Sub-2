"""Chinese place rules: known places after a cue, and a head before a place suffix."""

from __future__ import annotations

import re
from collections.abc import Iterator

from meocosub2.names.chinese_people import (
    Evidence,
    has_function_word,
    is_transliteration,
    splits_into_common_words,
    transliterated_runs,
)
from meocosub2.names.chinese_sets import (
    AFTER_SUFFIX,
    CLASSIFIERS,
    FUNCTION,
    FUNCTION_AFTER_CUE,
    LONG_PLACE_CUES,
    LONG_PLACE_SUFFIXES,
    NOT_A_SUFFIX,
    PLACE_CUES,
    PLACE_SUFFIXES,
    REALMS,
    REGIONS,
    TRANSLITERATION_CUES,
)
from meocosub2.names.detector import Kind
from meocosub2.names.lexicon import (
    HAN,
    in_dictionary,
    is_common,
    is_han,
    is_known_place,
    is_phrase,
    starts_with_common,
)

_CUED = [re.compile(rf"{cue}([{HAN}]{{2,4}})") for cue in PLACE_CUES]
_PEOPLE_OF = re.compile(rf"([{HAN}]{{2,3}})的人")
_CLAUSE_ENDS = "，。！？…"


def places(clause: str) -> Iterator[Evidence]:
    for suffix in PLACE_SUFFIXES:
        for match in re.finditer(suffix, clause):
            for size in (4, 3, 2):
                text = clause[max(0, match.end() - size) : match.end()]
                if (
                    len(text) == size
                    and size > len(suffix)
                    and is_han(text)
                    and not has_function_word(text.removesuffix(suffix))
                    and not is_common(text)
                ):
                    yield text, 1.0, Kind.PLACE
                    break
    for pattern in _CUED:
        for match in pattern.finditer(clause):
            for size in (4, 3, 2):
                text = match[1][:size]
                if is_known_place(text) or (
                    len(text) == size > 2 and text.endswith(PLACE_SUFFIXES) and not is_common(text)
                ):
                    yield text, 1.0, Kind.PLACE
                    break
    for match in _PEOPLE_OF.finditer(clause):
        if is_known_place(match[1]):
            yield match[1], 1.0, Kind.PLACE


def regions(clause: str) -> Iterator[Evidence]:
    """X王国, X地区, X森林."""
    for suffix in REGIONS:
        for match in re.finditer(suffix, clause):
            for size in (2, 3):
                head = clause[max(0, match.start() - size) : match.start()]
                if (
                    len(head) == size
                    and is_han(head)
                    and not has_function_word(head)
                    and not is_phrase(head)
                ):
                    if not in_dictionary(head + suffix):
                        yield head + suffix, 2.0 if suffix in REALMS else 1.5, Kind.PLACE
                    break


def _follows_cue(before: str) -> bool:
    if before.endswith(LONG_PLACE_CUES):
        return True
    for size in (4, 3, 2):  # 去东京新宿: the cue is before 东京.
        if len(before) >= size and is_known_place(before[-size:]):
            return before[:-size].endswith(LONG_PLACE_CUES)
    return False


def _is_head(clause: str, start: int, end: int, suffix: str) -> bool:
    head = clause[start:end]
    function = FUNCTION_AFTER_CUE if _follows_cue(clause[:start]) else FUNCTION
    if not is_han(head) or is_phrase(head):
        return False
    if not function.isdisjoint(head) or not CLASSIFIERS.isdisjoint(head):
        return False
    known = is_known_place(head)
    if len(head) >= 3 and in_dictionary(head[-2:] + suffix[0]):
        return False  # The suffix ends a three-character word.
    if not known and (in_dictionary(head) or starts_with_common(head)):
        return False  # 日本山梨: 山梨 is tried next.
    if len(head) >= 3 and splits_into_common_words(head):
        return False
    # The left edge must not sit inside a word: 于 in 位于湘野.
    return start == 0 or not (
        in_dictionary(clause[start - 1 : start + 1])
        or (start >= 2 and in_dictionary(clause[start - 2 : start + 1]))
    )


def suffixed_places(clause: str) -> Iterator[Evidence]:
    used: set[int] = set()
    for suffix in LONG_PLACE_SUFFIXES:
        for match in re.finditer(suffix, clause):
            at, end = match.span()
            if at in used or clause.startswith(NOT_A_SUFFIX, at):
                continue
            pair = clause[at : at + 2]
            if (
                len(suffix) == 1
                and end < len(clause)
                and in_dictionary(pair)
                and pair[1] not in AFTER_SUFFIX
                and pair != "湖水"
            ):
                continue  # 城市, 市场, 山水
            size = next(
                (n for n in (5, 4, 3, 2) if at >= n and _is_head(clause, at - n, at, suffix)), None
            )
            if size is None:
                continue
            head = clause[at - size : at]
            place = head + suffix
            if in_dictionary(place) and not is_known_place(place):
                continue
            used.add(at)
            alone = clause.strip(_CLAUSE_ENDS) == place
            if _follows_cue(clause[: at - size]) or alone or is_transliteration(head):
                weight = 2.0
            else:
                weight = 1.5 if is_known_place(head) else 1.0
            yield place, weight, Kind.PLACE


def reached_places(clause: str) -> Iterator[Evidence]:
    """A transliterated name after 抵达, 位于 or 离开."""
    for cue in TRANSLITERATION_CUES:
        for match in re.finditer(cue, clause):
            rest = clause[match.end() :].removeprefix("了")
            start, run = next(transliterated_runs(rest), (-1, ""))
            if start != 0:
                continue
            for size in range(len(run), 1, -1):
                if is_transliteration(run[:size]):
                    yield run[:size], 2.0, Kind.PLACE
                    break
