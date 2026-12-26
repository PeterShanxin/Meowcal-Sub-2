"""Whether HY-MT's answer to a subtitle line can be shown as its translation."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

from meocosub2.language_catalog import language_catalog
from meocosub2.textnorm import is_cjk_char, is_combining_mark

# Output limits ported from Meowcal Sub v1, where they were measured against real
# HY-MT sessions. A model that translates its own context, loops, or echoes the
# prompt produces output that is obvious by shape, and showing it is worse than
# showing nothing.
MAX_OUTPUT_CHARS = 240
MIN_TOKENS_FOR_REPETITION = 8
MAX_REPEATED_TOKEN_STREAK = 4
MIN_TOKENS_SAID_AGAIN = 6
# Thai writes a whole sentence without spaces, so words cannot be counted there.
MIN_CHARS_SAID_AGAIN = 24
MIN_CHARS_TO_JUDGE_SCRIPT = 6
# Persian and Indic words can hold one of these.
ZERO_WIDTH_JOINERS = "\u200c\u200d"


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    for ch in text:
        if ch.isalnum() or is_cjk_char(ch):
            current.append(ch.lower())
        elif current and (is_combining_mark(ch) or ch in ZERO_WIDTH_JOINERS):
            current.append(ch)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return tokens


def looks_like_a_loop(text: str) -> bool:
    tokens = _tokenize(text)
    if len(tokens) < MIN_TOKENS_FOR_REPETITION:
        return False
    streak = longest = 1
    for previous, token in pairwise(tokens):
        streak = streak + 1 if token == previous else 1
        longest = max(longest, streak)
    return longest >= MAX_REPEATED_TOKEN_STREAK or len(set(tokens)) * 3 <= len(tokens)


def _repeats_itself(text: str) -> bool:
    # A character said twice is one word, as in 谢谢.
    return bool(re.fullmatch(r"(.)\1{2,}|(..+?)\2+", "".join(_tokenize(text))))


def _says_it_again(source: str, translated: str) -> bool:
    """Whether the model emitted one sentence and then repeated it verbatim.

    A line that repeats itself has a translation that does so too.
    """
    tokens = _tokenize(translated)
    if any(is_combining_mark(ch) for ch in translated):
        long_enough = (
            len(tokens) >= MIN_TOKENS_SAID_AGAIN or sum(map(len, tokens)) >= MIN_CHARS_SAID_AGAIN
        )
        said_again = long_enough and _repeats_itself(translated)
    else:
        half = len(tokens) // 2
        said_again = len(tokens) >= MIN_TOKENS_SAID_AGAIN and tokens[:half] * 2 == tokens
    return said_again and not _repeats_itself(source)


def _looks_like_a_proper_name(text: str) -> bool:
    """One name the model chose not to render is a real translation, not an echo.

    Deliberately narrow, as in v1: a single token, letters all the way through,
    set the way a name is set - `Ariadne` or `ARIADNE` - with hyphens and
    apostrophes joining parts that are each judged the same way.
    """
    token = text.strip()
    if not token or " " in token:
        return False
    parts = re.split(r"[-']", token)
    return all(part and part.isalpha() and (part.istitle() or part.isupper()) for part in parts)


_SCRIPT_NAMES = {
    "Latn": "LATIN",
    "Cyrl": "CYRILLIC",
    "Arab": "ARABIC",
    "Hebr": "HEBREW",
    "Thai": "THAI",
    "Deva": "DEVANAGARI",
    "Beng": "BENGALI",
    "Gujr": "GUJARATI",
    "Taml": "TAMIL",
    "Telu": "TELUGU",
    "Khmr": "KHMER",
    "Mymr": "MYANMAR",
    "Tibt": "TIBETAN",
}


def _tag_and_script(target_language: str) -> tuple[str, str]:
    entry = language_catalog().find(target_language)
    if entry:
        return entry.tag, entry.script
    return target_language.lower().split("-")[0], ""


def _length_budget(source: str, target_language: str) -> tuple[int, int]:
    """Characters allowed per source character, and the least a short line may use."""
    cjk = any(is_cjk_char(ch) for ch in source)
    target, script = _tag_and_script(target_language)
    if target == "en":
        # Short CJK phrases routinely expand into much longer natural English.
        return (12, 64) if cjk else (4, 32)
    if script in {"Deva", "Beng", "Gujr", "Taml", "Telu", "Thai", "Khmr", "Mymr", "Tibt"}:
        # Vowels and stacked consonants can take several characters per syllable.
        return (12, 64) if cjk else (6, 48)
    # Short Chinese lines in Malay or Indonesian can exceed four to one. Spanish,
    # French and German keep the tighter limits they have in Meowcal Sub.
    if cjk and (
        script in {"Arab", "Hebr", "Cyrl"}
        or (script == "Latn" and target not in {"es", "fr", "de"})
    ):
        return 8, 48
    return 4, 32


def _wrong_script(translated: str, target_language: str) -> bool:
    """Whether the output is written in the wrong script for the target.

    A local MT model asked for English sometimes returns the Chinese it was
    given. Judging by script catches that without judging the translation.
    """
    target, script = _tag_and_script(target_language)
    body = [ch for ch in translated if not ch.isspace()]
    if len(body) < MIN_CHARS_TO_JUDGE_SCRIPT:
        return False
    alphabetic = [ch for ch in body if ch.isalpha()]
    cjk = [ch for ch in body if is_cjk_char(ch)]
    latin = [ch for ch in alphabetic if ch.isascii()]
    if target == "en" or (script == "Latn" and cjk):
        if not cjk:
            return False
        if target != "en":
            latin = [ch for ch in alphabetic if "LATIN" in unicodedata.name(ch, "")]
        if not latin:
            return True
        if len(cjk) * 100 < len(body) * 30:
            return False
        return len(latin) * 10 < len(alphabetic) * 7
    if (
        target.startswith("zh")
        or target in {"ja", "ko"}
        or script in {"Hans", "Hant", "Jpan", "Kore"}
    ):
        if cjk or not latin or _looks_like_a_proper_name(translated):
            return False
        return len(latin) * 10 >= len(alphabetic) * 7
    expected = _SCRIPT_NAMES.get(script)
    if (
        not expected
        or len(alphabetic) < MIN_CHARS_TO_JUDGE_SCRIPT
        or _looks_like_a_proper_name(translated)
    ):
        return False
    return all(expected not in unicodedata.name(ch, "") for ch in alphabetic)


def is_usable_translation(source: str, translated: str, target_language: str) -> bool:
    """Whether model output is a translation of this line rather than noise.

    A local model asked for one subtitle sometimes returns the context it was
    given as well, or loops. Both are recognisable by length and repetition, and
    keeping the previous line on screen beats replacing it with either.
    """
    if not translated:
        return False
    length = len(translated)
    if length > MAX_OUTPUT_CHARS:
        return False
    ratio, floor = _length_budget(source, target_language)
    if length > max(len(source) * ratio, floor):
        return False
    if _says_it_again(source, translated) or looks_like_a_loop(translated):
        return False
    return not _wrong_script(translated, target_language)
