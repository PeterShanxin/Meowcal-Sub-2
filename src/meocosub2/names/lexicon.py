"""Word lists the name rules use to tell a name from an ordinary word.

`zh-common.txt` and `zh-place.txt` come from the jieba dictionary and
`en-common.txt` from SCOWL size 35. Their licenses are beside them in `data/`.
"""

from __future__ import annotations

import re
from functools import cache
from importlib.resources import files

HAN = "一-鿿"
_HAN_ONLY = re.compile(rf"[{HAN}]+")


def words(text: str) -> tuple[str, ...]:
    return tuple(text.split())


# Short phrases subtitles use constantly that the dictionary does not list as words.
_PHRASES = frozenset(
    words(
        "知道 今天 明天 晚上 回来 回去 什么 怎么 没事 好的 记得 算了 谢谢 为什么 时候 一起 以前 "
        "下次 马上 门口 东西 消息 不过 其实 然后 对了 好吧 快点 等等 不是"
    )
)


@cache
def _list(name: str) -> frozenset[str]:
    text = files("meocosub2.names").joinpath("data", name).read_text(encoding="utf-8")
    return frozenset(words(text))


def in_dictionary(text: str) -> bool:
    return text in _list("zh-common.txt")


def is_common(text: str) -> bool:
    return in_dictionary(text) or text in _PHRASES


def is_phrase(text: str) -> bool:
    return text in _PHRASES


def is_known_place(text: str) -> bool:
    return text in _list("zh-place.txt")


def is_common_english(text: str) -> bool:
    return text in _list("en-common.txt")


def is_han(text: str) -> bool:
    return _HAN_ONLY.fullmatch(text) is not None


def starts_with_common(text: str) -> bool:
    return any(is_common(text[:size]) for size in range(2, len(text)))
