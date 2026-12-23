"""Finding the release credits a bilingual subtitle file carries as cues.

In a file whose cues hold a line and its translation, a cue in one script is a
credit, a sign, a song, or a spoken line nobody translated. Nothing about its
script says which, so a credit has to show it twice over: by where it sits, on
top of the dialogue or outside it, and by what it says. A spoken line keeps its
place whenever either is missing.
"""

from __future__ import annotations

import re

from meocosub2.models import SubtitleLine

# Two separate signs are needed, because each one alone also turns up in dialogue: an
# interpreter's speaker label, a web address read aloud, a character quoting a notice.
MIN_EVIDENCE = 2
# Credits come as a block, so a cue with one sign can take the other from a neighbour. The
# measured block left 500 ms between its cues.
BLOCK_GAP_MS = 5000

_ADDRESS = re.compile(
    r"(?:https?://|www\.)\S+"
    r"|(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:com|net|org|info|cn|cc|tv|me|io|xyz|club)(?:/\S*)?(?![\w.])",
    re.IGNORECASE,
)
# A role with a name after it. What an interpreter says runs longer than a name.
_STAFF = re.compile(
    r"(?:翻译|翻譯|听译|聽譯|校对|校對|校订|校訂|时间轴|時間軸|后期|後期|压制|壓制"
    r"|片源|监制|監製|总监|總監|字幕)\s*[:：]\s*"
    r"(?:[a-z0-9_.-]+|[\u4e00-\u9fff]{1,4})(?![\u4e00-\u9fff])",
    re.IGNORECASE,
)
_ENGLISH_STAFF = re.compile(
    r"^\W*(?:(?:subtitles?|captions?|subbed|captioned|synced|synchronized|sync|resync(?:ed)?"
    r"|corrected|corrections|translated|translation|timing|timed|encoded|ripped)"
    r"(?:\s*(?:,|&|and)\s*|\s+))+by\s*:?\s+[\w.@-]+(?:\s+[\w.@-]+){0,2}\W*$",
    re.IGNORECASE | re.MULTILINE,
)
_RELEASE = (
    re.compile(r"字幕[组組社]"),
    re.compile(r"本(?:片|剧|劇)?字幕"),
    re.compile(r"[仅僅]供.{0,8}(?:学习|學習|交流|试看|試看|参考|參考)"),
    re.compile(r"(?:商业|商業)(?:用途|目的|使用)|[盈牟]利"),
    re.compile(r"[转轉][载載]"),
    re.compile(r"(?:24|二十四)\s*(?:个|個)?小[时時][内內].{0,4}[删刪]除"),
    re.compile(r"[版著]作?[权權].{0,8}(?:所有|归|歸)"),
    re.compile(r"\bnot for (?:sale|commercial use|resale)\b", re.IGNORECASE),
    re.compile(r"\bdo not (?:redistribute|re-?upload)\b", re.IGNORECASE),
)


def is_address(row: str) -> bool:
    return bool(_ADDRESS.fullmatch(row.strip()))


def _evidence(text: str) -> int:
    """How many separate signs of a credit the text carries."""
    signs = len(_STAFF.findall(text)) + sum(bool(sign.search(text)) for sign in _RELEASE)
    if _ENGLISH_STAFF.search(text):
        signs += 1
    if _ADDRESS.search(text):
        # An address that is a whole row was put there to be read, not spoken.
        signs += MIN_EVIDENCE if any(map(is_address, text.splitlines())) else 1
    return signs


def credit_positions(lines: list[SubtitleLine], dialogue: set[int]) -> set[int]:
    """Which of the cues outside `dialogue`, by position, are release credits."""
    if not dialogue:
        return set()
    spoken = [lines[position] for position in sorted(dialogue)]
    opening = min(line.start_ms for line in spoken)
    ending = max(line.end_ms for line in spoken)

    signs: dict[int, int] = {}
    for position, line in enumerate(lines):
        if position in dialogue:
            continue
        found = _evidence(line.text)
        if found and (
            line.end_ms <= opening
            or line.start_ms >= ending
            or any(
                line.start_ms < other.end_ms and other.start_ms < line.end_ms for other in spoken
            )
        ):
            signs[position] = found

    credits: set[int] = set()
    block: list[int] = []
    for position in [*signs, None]:
        if block and (
            position is None
            or lines[position].start_ms - max(lines[p].end_ms for p in block) > BLOCK_GAP_MS
        ):
            if sum(signs[p] for p in block) >= MIN_EVIDENCE:
                credits.update(block)
            block = []
        if position is not None:
            block.append(position)
    return credits
