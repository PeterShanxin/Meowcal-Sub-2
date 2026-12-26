"""Shared text normalization helpers for OCR and subtitle matching."""

from __future__ import annotations

import re
import sys
import unicodedata

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _LCMAP_SIMPLIFIED_CHINESE = 0x02000000
    _map_string = ctypes.WinDLL("kernel32").LCMapStringEx
    _map_string.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.LPCWSTR,
        ctypes.c_int,
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.LPARAM,
    )
    _map_string.restype = ctypes.c_int

# Everyday characters that Windows leaves as they are.
_ALSO_SIMPLIFIED = str.maketrans("後麼麽於", "后么么于")


def is_cjk_char(ch: str) -> bool:
    return bool(
        ("\u4e00" <= ch <= "\u9fff")
        or ("\u3400" <= ch <= "\u4dbf")
        or ("\u3040" <= ch <= "\u309f")
        or ("\u30a0" <= ch <= "\u30ff")
        or ("\uac00" <= ch <= "\ud7af")
        or ("\uf900" <= ch <= "\ufaff")
        or ("\U00020000" <= ch <= "\U0002ebef")
        or ("\U00030000" <= ch <= "\U000323af")
    )


def is_hangul_char(ch: str) -> bool:
    return "\uac00" <= ch <= "\ud7af"


def is_cjk_compactable_char(ch: str) -> bool:
    return is_cjk_char(ch) and not is_hangul_char(ch)


def is_combining_mark(ch: str) -> bool:
    """A vowel or tone sign, which Python does not count as a letter."""
    return unicodedata.category(ch) in {"Mn", "Mc"}


def is_cjk_punctuation(ch: str) -> bool:
    return ch in {
        "，",
        "。",
        "！",
        "？",
        "：",
        "；",
        "、",
        "（",
        "）",
        "「",
        "」",
        "《",
        "》",
        "“",
        "”",
        "‘",
        "’",
        "…",
        "·",
    }


def collapse_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_ocr_spaced_cjk(text: str) -> str:
    out: list[str] = []
    previous_emitted: str | None = None
    for index, ch in enumerate(text):
        if ch == " ":
            next_ch = text[index + 1] if index + 1 < len(text) else None
            if (
                previous_emitted is not None
                and next_ch is not None
                and _should_join_without_space(previous_emitted, next_ch)
            ):
                continue
        out.append(ch)
        previous_emitted = ch
    return "".join(out)


def _should_join_without_space(prev: str, next_ch: str) -> bool:
    prev_cjk_like = is_cjk_compactable_char(prev) or is_cjk_punctuation(prev)
    next_cjk_like = is_cjk_compactable_char(next_ch) or is_cjk_punctuation(next_ch)
    return prev_cjk_like and next_cjk_like


def to_simplified(text: str) -> str:
    """The text in Simplified characters, one for one, so both scripts compare equal."""
    if sys.platform != "win32" or not text:
        return text
    # A character outside the basic plane takes two places.
    mapped = ctypes.create_unicode_buffer(len(text) * 2 + 1)
    _map_string("zh-CN", _LCMAP_SIMPLIFIED_CHINESE, text, -1, mapped, len(mapped), None, None, 0)
    return (mapped.value or text).translate(_ALSO_SIMPLIFIED)


# Marks Windows resolves out of a letterbox edge or a border. Sentence
# punctuation is deliberately absent: a trailing ？ or 。 is the subtitle.
_NOISE_MARKS = set("“”„‟‘’‚‛«»")


def _is_stray_mark(token: str) -> bool:
    return len(token) == 1 and (
        token.isdigit() or token in _NOISE_MARKS or (token.isascii() and not token.isalnum())
    )


def trim_edge_noise(text: str) -> str:
    """Drop stray characters stranded at either end of a CJK line.

    Both conditions have to hold: the characters stand alone, and the dialogue
    they are stranded against is CJK. That is what separates the bare "0" Windows
    resolves beside Chinese dialogue from the 7 in "Chapter 7".
    """
    tokens = text.split()
    if not tokens:
        return text.strip()

    leading = 0
    while leading < len(tokens) and _is_stray_mark(tokens[leading]):
        leading += 1
    trailing = 0
    while trailing < len(tokens) - leading and _is_stray_mark(tokens[-1 - trailing]):
        trailing += 1
    if leading + trailing >= len(tokens):
        return " ".join(tokens)

    start = leading if is_cjk_compactable_char(tokens[leading][0]) else 0
    end = len(tokens) - trailing
    if not is_cjk_compactable_char(tokens[end - 1][0]):
        end = len(tokens)
    return " ".join(tokens[start : max(end, start)])


def clean_cjk_text(text: str) -> str:
    return normalize_ocr_spaced_cjk(trim_edge_noise(collapse_whitespace(text)))


def format_subtitle_cue(text: str) -> str:
    """Undo file wrapping while retaining explicit changes of speaker."""
    rows = [row for row in text.split("\n") if row.strip()]
    if len(rows) > 1 and all(re.match(r"^\s*[-‐-―]\s*\S", row) for row in rows):
        return "\n".join(normalize_ocr_spaced_cjk(collapse_whitespace(row)) for row in rows)
    return normalize_ocr_spaced_cjk(collapse_whitespace(text))
