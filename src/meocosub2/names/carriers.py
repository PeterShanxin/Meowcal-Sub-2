"""Ask for a name inside a short sentence, and read its rendering back out.

Alone, a name such as 小满 is translated by its meaning. Inside 我叫小满。 it is read as a name.
"""

from __future__ import annotations

import re

from meocosub2.names.detector import Kind
from meocosub2.names.lexicon import HAN

_FROM_CHINESE = {
    Kind.PERSON: "我叫{}。",
    Kind.PLACE: "我来自{}。",
    Kind.ORGANIZATION: "我在{}工作。",
    Kind.THING: "这就是{}。",
}
_FROM_ENGLISH = {
    Kind.PERSON: "My name is {}.",
    Kind.PLACE: "I'm from {}.",
    Kind.ORGANIZATION: "I work for the {}.",
    Kind.THING: "This is the {}.",
}
_IN_ENGLISH = {
    Kind.PERSON: re.compile(r"(?:my name is|name's|call me|i'm|i am) (.+)", re.I),
    Kind.PLACE: re.compile(r"from (.+)", re.I),
    Kind.ORGANIZATION: re.compile(r"work (?:at|for|in) (?:the )?(.+)", re.I),
    Kind.THING: re.compile(r"(?:this is|that's|it's) (?:the )?(.+)", re.I),
}
_IN_CHINESE = {
    Kind.PERSON: re.compile(r"(?:我叫|名字是|名字叫|我是)(.+)"),
    Kind.PLACE: re.compile(r"(?:来自|來自)(.+)|[从從](.+?)[来來]"),
    Kind.ORGANIZATION: re.compile(r"[为為在给給](.+?)(?:工作|做事|效力|服务|服務)"),
    Kind.THING: re.compile(r"(?:这就是|這就是|这便是|這便是|这是|這是|就是)(.+)"),
}
_EDGES = " .!。！,，\"'“”‘’「」《》"
_HAN = re.compile(f"[{HAN}]")
MAX_CHINESE_CHARS = 20
MAX_ENGLISH_CHARS = 60
MAX_ENGLISH_WORDS = 6


def carrier(name: str, kind: Kind, *, chinese: bool) -> str:
    """The sentence to translate. `chinese` is whether the name is Chinese."""
    return (_FROM_CHINESE if chinese else _FROM_ENGLISH)[kind].format(name)


def read_rendering(translated: str, kind: Kind, *, chinese: bool) -> str:
    """The name in a translated carrier, or "" when it holds none that can be used.

    `chinese` is whether the translation is Chinese.
    """
    match = (_IN_CHINESE if chinese else _IN_ENGLISH)[kind].search(translated)
    rendering = match[match.lastindex or 1].strip(_EDGES) if match else ""
    if chinese:
        usable = len(rendering) <= MAX_CHINESE_CHARS and _HAN.search(rendering)
    else:
        usable = (
            len(rendering) <= MAX_ENGLISH_CHARS
            and len(rendering.split()) <= MAX_ENGLISH_WORDS
            and re.search("[A-Za-z]", rendering)
            and not _HAN.search(rendering)
        )
    return rendering if usable else ""
