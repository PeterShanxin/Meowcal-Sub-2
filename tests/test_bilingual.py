"""Reading a bilingual subtitle file as a source and a translation at once."""

import pytest

from meocosub2.bilingual import split_bilingual
from meocosub2.gapfill import unanswered
from meocosub2.matcher import SubtitleMatcher
from meocosub2.models import SubtitleLine


def cues(*texts: str) -> list[SubtitleLine]:
    return [
        SubtitleLine(index=i, start_ms=i * 2000, end_ms=i * 2000 + 1500, text=text)
        for i, text in enumerate(texts)
    ]


def test_a_chinese_english_cue_becomes_a_line_and_its_translation() -> None:
    lines = cues("我们就跳进那缸酸\nwe jump into the vat of acid,")

    report = split_bilingual(lines, "zh", "en")

    assert report.split_cues == 1
    assert lines[0].text == "我们就跳进那缸酸"
    assert lines[0].translated == "we jump into the vat of acid,"


def test_the_translation_may_come_first() -> None:
    """Files disagree about which row leads; the script says which is which."""
    lines = cues("we jump into the vat of acid,\n我们就跳进那缸酸")

    split_bilingual(lines, "zh", "en")

    assert lines[0].text == "我们就跳进那缸酸"
    assert lines[0].translated == "we jump into the vat of acid,"


def test_a_korean_english_cue_splits_the_same_way() -> None:
    lines = cues("천천히 하세요 보스\nTake your time, boss.")

    split_bilingual(lines, "ko", "en")

    assert lines[0].text == "천천히 하세요 보스"
    assert lines[0].translated == "Take your time, boss."


def test_a_monolingual_file_is_left_exactly_as_it_was() -> None:
    lines = cues("我们就跳进那缸酸", "你不是个发明家么")

    report = split_bilingual(lines, "zh", "en")

    assert report.split_cues == 0
    assert [line.text for line in lines] == ["我们就跳进那缸酸", "你不是个发明家么"]
    assert [line.translated for line in lines] == ["", ""]


def test_a_cue_wrapped_across_rows_is_not_two_languages() -> None:
    """A wrapped English sentence is two rows of one script, not a pair."""
    lines = cues("Take your time,\nboss.")

    report = split_bilingual(lines, "en", "zh")

    assert report.split_cues == 0
    assert lines[0].text == "Take your time,\nboss."


def test_a_mixed_file_preserves_untranslated_dialogue_and_uncertain_credits() -> None:
    lines = cues(
        "我们就跳进那缸酸\nwe jump into the vat of acid,",
        "你不是个发明家么\nAren't you an inventor?",
        "慢慢来 老大",
        "Release credit",
    )

    report = split_bilingual(lines, "zh", "en")

    assert report.total_cues == 4
    assert report.split_cues == 2
    assert [line.text for line in lines] == [
        "我们就跳进那缸酸",
        "你不是个发明家么",
        "慢慢来 老大",
        "Release credit",
    ]
    assert unanswered(lines) == [2, 3]


def test_target_script_credits_never_reach_matching_or_gap_fill() -> None:
    lines = cues(
        "Release group credit",
        "你好\nHello",
        *(["再见\nGoodbye"] * 98),
        "Repository link",
        "谢谢\nThanks",
    )
    lines[0].end_ms = 5000
    lines[-2].end_ms = lines[-1].start_ms + 1000

    report = split_bilingual(lines, "zh", "en")
    matcher = SubtitleMatcher(lines)

    assert report.total_cues == 102
    assert report.split_cues == 100
    assert [line.index for line in lines] == list(range(100))
    assert lines[0].text == "你好"
    assert lines[-1].text == "谢谢"
    assert unanswered(lines) == []
    assert matcher.line_at(2500).target_text == "Hello"
    assert matcher.line_at(lines[-1].start_ms + 100).target_text == "Thanks"


def test_rare_source_script_dialogue_remains_matchable_and_fillable() -> None:
    lines = cues(*(["你好\nHello"] * 99), "未翻译的对白")

    report = split_bilingual(lines, "zh", "en")

    assert report.is_bilingual
    assert [line.index for line in lines] == list(range(100))
    assert lines[-1].text == "未翻译的对白"
    assert unanswered(lines) == [99]
    assert SubtitleMatcher(lines).match("未翻译的对白").line_index == 99


def test_unsplittable_cue_with_both_scripts_is_kept_for_dialogue() -> None:
    lines = cues("你好\nHello", "再见\nGoodbye", "谢谢 Thanks")

    split_bilingual(lines, "zh", "en")

    assert [line.text for line in lines] == ["你好", "再见", "谢谢 Thanks"]
    assert unanswered(lines) == [2]


def test_a_source_and_target_in_the_same_script_is_not_a_split() -> None:
    """Nothing to tell apart when both languages are written the same way."""
    lines = cues("Take your time, boss.\nTake your time, guv.")

    report = split_bilingual(lines, "en", "en")

    assert report.split_cues == 0


def test_more_than_two_rows_keeps_each_script_whole() -> None:
    lines = cues("我们就跳进那缸酸\n然后就没事了\nwe jump into the vat of acid,\nand that is that")

    split_bilingual(lines, "zh", "en")

    assert lines[0].text == "我们就跳进那缸酸\n然后就没事了"
    assert lines[0].translated == "we jump into the vat of acid,\nand that is that"


def test_a_handful_of_stray_latin_rows_is_not_a_bilingual_file() -> None:
    """Credits and signs appear in an otherwise monolingual file."""
    lines = cues(*["我们就跳进那缸酸"] * 9, "片尾曲\nEnd credits")

    report = split_bilingual(lines, "zh", "en")

    assert report.split_cues == 1
    assert not report.is_bilingual


def test_a_spanish_target_is_not_answered_by_an_english_row() -> None:
    """Script cannot tell English from Spanish, so it must not claim to.

    A Chinese/English file asked for Spanish would otherwise be reported as
    carrying Spanish, and the session would quietly show English instead.
    """
    lines = cues("我们就跳进那缸酸\nwe jump into the vat of acid,")

    report = split_bilingual(lines, "zh", "es")

    assert report.split_cues == 0
    assert lines[0].translated == ""
    assert lines[0].text == "我们就跳进那缸酸\nwe jump into the vat of acid,"


def test_an_english_source_against_a_chinese_target_still_splits() -> None:
    lines = cues("we jump into the vat of acid,\n我们就跳进那缸酸")

    split_bilingual(lines, "en", "zh")

    assert lines[0].text == "we jump into the vat of acid,"
    assert lines[0].translated == "我们就跳进那缸酸"


def test_a_file_below_the_gate_is_left_completely_untouched() -> None:
    """The gate has to be decided before anything is written, not after.

    Rewriting first left a monolingual file holding a few answers, which
    preparation reads as a translation the file provides.
    """
    lines = cues(*["我们就跳进那缸酸"] * 9, "片尾曲\nEnd credits")

    report = split_bilingual(lines, "zh", "en")

    assert not report.is_bilingual
    assert lines[9].text == "片尾曲\nEnd credits"
    assert all(line.translated == "" for line in lines)


CHINESE = ["这艘纸船漂过了桥", "你好", "我们还在等他", "鬼灭の刃", "不要走", "谁开的门"]
TRADITIONAL = ["這艘紙船漂過了橋", "你好", "我們還在等他", "關係", "不要走", "誰開的門"]
JAPANESE = ["紙の船が通った", "了解", "彼を待っている", "誰だ", "行くな", "ドアを開けて"]
MOSTLY_KANJI = [
    "全艦前進",
    "敵艦隊発見",
    "第三小隊応答せよ",
    "作戦開始",
    "了解",
    "政府は対策を決定",
]
KOREAN = ["종이배가 지나갔다", "안녕", "그를 기다린다", "가자", "가지 마", "누가 열었어"]
CANTONESE = ["隻紙船漂過咗條橋", "早晨", "我哋等緊佢", "多謝", "唔好走", "邊個開門"]


def beside(*columns: list[str]) -> list[str]:
    return ["\n".join(rows) for rows in zip(*columns, strict=True)]


@pytest.mark.parametrize(
    ("rows", "languages"),
    [
        (CHINESE, {"zh", "zht", "zh-hk"}),
        (TRADITIONAL, {"zh", "zht", "zh-hk"}),
        (JAPANESE, {"ja"}),
        (MOSTLY_KANJI, {"zh", "zht", "zh-hk", "ja"}),
        (KOREAN, {"ko"}),
        (CANTONESE, {"zh", "zht", "zh-hk", "yue"}),
        (beside(CHINESE, TRADITIONAL, JAPANESE), {"zh", "zht", "zh-hk", "ja"}),
        (beside(CHINESE, KOREAN), {"zh", "zht", "zh-hk", "ko"}),
        (beside(TRADITIONAL, CANTONESE), {"zh", "zht", "zh-hk", "yue"}),
    ],
)
def test_rows_in_another_language_are_not_taken_for_the_target(
    rows: list[str], languages: set[str]
) -> None:
    kept = set()
    for target in ("zh", "zht", "zh-hk", "ja", "ko", "yue"):
        lines = cues(*(f"The paper boat\n{row}" for row in rows))
        report = split_bilingual(lines, "en", target)
        carried = [line.translated for line in lines]
        # Refused rows still leave the dialogue on its own.
        assert [line.text for line in lines] == ["The paper boat"] * len(rows)
        assert (carried, report.split_cues) in [(rows, len(rows)), ([""] * len(rows), 0)]
        if report.is_bilingual:
            kept.add(target)
    assert kept == languages
