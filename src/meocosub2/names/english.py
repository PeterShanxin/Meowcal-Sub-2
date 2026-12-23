"""English name rules: capitalised words away from sentence starts, vocatives and titles."""

from __future__ import annotations

import re

from meocosub2.names.detector import Detector, Kind
from meocosub2.names.lexicon import is_common_english, words

_TITLES = frozenset(
    words(
        "Detective Mr Mrs Ms Dr Doctor Captain Inspector Judge Officer Sergeant Agent Professor "
        "Uncle Aunt Lady Sir Lord King Queen Prince Princess"
    )
)
# Capitalised words that are never a name on their own or part of one.
_NEVER = frozenset(
    words(
        "I I'm I'll I've I'd It It's The A An We We'll He She They You Tell Thank Thanks Where What "
        "Why How Who When Okay OK Yes No Mr Mrs Ms Dr Doctor Captain Sir Madam Hello Hi Hey Good "
        "Please Don't Did Do Is Are Was This That There These Those Then Let Let's Go Come Wait Look "
        "Listen Maybe Sorry God Lord My Our Your His Her Their Its Oh Ah Well So And But Or If Not "
        "Now Get Give Make Take Stop Keep Run Hold "
        "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April June "
        "July August September October November December Christmas Easter"
    )
)
# Words people address someone with, or open a sentence with, that are not names.
_ADDRESS = frozenset(
    words(
        "mom mum dad mother father grandma grandpa granny son daughter honey babe baby sweetie "
        "darling dear boss kid kids buddy man dude guys folks everyone sis bro well sorry look okay "
        "ok fine wait listen now so yes no oh hey right sure please thanks alright anyway honestly "
        "seriously actually still then again first finally also clear quick quiet easy careful enough "
        "true safe gone go come stop run hurry help nothing nobody everybody somebody someone good "
        "great nice perfect really exactly agreed done ready"
    )
)
_TOKEN = re.compile(r"[A-Za-z][A-Za-z']*|\d+")
_LAST_WORD = re.compile(r"[A-Za-z']+$")
_PLACE_CUE = re.compile(r"\b(?:to|in|from|at|near|of)\s*(?:the\s*)?$")


class EnglishDetector(Detector):
    def __init__(self) -> None:
        super().__init__()
        # Words also seen in lower case mid-sentence, such as "will" beside "Will".
        self._lower_seen: set[str] = set()

    def _read(self, line: str) -> None:
        # Captions set entirely in capitals say nothing about which words are names.
        if not any(ch.islower() for ch in line):
            return
        tokens = list(_TOKEN.finditer(line))
        for token in tokens:
            before = line[: token.start()].rstrip()
            if token[0].islower() and before and before[-1] not in ".!?":
                self._lower_seen.add(token[0])
        position = 0
        while position < len(tokens):
            position = self._read_phrase(line, tokens, position)
        for text in self._ready():
            single = " " not in text
            if single and text.lower() in self._lower_seen and self._candidate(text).strong < 2:
                continue
            self._accept(text)

    def _read_phrase(self, line: str, tokens: list[re.Match[str]], position: int) -> int:
        """Score the capitalised phrase at `position`; return where to read on from."""
        token = tokens[position]
        word = token[0].removesuffix("'s")
        if not word[:1].isupper():
            return position + 1
        before = line[: token.start()].rstrip()
        opens = not before or before[-1] in '.!?:"'
        previous = _LAST_WORD.search(before)
        titled = previous is not None and previous[0] in _TITLES

        end = position + 1
        parts = [word]
        while end < len(tokens) and line[tokens[end - 1].end() : tokens[end].start()] == " ":
            part = tokens[end][0].removesuffix("'s")
            if not (part[:1].isupper() or (part.isdigit() and len(parts) == 1)):
                break
            parts.append(part)
            end += 1
        if word in _TITLES and len(parts) > 1:
            parts.pop(0)
            titled = True
        if len(parts) > 1 and not _NEVER.intersection(parts):
            weight = 1.5 if opens and not titled else 2.0
            self._score(" ".join(parts), weight, Kind.ORGANIZATION)
            return end

        following = end if word in _TITLES else position + 1
        name = parts[0]
        if name in _NEVER or name.isdigit() or (name in _TITLES and not titled):
            return following
        weight = self._weight(name, line, token, opens, titled)
        if weight:
            kind = Kind.PLACE if _PLACE_CUE.search(before) else Kind.PERSON
            self._score(name, weight, kind)
        return following

    def _weight(
        self, name: str, line: str, token: re.Match[str], opens: bool, titled: bool
    ) -> float:
        common = is_common_english(name.lower())
        address = name.lower() in _ADDRESS
        if opens and line[token.end() : token.end() + 1] == ",":
            if common and not address:
                self._candidate(name).strong += 2
            return 0.0 if address else 2.0
        if not opens and re.search(rf",\s*{re.escape(token[0])}\s*[.!?]?\s*$", line):
            if not address:
                self._candidate(name).strong += 2
            return 0.0 if address else 2.0
        if titled:
            return 2.0
        if opens:
            return 0.0 if common else 1.0
        return 1.0 if common else 1.5
