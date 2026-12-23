"""Chinese cue rules: vocatives, subjects, surnames, titles and transliterated names.

Each rule yields evidence as (text, weight, kind) for one simplified clause.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from meocosub2.names.chinese_sets import (
    AFTER_PLACE,
    AFTER_SUBJECT,
    ALWAYS_A_NAME,
    BEFORE_PLACE,
    DISTINCTIVE,
    FUNCTION,
    LOANWORDS,
    NICKNAME_PREFIXES,
    NOT_NICKNAMES,
    ORGANIZATION_SUFFIXES,
    PLACE_SUFFIXES,
    ROLES,
    SURNAME_TITLES,
    SURNAMES,
    TITLES,
    TRANSLITERATION,
    WEAPONS,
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

Evidence = tuple[str, float, Kind]

_VOCATIVE = re.compile(rf"([{HAN}]{{2,4}})[，！？,!?]")
_SPOKEN_TO = re.compile(rf"[跟对和找给叫]([{HAN}]{{2,3}})(?=说|了吗|吗|呢|。|，|$)")
_SURNAME_TITLE = [re.compile(rf"[{HAN}]{title}") for title in SURNAME_TITLES]
_TRANSLITERATED = re.compile(f"[{TRANSLITERATION}]{{2,5}}")
_INTRODUCED = re.compile(r"(?:叫做?|我是|名字是)$")
_PUNCTUATION = "，。！？、…,.!?~～—"


def has_function_word(text: str) -> bool:
    return not FUNCTION.isdisjoint(text)


def splits_into_common_words(text: str) -> bool:
    """说起来 is 说 and 起来, not a name."""
    # reached[end]: None when unreachable, else whether a word of two or more characters was used.
    reached: list[bool | None] = [False, *[None] * len(text)]
    for start in range(len(text)):
        used_word = reached[start]
        if used_word is None:
            continue
        for end in range(start + 1, len(text) + 1):
            piece = text[start:end]
            word = len(piece) > 1
            if is_common(piece) if word else piece in FUNCTION:
                reached[end] = bool(reached[end]) or used_word or word
    return bool(reached[-1]) and not is_known_place(text)


def _plausible(text: str) -> bool:
    return not is_common(text) and not starts_with_common(text) and not has_function_word(text)


def _kind_by_suffix(text: str) -> Kind:
    if text.endswith(PLACE_SUFFIXES) or is_known_place(text):
        return Kind.PLACE
    if text.endswith(ORGANIZATION_SUFFIXES):
        return Kind.ORGANIZATION
    return Kind.PERSON


def cues(clause: str) -> Iterator[Evidence]:
    if vocative := _VOCATIVE.match(clause):
        text = vocative[1]
        if is_known_place(text):
            yield text, 2.0, Kind.PLACE
        elif _plausible(text):
            yield text, 2.0, Kind.PERSON
    for size in (4, 3, 2):
        text = clause[:size]
        if len(clause) <= size or not is_han(text) or clause[size] not in AFTER_SUBJECT:
            continue
        if is_known_place(text):
            yield text, 1.5, Kind.PLACE
            break
        if _plausible(text):
            kind = _kind_by_suffix(text)
            yield text, 1.5 if kind is Kind.PERSON else 2.0, kind
            break
    for match in _SPOKEN_TO.finditer(clause):
        if _plausible(match[1]):
            yield match[1], 1.0, Kind.PERSON


def surnames(clause: str) -> Iterator[Evidence]:
    for at, char in enumerate(clause):
        prefix = char in NICKNAME_PREFIXES
        if not prefix and char not in SURNAMES:
            continue
        pair = clause[at : at + 2]
        if prefix and pair[1:] in SURNAMES and pair not in NOT_NICKNAMES:
            yield pair, 1.0, Kind.PERSON
            continue
        if any(is_common(clause[at : at + size]) for size in (2, 3, 4)):
            continue  # 高兴, 方便, 黄金
        if any(
            is_common(clause[start : at + 1]) or is_common(clause[start : at + 2])
            for start in range(max(0, at - 3), at)
        ):
            continue  # The surname ends or continues an earlier word: 熊 in 狗熊.
        for size in (3, 2) if char in SURNAMES else (2,):
            text = clause[at : at + size]
            if (
                len(text) == size
                and is_han(text)
                and not has_function_word(text[1:])
                and not is_common(text)
                and not clause.startswith(tuple(SURNAME_TITLES), at + size)
            ):
                yield text, 1.0, Kind.PERSON
    for pattern in _SURNAME_TITLE:
        for match in pattern.finditer(clause):
            text = match[0]
            if text[0] in SURNAMES and (not is_common(text) or text.endswith(ALWAYS_A_NAME)):
                yield text, 2.0, Kind.PERSON


def named_things(clause: str) -> Iterator[Evidence]:
    """X号, X公司, X剑."""
    for suffix in ORGANIZATION_SUFFIXES:
        for match in re.finditer(suffix, clause):
            end = match.end()
            if is_common(clause[end - 1 : end + 1]) and end < len(clause):
                continue
            for size in (3, 4):
                text = clause[max(0, end - size) : end]
                head = text.removesuffix(suffix)
                if (
                    len(text) == size
                    and is_han(text)
                    and len(head) >= 2
                    and not is_common(text)
                    and not has_function_word(head)
                ):
                    yield text, 1.0, Kind.THING if suffix in WEAPONS else Kind.ORGANIZATION
                    break


def titled(clause: str) -> Iterator[Evidence]:
    """X大人, X同学, X酱."""
    for title in TITLES:
        for match in re.finditer(title, clause):
            for size in (3, 2):
                head = clause[max(0, match.start() - size) : match.start()]
                if (
                    len(head) == size
                    and is_han(head)
                    and not has_function_word(head)
                    and not is_common(head)
                    and head not in LOANWORDS
                    and not any(in_dictionary(head[skip:]) for skip in range(1, size - 1))
                    and not head.endswith(ROLES)
                ):
                    yield head, 1.5, Kind.PERSON
                    break


def transliterated_runs(clause: str) -> Iterator[tuple[int, str]]:
    for match in _TRANSLITERATED.finditer(clause):
        yield match.start(), match[0]


def is_transliteration(text: str) -> bool:
    if text in LOANWORDS or is_phrase(text) or has_function_word(text):
        return False
    if in_dictionary(text) and not is_known_place(text):
        return False
    return not DISTINCTIVE.isdisjoint(text)


def _longest_transliteration(run: str) -> tuple[int, str] | None:
    for size in range(len(run), 1, -1):
        for start in range(len(run) - size + 1):
            if is_transliteration(run[start : start + size]):
                return start, run[start : start + size]
    return None


def transliterated(clause: str) -> Iterator[Evidence]:
    for run_start, run in transliterated_runs(clause):
        found = _longest_transliteration(run)
        if found is None:
            continue
        start, text = found
        before = clause[: run_start + start]
        after = clause[run_start + start + len(text) :]
        if after.startswith(AFTER_PLACE) or before.endswith(BEFORE_PLACE):
            yield text, 2.0, Kind.PLACE
            continue
        addressed = (not before and (not after or after[0] in _PUNCTUATION)) or (
            not after and (not before or before[-1] in "，,")
        )
        strong = (
            addressed
            or after.startswith(TITLES)
            or before.endswith(ROLES)
            or _INTRODUCED.search(before) is not None
            or (not before and after[:1] in AFTER_SUBJECT)
        )
        yield text, 2.0 if strong else 1.0, Kind.PERSON
