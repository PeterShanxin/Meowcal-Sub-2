"""Watermarks and signs beside the subtitles, and the dialogue that must survive them."""

from itertools import cycle, islice
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from meocosub2 import capture, native_ocr
from meocosub2.native_ocr import OcrLine
from meocosub2.standing_text import StandingText

INTERVAL_S = 0.25
CUES = [
    "We have to leave before dark.",
    "I thought you were already gone.",
    "Where did you hide the letter?",
    "Nobody told me about the meeting.",
]


def line(text: str, *, y: float = 85, height: float = 50, centre: float = 600) -> OcrLine:
    width = len(text) * height * 0.45
    return OcrLine(text, centre - width / 2, y, width, height)


SMALL_MARK = OcrLine("SkyView TV", 1258, 96, 143, 27)
TALL_MARK = OcrLine("SkyView TV", 1180, 88, 230, 46)


def play(reads, standing=None, *, drop_small=True) -> list[str]:
    """What is left of each read, taken four times a second."""
    standing = standing or StandingText()
    return [
        " ".join(
            part.text for part in standing.remaining(read, at * INTERVAL_S, drop_small=drop_small)
        )
        for at, read in enumerate(reads)
    ]


def scene(mark: OcrLine | None, cues: int, *, joined: bool = False):
    """Cues of 1.75 s with a second between them, as (cue, read) pairs."""
    beside = [mark] if mark else []
    for text in islice(cycle(CUES), cues):
        cue = line(text)
        read = [cue, *beside]
        if joined and mark:
            end = mark.x + mark.width
            read = [OcrLine(f"{text} {mark.text}", cue.x, cue.y, end - cue.x, cue.height)]
        yield from [(text, read)] * 7
        yield from [("", beside)] * 4


@pytest.mark.parametrize(
    ("mark", "joined", "drop_small"),
    [
        (SMALL_MARK, False, True),
        (SMALL_MARK, False, False),
        (SMALL_MARK, True, False),
        (TALL_MARK, False, True),
        (TALL_MARK, True, False),
    ],
)
def test_a_watermark_is_left_out_once_dialogue_has_changed_beside_it(mark, joined, drop_small):
    cues, reads = zip(*scene(mark, 12, joined=joined), strict=True)
    left = play(reads, drop_small=drop_small)

    assert left[7] == "SkyView TV"  # the first gap still passes it on
    assert all(cue in text for cue, text in zip(cues, left, strict=True))
    settled = 4 * 11
    assert left[settled:] == list(cues[settled:])


def test_a_watermark_starts_to_be_left_out_between_cues():
    """Otherwise the cue on screen turns into a shorter line and is translated twice."""
    cues, reads = zip(*scene(TALL_MARK, 8), strict=True)
    left = play(reads)
    for start in range(0, len(cues), 11):
        assert len(set(left[start : start + 7])) == 1


def test_a_misread_of_the_watermark_is_left_out_too():
    standing = StandingText()
    play([read for _, read in scene(SMALL_MARK, 6)], standing)
    misread = OcrLine("SkyVlew TV", 1259, 97, 141, 26)
    assert standing.remaining([misread], 17.0, drop_small=True) == []


@pytest.mark.parametrize(
    "reads",
    [
        pytest.param([[line(CUES[0])]] * 240, id="paused"),
        pytest.param([[line(CUES[0], y=30), line(CUES[1])]] * 240, id="paused on two rows"),
        pytest.param([read for _, read in scene(None, 40)], id="ordinary dialogue"),
        pytest.param(
            ([[line("No.")]] * 6 + [[line("Yes.")]] * 6 + [[]] * 2) * 20, id="the same replies"
        ),
        pytest.param(
            [
                [line(CUES[i % 4], y=30), line(CUES[(i + 1) % 4])]
                for i in range(20)
                for _ in "12345"
            ],
            id="two changing rows",
        ),
        pytest.param(
            # The upper speaker holds for 6 s while the lower one says two lines.
            [[line(CUES[0], y=30), line(low)] for low in (CUES[1], CUES[2]) for _ in range(12)]
            + [[line(CUES[3], y=30)]] * 8,
            id="one row outlasts the other",
        ),
    ],
)
def test_dialogue_is_never_left_out(reads):
    expected = [" ".join(part.text for part in read) for read in reads]
    assert play(reads) == expected
    assert play(reads, drop_small=False) == expected


def test_other_words_in_its_place_make_it_dialogue_again():
    standing = StandingText()
    play([read for _, read in scene(SMALL_MARK, 6)], standing)
    credit = OcrLine("Episode Two", 1250, 96, 150, 27)
    assert play([[credit]] * 3, standing) == ["Episode Two"] * 3
    assert play([[SMALL_MARK]] * 3, standing) == ["SkyView TV"] * 3


def test_a_small_sign_that_changes_is_passed_on_again():
    sign, changed = (OcrLine(f"Room 10{n}", 1250, 96, 110, 27) for n in (1, 2))
    standing = StandingText()
    play([read for _, read in scene(sign, 6)], standing)
    assert play([[sign]] * 3, standing) == [""] * 3
    assert play([[changed]] * 4, standing) == ["", *["Room 102"] * 3]


def test_a_new_capture_area_starts_again():
    standing = StandingText()
    standing.follow((0, 0, 1440, 220))
    play([read for _, read in scene(SMALL_MARK, 6)], standing)
    standing.follow((0, 0, 1440, 220))
    assert standing.remaining([SMALL_MARK], 17.0, drop_small=True) == []
    standing.follow((0, 40, 1440, 220))
    assert standing.remaining([SMALL_MARK], 17.25, drop_small=True) == [SMALL_MARK]


def test_a_read_without_every_position_is_passed_on_whole():
    standing = StandingText()
    play([read for _, read in scene(SMALL_MARK, 6)], standing)
    read = [OcrLine("We left.", 0, 0, 0, 0), SMALL_MARK]
    assert standing.remaining(read, 17.0, drop_small=False) == read


@pytest.mark.parametrize("engine", ["windows", "ppOcrV6"])
async def test_the_reader_drops_a_watermark_but_keeps_every_cue(monkeypatch, engine):
    clock = 0.0
    read: list[OcrLine] = []
    reader = AsyncMock(side_effect=lambda *_args, **_options: read)
    monkeypatch.setattr(capture, "monotonic", lambda: clock)
    monkeypatch.setattr(
        capture,
        "prepare_ocr",
        AsyncMock(return_value=capture.OcrResolution("en-US", "en-US", engine=engine)),
    )
    monkeypatch.setattr(native_ocr, "recognize_windows_lines", reader)
    monkeypatch.setattr(native_ocr, "recognize_ppocr_lines", reader)
    standing = StandingText()
    seen = []
    for cue, lines in scene(SMALL_MARK, 8):
        read, clock = lines, clock + INTERVAL_S
        text = await capture.ocr_image(
            Image.new("RGB", (4, 2)), "en-US", engine=engine, standing=standing
        )
        seen.append((cue, text))

    assert all(cue in text for cue, text in seen)
    assert seen[44:] == [(cue, cue) for cue, _ in seen[44:]]
