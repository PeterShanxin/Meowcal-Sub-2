import pytest

from meocosub2.names.carriers import carrier, read_rendering
from meocosub2.names.chinese import ChineseDetector
from meocosub2.names.detector import Kind
from meocosub2.names.english import EnglishDetector
from meocosub2.names.table import NameTable


def chinese(*lines: str) -> dict[str, Kind]:
    detector = ChineseDetector()
    for line in lines:
        detector.feed(line)
    return detector.accepted


def english(*lines: str) -> dict[str, Kind]:
    detector = EnglishDetector()
    for line in lines:
        detector.feed(line)
    return detector.accepted


@pytest.mark.parametrize(
    ("lines", "name", "kind"),
    [
        (["林晓雨，你回来了"], "林晓雨", Kind.PERSON),
        (["段长风退了三步", "我看见段长风了"], "段长风", Kind.PERSON),
        (["方总，这个方案您看一下"], "方总", Kind.PERSON),
        (["芙莉莲大人在哪里"], "芙莉莲", Kind.PERSON),
        (["我在横滨市住了三年"], "横滨市", Kind.PLACE),
        (["我们抵达了艾尔德兰"], "艾尔德兰", Kind.PLACE),
        (["熊猫号收到求救信号", "熊猫号是我们的船"], "熊猫号", Kind.ORGANIZATION),
        (["龙吟剑在谁手里", "龙吟剑是师父留下的"], "龙吟剑", Kind.THING),
    ],
)
def test_chinese_names_are_found(lines: list[str], name: str, kind: Kind) -> None:
    assert chinese(*lines) == {name: kind}


def test_chinese_words_that_look_like_names_are_left_alone() -> None:
    assert not chinese(
        "成都的人说这个很好吃",
        "我今天真的很高兴",
        "方便的话，帮我把文件拿过来",
        "黄金又涨价了",
        "黄金周的时候人特别多",
        "江湖上的事，你别管",
        "万一他不来呢？",
        "万一他生气怎么办？",
        "马上就要下雨了",
        "我在上面等你",
        "明天要去医院看病",
        "他在县城上班",
        "我们去市中心吃饭吧",
        "这里的湖水很清",
        "整个城市都停电了",
    )


def test_a_name_seen_once_without_a_clear_cue_waits() -> None:
    assert not chinese("我看见许嘉文了")


def test_a_longer_name_replaces_the_shorter_one_inside_it() -> None:
    names = chinese("顾北，走了", "顾北辰，你等等我")
    assert list(names) == ["顾北辰"]


def test_traditional_names_keep_the_characters_on_screen() -> None:
    assert list(chinese("芙莉蓮大人在哪裡")) == ["芙莉蓮"]


@pytest.mark.parametrize(
    ("lines", "name", "kind"),
    [
        (["Holloway, are you there?"], "Holloway", Kind.PERSON),
        (["Did you see Detective Lane?"], "Lane", Kind.PERSON),
        (["We drove to Saltmere.", "Nobody leaves Saltmere."], "Saltmere", Kind.PLACE),
        (["They work for Port Ellis."], "Port Ellis", Kind.ORGANIZATION),
        (["Mark, did you finish?", "I will mark it later."], "Mark", Kind.PERSON),
    ],
)
def test_english_names_are_found(lines: list[str], name: str, kind: Kind) -> None:
    assert english(*lines) == {name: kind}


def test_english_words_that_look_like_names_are_left_alone() -> None:
    assert not english(
        "Mom, where are my shoes?",
        "Honestly, I forgot.",
        "Will you stop asking me that?",
        "Mark my words.",
        "See you on Friday.",
        "Thanks, buddy.",
    )


def test_captions_in_capitals_name_nobody() -> None:
    assert not english("WHERE ARE YOU GOING?", "I TOLD YOU TO WAIT HERE.")


def test_a_carrier_shows_the_model_a_name() -> None:
    assert carrier("小满", Kind.PERSON, chinese=True) == "我叫小满。"
    assert carrier("Saltmere", Kind.PLACE, chinese=False) == "I'm from Saltmere."


@pytest.mark.parametrize(
    ("translated", "kind", "to_chinese", "rendering"),
    [
        ("My name is Lin Xiaoyu.", Kind.PERSON, False, "Lin Xiaoyu"),
        ("I'm Frieren!", Kind.PERSON, False, "Frieren"),
        ("I come from Yokohama.", Kind.PLACE, False, "Yokohama"),
        ("I work at the Tianheng Group.", Kind.ORGANIZATION, False, "Tianheng Group"),
        ("This is the Longyin Sword.", Kind.THING, False, "Longyin Sword"),
        ("我叫霍洛威。", Kind.PERSON, True, "霍洛威"),
        ("我来自未来城。", Kind.PLACE, True, "未来城"),
        ("我從芝加哥來。", Kind.PLACE, True, "芝加哥"),
        ("我为光明线公司工作。", Kind.ORGANIZATION, True, "光明线公司"),
        ("这就是「黑剑」。", Kind.THING, True, "黑剑"),
        # Nothing usable: another sentence, or the name handed back unread.
        ("Hello there.", Kind.PERSON, False, ""),
        ("My name is 林晓雨.", Kind.PERSON, False, ""),
        ("我叫Holloway。", Kind.PERSON, True, ""),
    ],
)
def test_the_rendering_is_read_out_of_the_carrier(
    translated: str, kind: Kind, to_chinese: bool, rendering: str
) -> None:
    assert read_rendering(translated, kind, chinese=to_chinese) == rendering


def settle(table: NameTable, answers: dict[str, str]) -> None:
    while (request := table.next_request()) is not None:
        table.settle(request, answers.get(request.name, ""))


@pytest.mark.parametrize(
    ("source", "target", "covered"),
    [
        ("en", "zh", True),
        ("en-US", "zh-TW", True),
        ("zh", "en", True),
        ("zht", "zh", False),
        ("ja", "zh", False),
        ("zh", "ja", False),
        ("en", "fr", False),
    ],
)
def test_the_table_covers_chinese_and_english(source: str, target: str, covered: bool) -> None:
    assert (NameTable.for_languages(source, target) is not None) is covered


def test_a_name_is_offered_once_and_used_after_it_is_settled() -> None:
    table = NameTable(chinese_source=True)
    table.read("林晓雨，你回来了")
    request = table.next_request()
    assert request is not None
    assert request.sentence == "我叫林晓雨。"
    assert table.names_in("林晓雨去哪了") == []
    table.settle(request, "My name is Lin Xiaoyu.")
    assert table.next_request() is None
    assert table.names_in("林晓雨去哪了") == [("林晓雨", "Lin Xiaoyu")]
    assert table.names_in("我们走吧") == []


def test_a_name_the_model_could_not_render_is_left_out() -> None:
    table = NameTable(chinese_source=True)
    table.read("林晓雨，你回来了")
    settle(table, {"林晓雨": "Hello."})
    assert table.next_request() is None
    assert table.names_in("林晓雨来了") == []


def test_the_same_line_read_again_counts_once() -> None:
    table = NameTable(chinese_source=True)
    table.read("我看见许嘉文了")
    table.read("我看见许嘉文了 ")
    assert table.next_request() is None
    table.read("许嘉文说他不去")
    assert table.next_request() is not None


def test_english_names_match_whole_words_and_either_apostrophe() -> None:
    table = NameTable(chinese_source=False)
    table.read("O’Hara, wait.")
    table.read("Finch, go with her.")
    settle(table, {"O'Hara": "我叫奥哈拉。", "Finch": "我叫芬奇。"})
    assert table.names_in("Where's O'Hara?") == [("O'Hara", "奥哈拉")]
    assert table.names_in("Finch’s car is gone.") == [("Finch", "芬奇")]
    assert table.names_in("The Finchley road is closed.") == []
