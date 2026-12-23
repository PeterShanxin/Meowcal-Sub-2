"""Ask for a name inside a short sentence, and read its rendering back out.

Alone, a name such as 小满 is translated by its meaning. Inside 这位是小满。 it is read as a name.
The sentences were chosen by what HY-MT answers: 我叫宋公公 spells the title out in pinyin, and
"I work for the Port Ellis" turns a town into a company.
"""

from __future__ import annotations

import re

from meocosub2.names.detector import Kind
from meocosub2.names.lexicon import HAN

_FROM_CHINESE = {Kind.PERSON: "这位是{}。", Kind.PLACE: "这里是{}。", Kind.THING: "这是{}。"}
_FROM_ENGLISH = {
    Kind.PERSON: "My name is {}.",
    Kind.PLACE: "This is {}.",
    Kind.THING: "This is {}.",
}
_IN_ENGLISH = re.compile(r"\b(?:this|that)(?: is|['’]s),? (?:the )?(.+)", re.IGNORECASE)
_IN_CHINESE = re.compile(r"(?:我叫|名字叫|是)(.+)")
_EDGES = " .!。！\"'“”‘’「」《》"
_HAN = re.compile(f"[{HAN}]")
# A rendering that runs on is the model saying more than the name.
_RUNS_ON = re.compile(r"[,;:!?，；：！？。]")
MAX_CHINESE_CHARS = 20
MAX_ENGLISH_WORDS = 6


def carrier(name: str, kind: Kind, *, chinese: bool) -> str:
    """The sentence to translate. `chinese` is whether the name is Chinese."""
    return (_FROM_CHINESE if chinese else _FROM_ENGLISH)[kind].format(name)


def read_rendering(name: str, translated: str, *, chinese: bool) -> str:
    """What a translated carrier calls the name, or "" when it holds nothing usable.

    `chinese` is whether the translation is Chinese.
    """
    match = (_IN_CHINESE if chinese else _IN_ENGLISH).search(translated)
    rendering = match[1].strip(_EDGES) if match else ""
    if _RUNS_ON.search(rendering):
        return ""
    if chinese:
        # The model leaves some names in English. Left so on every line, they still agree.
        usable = rendering == name or (
            _HAN.search(rendering) and len(rendering) <= MAX_CHINESE_CHARS
        )
    else:
        usable = (
            re.search("[A-Za-z]", rendering)
            and not _HAN.search(rendering)
            and len(rendering.split()) <= MAX_ENGLISH_WORDS
        )
    return rendering if usable else ""
