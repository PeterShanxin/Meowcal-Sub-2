"""Reading one subtitle file as the dialogue and its translation at once.

A large share of Chinese subtitle files are bilingual: every cue carries the
Chinese line and its English translation as two rows. Such a file is a source
subtitle and a target subtitle in one, and the translation it holds is the best
obtainable - it shares the cue rather than being matched to one by time overlap,
so it is aligned by construction, broken at the same sentence boundaries, and
written by whoever wrote the Chinese burned into the picture.

Measured on one episode's file: 444 of its 450 cues were bilingual, and the
English produced by pairing a separate target file against it differed on 25% to
64% of the episode depending on which file was picked.
"""

from __future__ import annotations

import logging
import re
from typing import NamedTuple

from meocosub2.credits import credit_positions, is_address
from meocosub2.models import SubtitleLine
from meocosub2.textnorm import is_cjk_char, is_hangul_char

logger = logging.getLogger(__name__)

# The share of a file's cues that must carry both scripts before it is read as
# bilingual. Well short of all of them: a real file leaves songs, signs and the
# occasional line untranslated, and the measured one carried both scripts on
# 98.7% of its cues. Set low enough to accept a file that is plainly bilingual,
# high enough that a monolingual file with a few stray Latin credits is not.
BILINGUAL_CUE_SHARE = 0.5
# Filtering target-script-only cues needs stronger evidence than splitting the
# rows that are present. Both measured bilingual files carried paired rows on
# more than 98% of their cues (444/450 and 489/493).
TARGET_ONLY_EXCLUSION_SHARE = 0.98


class BilingualReport(NamedTuple):
    """What splitting a file's cues by script found."""

    total_cues: int
    split_cues: int

    @property
    def is_bilingual(self) -> bool:
        return bool(self.total_cues) and self.split_cues >= self.total_cues * BILINGUAL_CUE_SHARE


def _rows_by_script(text: str) -> tuple[list[str], list[str]] | None:
    """The cue's rows split into the CJK-written ones and the rest.

    None when the rows do not divide - a cue in one script, wrapped or not, and
    a cue with nothing to divide. A web address translates nothing.
    """
    rows = [row for row in text.splitlines() if row.strip()]
    if len(rows) < 2:
        return None
    cjk = [row for row in rows if any(is_cjk_char(ch) for ch in row)]
    latin = [row for row in rows if not any(is_cjk_char(ch) for ch in row)]
    if not cjk or all(is_address(row) for row in latin):
        return None
    return cjk, latin


def split_bilingual(
    lines: list[SubtitleLine], source_language: str, target_language: str
) -> BilingualReport:
    """Fill each cue's `translated` from the other script already inside it.

    Written onto the lines the way `assign_target_translations` writes a paired
    file's, so everything downstream draws a split cue with no further wiring.

    Only tells apart scripts, not languages: the two rows have to be written
    differently for there to be anything to divide, so a pair of languages that
    share a script is left alone. Which row is the dialogue is decided by which
    script the source language is written in, not by which row comes first,
    because files disagree about the order.

    Rows that are plainly in another language than the target are still taken off
    the dialogue, but answer nothing.

    Nothing is written until the whole file has been read. A monolingual file
    carrying a translated credit or a sign would otherwise be left with a
    handful of cues holding answers, which preparation reads as a translation
    the file provides. Release credits are excluded before matching or gap
    filling, and so are target-script-only cues in a consistently bilingual
    file. Other source-script-only cues remain: an untranslated line may still
    be spoken dialogue.
    """
    if not _scripts_identify_the_pair(source_language, target_language):
        return BilingualReport(len(lines), 0)

    source_is_cjk = _language_is_cjk(source_language)
    divisions: list[tuple[int, SubtitleLine, str, str]] = []
    for position, line in enumerate(lines):
        divided = _rows_by_script(line.text)
        if divided is None:
            continue
        cjk_rows, latin_rows = divided
        own, other = (cjk_rows, latin_rows) if source_is_cjk else (latin_rows, cjk_rows)
        divisions.append((position, line, "\n".join(own), "\n".join(other)))

    report = BilingualReport(len(lines), len(divisions))
    if report.is_bilingual:
        split_positions = {position for position, _, _, _ in divisions}
        excluded = credit_positions(lines, split_positions)
        if report.split_cues >= report.total_cues * TARGET_ONLY_EXCLUSION_SHARE:
            excluded.update(
                position
                for position, line in enumerate(lines)
                if position not in split_positions and _target_script_only(line.text, source_is_cjk)
            )
        if excluded:
            lines[:] = [line for position, line in enumerate(lines) if position not in excluded]
            for position, line in enumerate(lines):
                line.index = position
        refused = _in_another_language([other for *_, other in divisions], target_language)
        for _, line, own, other in divisions:
            line.text = own
            line.translated = "" if refused else other
            line.translation_source = "human"
        logger.debug(
            "Subtitle file carries its own translation on %d of %d cues; excluded %d cues",
            report.split_cues,
            report.total_cues,
            report.total_cues - len(lines),
        )
        if refused:
            return BilingualReport(report.total_cues, 0)
    return report


def _target_script_only(text: str, source_is_cjk: bool) -> bool:
    has_cjk = any(is_cjk_char(ch) for ch in text)
    has_latin = any(ch.isalpha() and not is_cjk_char(ch) for ch in text)
    return (has_latin and not has_cjk) if source_is_cjk else (has_cjk and not has_latin)


# Languages whose subtitles are written in the scripts `is_cjk_char` covers.
# Compared as a prefix so that "zh-hans" and "zh" answer alike.
CJK_LANGUAGES = ("zh", "ja", "ko", "yue", "cmn")
# The one Latin-written language a row may be claimed to be. Script is all this
# module can read, and script does not separate English from Spanish - so a
# Chinese/English file asked for Spanish would otherwise be reported as carrying
# the Spanish the viewer asked for, and the session would quietly show English.
# Overwhelmingly these files pair a CJK language with English; where they do not,
# the file is simply not offered rather than offered as the wrong thing.
IDENTIFIABLE_LATIN_LANGUAGE = "en"


def _language_is_cjk(language: str) -> bool:
    code = language.lower().replace("_", "-").split("-")[0]
    return code.startswith(CJK_LANGUAGES)


def _scripts_identify_the_pair(source_language: str, target_language: str) -> bool:
    """Whether telling the scripts apart is enough to name both languages.

    One side has to be CJK-written and the other has to be the Latin-written
    language this can actually vouch for. Anything else leaves a row whose
    language is a guess, and a guess presented as the viewer's chosen language
    is worse than not offering it.
    """
    source_cjk = _language_is_cjk(source_language)
    if source_cjk == _language_is_cjk(target_language):
        return False
    latin_side = target_language if source_cjk else source_language
    return latin_side.lower().replace("_", "-").split("-")[0] == IDENTIFIABLE_LATIN_LANGUAGE


# Everyday characters that only one of the two Chinese scripts uses, in pairs.
SIMPLIFIED_ONLY = frozenset(
    "们这个来时为说对会过还没问让谁给吗钱里见开关门间话认识谢请现应该样点头发东车马鱼鸟"
    "儿听觉写读书买卖乐欢爱妈爷亲边远进运动办劳务实业经结红纸线终级绝难电脑气"
)
TRADITIONAL_ONLY = frozenset(
    "們這個來時為說對會過還沒問讓誰給嗎錢裡見開關門間話認識謝請現應該樣點頭發東車馬魚鳥"
    "兒聽覺寫讀書買賣樂歡愛媽爺親邊遠進運動辦勞務實業經結紅紙線終級絕難電腦氣"
)


_KANA = "\u3041-\u3096\u30a1-\u30fa"
_HANGUL = "\uac00-\ud7af"
_CHINESE_ROW = re.compile(f"^[^{_KANA}{_HANGUL}\n]+$", re.MULTILINE)
# What shows that a cue can be in a language. For Cantonese, everyday characters
# that written Mandarin seldom or never uses.
_SIGN_OF = {
    "ja": re.compile(f"[{_KANA}]"),
    "ko": re.compile(f"[{_HANGUL}]"),
    "yue": re.compile("[嘅咗喺哋嗰冇嚟啲嘢咁佢唔係㗎畀睇搵諗攞啱瞓]"),
    "zh": _CHINESE_ROW,
    "zht": _CHINESE_ROW,
}


def _in_another_language(texts: list[str], language: str) -> bool:
    """Whether fewer than a quarter of the translated cues can be in `language`.

    Weaker than `not is_written_in`, because the viewer chose this file: real
    Japanese and Cantonese have cues without a sign of their own, and a cue can
    hold Chinese beside the language asked for. Simplified and Traditional
    answer for each other, as in the search results.
    """
    sign = _SIGN_OF.get(language.lower().replace("_", "-").split("-")[0])
    return sign is not None and sum(bool(sign.search(text)) for text in texts) < len(texts) / 4


def is_written_in(texts: list[str], language: str) -> bool:
    """Whether the translation a file carries is in `language`, judged by script.

    `split_bilingual` tells the two halves of a cue apart. When the viewer changes
    the target, the other half can still be another CJK language: Chinese rows
    would pass for Japanese ones. Where the script does not settle it, the answer
    is no, except that a Latin half is taken for English as it is there.
    """
    text = "".join(texts)
    total = sum(is_cjk_char(ch) for ch in text)
    if language == IDENTIFIABLE_LATIN_LANGUAGE:
        return bool(text) and total < len(text) / 20
    if not total:
        return False
    hangul = sum(is_hangul_char(ch) for ch in text)
    kana = sum("\u3040" <= ch <= "\u30ff" for ch in text)
    if language == "ko":
        return hangul > total / 2
    if language == "ja":
        return kana > total / 5
    if language not in {"zh", "zht"} or hangul + kana > total / 50:
        return False
    simplified = sum(ch in SIMPLIFIED_ONLY for ch in text)
    traditional = sum(ch in TRADITIONAL_ONLY for ch in text)
    if language == "zht":
        return traditional > simplified
    return simplified > traditional
