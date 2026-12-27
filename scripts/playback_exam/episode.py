"""An invented episode: dialogue with known timing and three renderings of it.

Each line exists three times. The picture burns in one translator's Chinese,
the downloaded source file carries another translator's Chinese for the same
dialogue, and the target file carries English cut to its own boundaries. The
words are generated from a small phrase bank written for this exam, never taken
from a real subtitle.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

# (source wording, the picture's alternative wording, English)
SUBJECTS = [
    ("我", "我", "I"),
    ("你", "你", "you"),
    ("他", "那家伙", "he"),
    ("她", "那姑娘", "she"),
    ("我们", "咱们", "we"),
    ("他们", "那帮人", "they"),
    ("老板", "头儿", "the boss"),
    ("警察", "条子", "the police"),
    ("医生", "大夫", "the doctor"),
    ("妈妈", "老妈", "Mom"),
]
VERBS = [
    ("找到了", "找着了", "found"),
    ("弄丢了", "搞丢了", "lost"),
    ("看见了", "瞧见了", "saw"),
    ("修好了", "弄好了", "fixed"),
    ("带走了", "拿走了", "took"),
    ("藏起了", "收起了", "hid"),
    ("打开了", "拆开了", "opened"),
    ("卖掉了", "出手了", "sold"),
    ("送来了", "捎来了", "brought"),
    ("记住了", "记牢了", "remembered"),
    ("烧掉了", "烧光了", "burned"),
    ("偷走了", "顺走了", "stole"),
    ("寄出了", "邮走了", "posted"),
    ("借走了", "借去了", "borrowed"),
    ("扔掉了", "丢掉了", "threw away"),
    ("洗干净了", "洗好了", "cleaned"),
    ("包好了", "裹好了", "wrapped"),
    ("检查了", "查看了", "checked"),
    ("换掉了", "调换了", "swapped"),
    ("锁上了", "锁好了", "locked"),
]
OBJECTS = [
    ("钥匙", "钥匙串", "keys"),
    ("那封信", "那张信", "letter"),
    ("旧相机", "老相机", "old camera"),
    ("地图", "路线图", "map"),
    ("箱子", "皮箱", "suitcase"),
    ("那辆车", "那台车", "car"),
    ("合同", "协议", "contract"),
    ("照片", "相片", "photo"),
    ("药瓶", "药罐", "medicine bottle"),
    ("账本", "账簿", "ledger"),
    ("手表", "腕表", "watch"),
    ("录音带", "磁带", "tape"),
    ("雨伞", "伞", "umbrella"),
    ("面包", "馒头", "bread"),
    ("戒指", "指环", "ring"),
    ("护照", "证件", "passport"),
    ("钱包", "皮夹", "wallet"),
    ("电脑", "笔记本", "laptop"),
    ("钢琴", "琴", "piano"),
    ("花瓶", "瓶子", "vase"),
    ("毛毯", "毯子", "blanket"),
    ("硬盘", "移动硬盘", "hard drive"),
    ("信封", "封套", "envelope"),
    ("门票", "入场券", "tickets"),
]
PLACES = [
    ("在车站", "在火车站", "at the station"),
    ("在厨房", "在灶间", "in the kitchen"),
    ("在楼顶", "在天台", "on the roof"),
    ("在医院", "在诊所", "at the hospital"),
    ("在河边", "在岸边", "by the river"),
    ("在仓库", "在库房", "in the warehouse"),
    ("在学校", "在校园", "at school"),
    ("在桥下", "在桥底", "under the bridge"),
    ("在码头", "在港口", "at the pier"),
    ("在地下室", "在地窖", "in the basement"),
    ("在饭店", "在餐馆", "at the restaurant"),
    ("在山上", "在山顶", "on the hill"),
]
TIMES = [
    ("昨晚", "昨天夜里", "last night"),
    ("今天早上", "今早", "this morning"),
    ("刚才", "方才", "just now"),
    ("上周", "上礼拜", "last week"),
    ("半夜", "深夜", "at midnight"),
    ("前天", "前日", "the day before yesterday"),
    ("下午", "午后", "this afternoon"),
]
# Who a thing belongs to, so two lines about the same object still differ.
OWNERS = [
    ("我的", "我那", "my"),
    ("你的", "你那", "your"),
    ("他的", "他那", "his"),
    ("她的", "她那", "her"),
    ("新的", "崭新的", "the new"),
    ("那个旧", "那旧", "that old"),
]
# Replies that recur through an episode and only position can tell apart.
SHORT = [
    ("好的。", "好。", "OK."),
    ("什么？", "啥？", "What?"),
    ("谢谢。", "多谢。", "Thanks."),
    ("走吧。", "走。", "Let's go."),
    ("等等！", "等一下！", "Wait!"),
    ("真的吗？", "当真？", "Really?"),
    ("对不起。", "抱歉。", "Sorry."),
    ("快跑！", "跑！", "Run!"),
]
FILLERS = ["嘿，", "那个，", "其实", "听着，", "说真的，"]
ENDINGS = ["吧", "啊", "呢", "嘛"]


@dataclass(frozen=True)
class Event:
    """One line of dialogue as the video has it, in media milliseconds."""

    id: int
    start: int
    end: int
    source: str
    picture: str
    english: str
    short: bool


@dataclass(frozen=True)
class Cue:
    """A subtitle file cue in that file's own time, with the events it carries."""

    start: int
    end: int
    text: str
    events: tuple[int, ...]


@dataclass(frozen=True)
class Wording:
    """How often the picture's translation agrees with the source file's."""

    identical: float = 0.15
    light: float = 0.25


@dataclass(frozen=True)
class Episode:
    events: tuple[Event, ...]
    source: tuple[Cue, ...]
    target: tuple[Cue, ...]

    @property
    def end_ms(self) -> int:
        return max(event.end for event in self.events)


def _sentence(rng: random.Random) -> tuple[list[tuple[str, str, str]], str]:
    subject, verb, thing = rng.choice(SUBJECTS), rng.choice(VERBS), rng.choice(OBJECTS)
    if rng.random() < 0.5:
        owner = rng.choice(OWNERS)
        thing = (owner[0] + thing[0], owner[1] + thing[1], f"{owner[2]} {thing[2]}")
    shape = rng.random()
    if shape < 0.35:
        parts = [subject, verb, thing]
        english = f"{subject[2].capitalize()} {verb[2]} {_the(thing[2])}."
    elif shape < 0.6:
        place = rng.choice(PLACES)
        parts = [subject, place, verb, thing]
        english = f"{subject[2].capitalize()} {verb[2]} {_the(thing[2])} {place[2]}."
    elif shape < 0.85:
        when = rng.choice(TIMES)
        parts = [when, subject, verb, thing]
        english = f"{when[2].capitalize()}, {subject[2]} {verb[2]} {_the(thing[2])}."
    else:
        when, place = rng.choice(TIMES), rng.choice(PLACES)
        parts = [when, subject, place, verb, thing]
        english = f"{when[2].capitalize()}, {subject[2]} {verb[2]} {_the(thing[2])} {place[2]}."
    return parts, english


def _the(thing: str) -> str:
    return (
        thing
        if thing.split(" ")[0] in {"my", "your", "his", "her", "the", "that"}
        else f"the {thing}"
    )


def _picture(rng: random.Random, parts: list[tuple[str, str, str]], wording: Wording) -> str:
    roll = rng.random()
    if roll < wording.identical:
        return "".join(part[0] for part in parts) + "。"
    if roll < wording.identical + wording.light:
        swap = rng.randrange(len(parts))
        return "".join(p[1] if i == swap else p[0] for i, p in enumerate(parts)) + "。"
    # Another fansub: their own word choices, a lead-in and a sentence particle.
    words = [part[1] for part in parts]
    if len(words) > 3 and rng.random() < 0.4:
        words.pop(0)
    return rng.choice(FILLERS) + "".join(words) + rng.choice(ENDINGS) + "。"


def _timing(rng: random.Random, chars: int) -> int:
    return max(800, min(5_500, 600 + chars * 130 + rng.randint(-200, 400)))


def _gap(rng: random.Random, silence_share: float) -> int:
    roll = rng.random()
    if roll < silence_share:
        return rng.randint(30_000, 90_000)
    if roll < 0.25:
        return rng.randint(0, 120)
    if roll < 0.8:
        return rng.randint(150, 1_200)
    if roll < 0.95:
        return rng.randint(1_200, 5_000)
    return rng.randint(5_000, 25_000)


def events(
    rng: random.Random,
    length_ms: int = 22 * 60_000,
    wording: Wording = Wording(),
    overlap_share: float = 0.04,
    silence_share: float = 0.004,
) -> list[Event]:
    """Dialogue from a few seconds in until `length_ms`."""
    found: list[Event] = []
    at = rng.randint(2_000, 6_000)
    while at < length_ms:
        if rng.random() < 0.16:
            source, picture, english = rng.choice(SHORT)
            short = True
            if rng.random() < 0.5:
                picture = source
        else:
            parts, english = _sentence(rng)
            source = "".join(part[0] for part in parts) + "。"
            picture = _picture(rng, parts, wording)
            short = False
        start = at
        if found and rng.random() < overlap_share:
            # A second speaker cuts in before the first finishes.
            previous = found[-1]
            start = max(previous.start + 300, previous.end - rng.randint(300, 1_500))
        end = start + _timing(rng, len(picture))
        found.append(Event(len(found), start, end, source, picture, english, short))
        at = max(at, end) + _gap(rng, silence_share)
    return found


def _segment(
    rng: random.Random,
    found: list[Event],
    text_of,
    split: float,
    merge: float,
    jitter_ms: int,
) -> list[Cue]:
    """One translator's cue boundaries over the same dialogue."""
    cues: list[Cue] = []
    index = 0
    while index < len(found):
        event = found[index]
        following = found[index + 1] if index + 1 < len(found) else None
        lead, tail = rng.randint(-jitter_ms, jitter_ms), rng.randint(-jitter_ms, jitter_ms)
        if (
            following is not None
            and not event.short
            and not following.short
            and 0 <= following.start - event.end < 400
            and rng.random() < merge
        ):
            text = f"{text_of(event)} {text_of(following)}"
            cues.append(
                Cue(event.start + lead, following.end + tail, text, (event.id, following.id))
            )
            index += 2
            continue
        start, end = event.start + lead, event.end + tail
        words = text_of(event).split(" ")
        if end - start >= 3_000 and len(words) >= 2 and rng.random() < split:
            cut = start + (end - start) // 2
            middle = len(words) // 2
            cues.append(Cue(start, cut, " ".join(words[:middle]), (event.id,)))
            cues.append(Cue(cut, end, " ".join(words[middle:]), (event.id,)))
        else:
            cues.append(Cue(start, end, text_of(event), (event.id,)))
        index += 1
    return _tidy(cues)


def _split_cjk(text: str) -> str:
    # The source translator breaks long sentences at a clause; spaces mark
    # where, and the matcher closes them again when normalising.
    if len(text) < 9:
        return text
    middle = len(text) // 2
    return f"{text[:middle]} {text[middle:]}"


def _tidy(cues: list[Cue]) -> list[Cue]:
    """Keep each file sorted, positive and free of accidental overlaps.

    Overlaps the dialogue really has stay; jitter must not invent new ones.
    """
    cues.sort(key=lambda cue: cue.start)
    tidy: list[Cue] = []
    for cue in cues:
        start, end = cue.start, max(cue.start + 200, cue.end)
        if tidy:
            previous = tidy[-1]
            genuine = set(previous.events) != set(cue.events) and previous.end - start >= 300
            if previous.end > start and not genuine:
                tidy[-1] = Cue(
                    previous.start, max(previous.start + 200, start), previous.text, previous.events
                )
        tidy.append(Cue(max(0, start), end, cue.text, cue.events))
    return tidy


def build(seed: int, **kwargs) -> Episode:
    rng = random.Random(seed)
    found = events(rng, **kwargs)
    source = _segment(rng, found, lambda e: _split_cjk(e.source), 0.12, 0.05, 150)
    target = _segment(rng, found, lambda e: e.english, 0.12, 0.08, 200)
    return Episode(tuple(found), tuple(source), tuple(target))
