"""Release credits in a bilingual file, and the dialogue that resembles them."""

import pytest

from meocosub2.bilingual import split_bilingual
from meocosub2.credits import credit_positions
from meocosub2.gapfill import unanswered
from meocosub2.matcher import SubtitleMatcher
from meocosub2.models import SubtitleLine

FIRST_LINE_MS = 7_460


def bilingual_file(*extra: tuple[int, int, str], pairs: int = 100) -> list[SubtitleLine]:
    """Dialogue every two seconds from 7.46 s, with one-script cues laid over it."""
    cues = [
        (FIRST_LINE_MS + i * 2000, FIRST_LINE_MS + i * 2000 + 1900, f"第{i}句话\nLine number {i}")
        for i in range(pairs)
    ]
    return [
        SubtitleLine(index=i, start_ms=start, end_ms=end, text=text)
        for i, (start, end, text) in enumerate(sorted([*cues, *extra]))
    ]


def left_to_translate(lines: list[SubtitleLine]) -> list[str]:
    split_bilingual(lines, "zh", "en")
    return [lines[position].text for position in unanswered(lines)]


# The layout measured in issue 56: four 4.5 s cues, 500 ms apart, over the opening dialogue.
CREDIT_BLOCK = (
    (1_450, 5_950, "本字幕由小鱼干字幕组翻译制作"),
    (6_450, 10_950, "未经许可 严禁转载"),
    (11_450, 15_950, "仅供学习交流，严禁用于商业用途"),
    (16_450, 20_950, "项目地址：https://example.com/subs/release"),
)


def test_a_credit_block_over_the_opening_is_neither_drawn_nor_translated() -> None:
    lines = bilingual_file(*CREDIT_BLOCK)

    assert left_to_translate(lines) == []
    assert [line.index for line in lines] == list(range(100))
    matcher = SubtitleMatcher(lines)
    assert matcher.line_at(3_000) is None
    assert matcher.line_at(8_000).target_text == "Line number 0"
    assert matcher.line_at(17_600).target_text == "Line number 5"


@pytest.mark.parametrize(
    "text",
    [
        "翻译：小明 校对：阿花 时间轴：Leo",
        "翻译：小明\n校对：阿花",
        "www.example.com",
        "更多字幕请访问\nhttps://example.com/subs",
        "本字幕仅供学习交流\n请于下载后24小时内删除",
        "小鱼干字幕组 www.example.com",
    ],
)
@pytest.mark.parametrize("start", [1_000, 9_000, 300_000])
def test_a_single_credit_cue_is_excluded(text, start) -> None:
    assert left_to_translate(bilingual_file((start, start + 4_000, text))) == []


def test_english_source_credits_are_excluded() -> None:
    lines = bilingual_file((1_000, 5_000, "Subtitles by Leo\nwww.example.com"))
    split_bilingual(lines, "en", "zh")
    assert unanswered(lines) == []


# Untranslated spoken lines that share words with credits.
LOOKALIKES = [
    "翻译：他说他不知道",
    "翻译呢？翻译在哪？",
    "谁来校对这份稿子？",
    "我在字幕组工作",
    "这篇报道请勿转载",
    "请在二十四小时内删除这份文件",
    "你去 www.example.com 看看",
    "这份资料仅供内部参考",
    "他们只想着盈利",
    "时间：三点半 地点：老地方",
    "制作人是谁？",
    "它的版权归我所有",
    "Translated by my grandfather, before the war",
    "The file was synced by accident",
]


@pytest.mark.parametrize("text", LOOKALIKES)
@pytest.mark.parametrize("start", [1_000, 9_000, 300_000])
def test_a_spoken_line_that_resembles_a_credit_stays(text, start) -> None:
    lines = bilingual_file((start, start + 4_000, text))
    source, target = ("en", "zh") if text.isascii() else ("zh", "en")
    split_bilingual(lines, source, target)
    assert [lines[position].text for position in unanswered(lines)] == [text]


def test_a_spoken_line_between_credits_stays() -> None:
    lines = bilingual_file(*CREDIT_BLOCK, (15_000, 16_900, "慢慢来 老大"))
    assert left_to_translate(lines) == ["慢慢来 老大"]


@pytest.mark.parametrize("text", [text for _, _, text in CREDIT_BLOCK])
def test_a_line_with_its_own_time_slot_stays_whatever_it_says(text) -> None:
    """A character reading a notice aloud is not drawn over the dialogue."""
    slot = FIRST_LINE_MS + 50 * 2000
    lines = [line for line in bilingual_file() if line.start_ms != slot]
    lines.insert(50, SubtitleLine(index=50, start_ms=slot, end_ms=slot + 1900, text=text))
    assert left_to_translate(lines) == [text]


def test_a_distant_credit_does_not_condemn_a_lookalike() -> None:
    lines = bilingual_file(*CREDIT_BLOCK, (60_000, 64_000, "这篇报道请勿转载"))
    assert left_to_translate(lines) == ["这篇报道请勿转载"]


def test_a_file_without_dialogue_pairs_offers_no_evidence() -> None:
    lines = [SubtitleLine(index=0, start_ms=0, end_ms=4_000, text="www.example.com")]
    assert credit_positions(lines, set()) == set()
    split_bilingual(lines, "zh", "en")
    assert [line.text for line in lines] == ["www.example.com"]
