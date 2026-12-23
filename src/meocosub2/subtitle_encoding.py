"""Read the text of subtitle files that are not UTF-8.

Subtitle sites still serve files in the encodings Windows used before UTF-8.
Almost any bytes decode under several of them, so a clean decode proves nothing.
Each possible reading is scored as text instead: how likely its characters are
in the languages that used that encoding. A reading is returned only when it
clearly beats random bytes and every reading that says something different.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from typing import NamedTuple

from meocosub2 import dialogue_characters as common

# Scores are log-likelihood ratios against random bytes, so zero means no better
# than chance and a lead of 7 is odds of about 1000 to 1.
_CLEAR_LEAD = 7.0
# Settles a near tie; a wrong language label on a site must not outvote the text.
_HINT = 4.0
_BYTE = math.log(128)
_UNSEEN = -7.0
# Control characters, private-use characters and bytes that have no character.
_MEANINGLESS = -20.0
_BROKEN_WORD = -8.0
_COMMON_WORD = 1.5
# The most that common words may add, on the lines with other characters and on the
# plain ones. A bilingual file is full of English and still depends on the letters.
_MOST_WORDS = 14.0
# Text in capitals is unusual, but every capital after the first few is not news.
_CAPITAL, _MOST_CAPITALS = -1.5, -6.0
_SAMPLE_BYTES = 16 * 1024

# Which languages each encoding carried. Encodings listed together are variants:
# the one that decodes with the fewest errors speaks for the group.
_WESTERN = ("en", "id", "tl", "fr", "de", "es", "pt", "it", "nl", "sv", "da", "ca", "is")
_READINGS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("gb18030",), ("zh", "zht", "zh+ja")),
    (("cp950", "big5hkscs"), ("zht",)),
    (("cp932",), ("ja",)),
    (("euc_jp",), ("ja",)),
    (("cp949",), ("ko",)),
    (("cp1251",), ("ru", "uk")),
    (("koi8_u",), ("ru", "uk")),
    (("mac_cyrillic",), ("ru", "uk")),
    (("cp866",), ("ru", "uk")),
    (("iso8859_5",), ("ru", "uk")),
    (("cp1256",), ("ar", "fa", "ur")),
    (("iso8859_6",), ("ar",)),
    (("cp1255",), ("he",)),
    (("cp862",), ("he",)),
    (("cp1253",), ("el",)),
    (("iso8859_7",), ("el",)),
    (("cp874",), ("th",)),
    (("cp1250",), ("pl", "cs", "hu", "ro", "hr")),
    (("iso8859_2",), ("pl", "cs", "hu", "ro", "hr")),
    (("cp1254",), ("tr",)),
    (("cp1257",), ("lt", "lv")),
    (("cp1258",), ("vi",)),
    (("cp1252",), _WESTERN),
    (("iso8859_15",), _WESTERN),
)
_LATIN = {"cp1250", "iso8859_2", "cp1252", "iso8859_15", "cp1254", "cp1257", "cp1258"}

_WIDE = "\u3040-\u9fff\uac00-\ud7a3\uff66-\uff9f"
_OTHER = "\u0370-\u06ff\u0e00-\u0e7f"
_SMALL = "a-z\u00df-\u00f6\u00f8-\u00ff\u03ac-\u03ce\u0430-\u045f"
_LARGE = "\u00c0-\u00d6\u00d8-\u00de\u0386-\u03ab\u0400-\u042f"
# Rare in text and common in a wrong reading: two scripts or a symbol inside one
# word, a capital after a small letter, or the symbol that a Greek word starts with
# when its accented capital is read in the other Greek encoding. Characters used
# as apostrophes or hyphens are not such symbols. The lookbehind spares the \N line
# break of ASS.
_BROKEN = re.compile(
    rf"(?=((?<!\\)[A-Za-z][{_WIDE}{_OTHER}]|[A-Za-z](?:[^\x00-\x7f\w\s’‘´…–—·\xad\u0300-\u036f]|[¼½¾])[a-z]"
    rf"|[{_OTHER}][A-Za-z]|[{_SMALL}][{_LARGE}]|(?<!\w)[’¶][\u0386-\u03ce]))"
)
_NOTHING = re.compile("[\x80-\x9f\ue000-\uf8ff\ufffd]")


class DecodedText(NamedTuple):
    text: str
    encoding: str


@dataclass
class _Reading:
    encodings: list[str] = field(default_factory=list)
    score: float = -math.inf
    labelled: bool = False

    @property
    def usual(self) -> bool:
        """What the file says in the usual Western encoding."""
        return "cp1252" in self.encodings

    @property
    def latin(self) -> bool:
        return not _LATIN.isdisjoint(self.encodings)


def _ranked(characters: str, share: float, head: int, width: int = 1) -> dict[str, float]:
    """Scores by rank. The first `head` characters are about equally common."""
    ordered = dict.fromkeys(characters)
    total = sum(1 / (rank + head) for rank in range(len(ordered)))
    chance = width * _BYTE
    return {c: chance + math.log(share / total / (r + head)) for r, c in enumerate(ordered)}


def _alphabet(letters: str, share: float) -> dict[str, float]:
    """Scores by rank for an alphabet, whose rarest letters are about 50 times rarer."""
    falls = [math.exp(-4 * rank / len(letters)) for rank in range(len(letters))]
    total = sum(falls)
    return {c: _BYTE + math.log(share * f / total) for c, f in zip(letters, falls, strict=True)}


def _evenly(characters: str, share: float, width: int = 1) -> dict[str, float]:
    ordered = dict.fromkeys(characters)
    return dict.fromkeys(ordered, width * _BYTE + math.log(share / len(ordered)))


def _rows(encoding: str, first: int, last: int) -> str:
    """The characters whose first byte is in a range; standards put rare ones last."""
    trails = (*range(0x40, 0x7F), *range(0x80, 0xFF))
    pairs = (bytes((lead, trail)) for lead in range(first, last + 1) for trail in trails)
    return "".join(pair.decode(encoding, errors="ignore") for pair in pairs)


@cache
def _model(language: str) -> dict[str, float]:
    """What each character outside ASCII says for text in one language."""
    # Later entries win, so each character ends up in its most specific tier.
    if language == "zh+ja":
        chinese, japanese = _model("zh"), _model("ja")
        return {
            c: max(chinese.get(c, _UNSEEN), japanese.get(c, _UNSEEN)) - math.log(2)
            for c in chinese | japanese
        }
    # Chinese encodings carry these too, for films with two languages of subtitles.
    foreign = common.HIRAGANA + common.KATAKANA + common.LETTERS["ru"]
    wide = _ranked(common.WIDE_PUNCTUATION, 0.12, 2, 2)
    if language == "zh":
        return (
            _evenly(_rows("gb2312", 0xD8, 0xF7), 0.004, 2)
            | _evenly(foreign, 0.002, 2)
            | _evenly(_rows("gb2312", 0xB0, 0xD7), 0.08, 2)
            | _ranked(common.SIMPLIFIED, 0.78, 20, 2)
            | wide
        )
    if language == "zht":
        return (
            _evenly(_rows("big5", 0xC9, 0xF9), 0.004, 2)
            | _evenly(foreign, 0.002, 2)
            | _evenly(_rows("big5", 0xA4, 0xC6), 0.08, 2)
            | _ranked(common.TRADITIONAL, 0.78, 20, 2)
            | wide
        )
    if language == "ja":
        return (
            _evenly(_rows("cp932", 0x98, 0x9F) + _rows("cp932", 0xE0, 0xEA), 0.003, 2)
            | _evenly(_rows("cp932", 0x88, 0x97), 0.05, 2)
            | _ranked(common.KANJI, 0.14, 30, 2)
            | _ranked(common.KATAKANA, 0.12, 10, 2)
            | _ranked(common.HIRAGANA, 0.55, 6, 2)
            | wide
        )
    if language == "ko":
        return (
            _evenly(_rows("euc_kr", 0xCA, 0xFD), 0.003, 2)
            | _evenly(_rows("euc_kr", 0xB0, 0xC8), 0.06, 2)
            | _ranked(common.HANGUL, 0.8, 20, 2)
            | wide
        )
    letters = (
        _alphabet(common.LETTERS[language], 0.8)
        if language in common.LETTERS
        else _evenly(common.OCCASIONAL, 0.4)
    )
    capitals = {c.upper(): score for c, score in letters.items() if len(c.upper()) == 1}
    return (
        _evenly(common.OCCASIONAL, 0.01)
        | _ranked(common.PUNCTUATION, 0.1 if language in common.LETTERS else 0.6, 3)
        | capitals
        | letters
    )


def _hinted(language: str) -> set[str]:
    primary = language.casefold().partition("-")[0]
    if primary in {"zh", "zht", "yue"}:
        return {"zh", "zht", "zh+ja"}
    # Malay and Indonesian share their common words.
    return {"id" if primary == "ms" else primary}


def _weights(counts: Counter[str], most: float = math.inf) -> dict[str, float]:
    """A name repeated all film long says little more than the name said once."""
    return {item: min(count**0.4, most) for item, count in counts.items()}


def _words(text: str) -> dict[str, float]:
    return _weights(Counter(re.findall(r"\b[a-z]{1,5}\b", text.lower())))


def _familiar(words: dict[str, float], language: str) -> float:
    known = common.WORDS.get(language, "").split()
    return _COMMON_WORD * sum(words.get(word, 0.0) for word in known)


def _score(
    text: str, languages: tuple[str, ...], hinted: set[str], plain: dict[str, float]
) -> float:
    """How far the text beats random bytes."""
    counts = Counter({char: n for char, n in Counter(text).items() if char >= "\x80"})
    # Text in another script uses many characters. One symbol that starts every
    # line, such as the ¶ of a song, must not add up to evidence of a script.
    marked = _weights(counts, most=len(counts))
    words = _words(text) if languages[0] in common.WORDS else {}

    def evidence(language: str) -> float:
        model = _model(language)
        return (
            sum(weight * model.get(char, _UNSEEN) for char, weight in marked.items())
            + min(_familiar(words, language), _MOST_WORDS)
            + min(_familiar(plain, language), _MOST_WORDS)
            + (_HINT if language in hinted else 0.0)
        )

    broken = _weights(Counter(_BROKEN.findall(text)), most=len(counts))
    capitals = sum(weight for char, weight in marked.items() if char.isupper())
    nothing = sum(weight for char, weight in marked.items() if _NOTHING.match(char))
    return (
        max(map(evidence, languages))
        + sum(broken.values()) * _BROKEN_WORD
        + max(capitals * _CAPITAL, _MOST_CAPITALS)
        + nothing * _MEANINGLESS
    )


def _sample(lines: list[bytes]) -> bytes:
    """Lines from the whole file, capped so that a long film stays fast."""
    # An odd step does not keep landing on the same row of two-row cues.
    step = sum(map(len, lines)) // _SAMPLE_BYTES | 1
    chosen = lines[::step]
    # Two encodings can differ in one rare byte, so every byte value is included.
    seen = set(b"".join(chosen))
    rare = []
    for line in lines:
        if not seen.issuperset(line):
            rare.append(line)
            seen.update(line)
    return b"\n".join(rare + chosen)[: 4 * _SAMPLE_BYTES]


def _marked(text: str) -> int:
    return len(text) - len(text.encode("ascii", errors="ignore"))


def _damaged(text: str) -> bool:
    """More than a few bytes had no meaning. Those that did not show as U+FFFD."""
    return text.count("\ufffd") > 2 + _marked(text) // 100


def _declared(raw: bytes) -> DecodedText | None:
    """Encodings that identify themselves."""
    even, odd = raw[::2].count(0), raw[1::2].count(0)
    encoding = "utf-8"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    elif (even + odd) * 20 > len(raw) and max(even, odd) > 4 * min(even, odd):
        # The ASCII of the timing lines leaves every other byte zero, also when
        # long Chinese or Japanese lines hold most of the bytes.
        encoding = "utf-16-le" if odd > even else "utf-16-be"
    elif b"\x1b$B" in raw or b"\x1b$@" in raw:
        encoding = "iso2022_jp"
    try:
        return DecodedText(raw.decode(encoding), encoding)
    except UnicodeDecodeError:
        text = raw.decode(encoding, errors="replace")
    errors = text.count("\ufffd")
    # Other encodings are full of UTF-8 errors, so a rare one is damage.
    if _marked(text) - errors > 2 * errors or (encoding != "utf-8" and not _damaged(text)):
        return DecodedText(text, encoding)
    return None


def _clear_winner(readings: list[_Reading]) -> str | None:
    if not readings:
        return None
    best = max(readings, key=lambda reading: reading.score)
    # Western files hold few accents, so they say little about which Latin encoding
    # they use. The usual one stands unless another is clearly better or the label
    # supports the other.
    if best.latin and not best.labelled:
        near = (r for r in readings if r.usual and best.score - r.score <= _CLEAR_LEAD / 2)
        best = next(near, best)
    if best.usual:
        rivals = [reading for reading in readings if not reading.latin]
        least = 0.0
    else:
        rivals = [reading for reading in readings if reading is not best]
        least = _CLEAR_LEAD
    if best.score < least or any(best.score - r.score <= _CLEAR_LEAD for r in rivals):
        return None
    return "cp1252" if best.usual else min(best.encodings)


def decode_subtitle(raw: bytes, language: str = "") -> DecodedText | None:
    """The text of a subtitle file, or None when no reading is clearly right.

    `language` is what the subtitle site says the file is in. It only settles
    readings that are otherwise nearly equal.
    """
    declared = _declared(raw)
    if declared:
        return declared
    # The styles of an ASS file name fonts, which can be in another encoding.
    body = raw.partition(b"[Events]")[2] or raw
    lines = body.replace(b"\r", b"\n").split(b"\n")
    unusual = [line for line in lines if not line.isascii()]
    sample = _sample(unusual)
    # Without the numbers and times, which hold no words.
    spoken = [line for line in lines if line.isascii() and re.search(rb"[A-Za-z]", line)]
    plain = _words(_sample(spoken).decode("ascii"))
    hinted = _hinted(language)
    # Encodings that agree on every byte of this file are one reading.
    readings: dict[str, _Reading] = {}
    for encodings, languages in _READINGS:
        decoded = [(sample.decode(name, errors="replace"), name) for name in encodings]
        text, name = min(decoded, key=lambda item: item[0].count("\ufffd"))
        if not _damaged(text):
            reading = readings.setdefault(text, _Reading())
            reading.encodings.append(name)
            reading.score = max(reading.score, _score(text, languages, hinted, plain))
            reading.labelled |= not hinted.isdisjoint(languages)
    name = _clear_winner(list(readings.values()))
    if name is None or _damaged(body.decode(name, errors="replace")):
        # An English film often ends with one credit in another script. Losing that
        # line must not cost the viewer the film.
        if len(unusual) * 50 <= len(spoken):
            return DecodedText(raw.decode("ascii", errors="replace"), "ascii")
        return None
    text = raw.decode(name, errors="replace")
    if name == "cp1258":
        # It stores Vietnamese tones as separate characters.
        text = unicodedata.normalize("NFC", text)
    return DecodedText(text, name)
