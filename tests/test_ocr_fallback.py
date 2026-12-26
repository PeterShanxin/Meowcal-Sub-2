"""Subtitles that appear in steps while no subtitle file is available."""

import asyncio
from time import perf_counter

import pytest

from meocosub2 import ocr_fallback
from meocosub2.ocr_fallback import _CueQueue, extends, run_ocr_fallback

INTERVAL_S = 0.02


async def play(steps, *, answers=None, delays=None):
    """Show each (text, seconds) step on screen and record what the viewer sees and when."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    shown: list[tuple[str, float]] = []
    requested: list[str] = []
    finished = asyncio.Event()

    async def read_text(_region) -> str:
        elapsed = loop.time() - started
        for text, seconds in steps:
            if elapsed < seconds:
                return text
            elapsed -= seconds
        finished.set()
        return ""

    async def translate(text: str) -> str:
        requested.append(text)
        await asyncio.sleep((delays or {}).get(text, 0))
        return (answers or {}).get(text, f"<{text}>")

    async def publish(text: str) -> None:
        shown.append((text, loop.time() - started))

    task = asyncio.create_task(
        run_ocr_fallback(lambda: (0, 0, 9, 9), read_text, translate, publish, INTERVAL_S, 5.0, None)
    )
    try:
        await asyncio.wait_for(finished.wait(), timeout=10)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return shown, requested


async def test_a_partial_line_is_replaced_before_it_is_ever_shown() -> None:
    shown, _ = await play(
        [("Where are", 0.12), ("Where are you going?", 0.4)], delays={"Where are": 0.25}
    )
    assert [text for text, _ in shown] == ["<Where are you going?>"]


@pytest.mark.parametrize(
    ("next_read", "displayed"),
    [("Where are you going?", None), ("Where are", "<Where are>"), ("We left", "<Where are>")],
)
def test_a_translated_part_waits_when_the_latest_read_completes_it(next_read, displayed) -> None:
    queue = _CueQueue(0.5)
    queue.observe("Where are", 1.0)
    queue.observe("Where are", 1.5)
    queue._waiting[0].answer = "<Where are>"
    queue.observe(next_read, 2.0)
    assert queue._next_display(perf_counter()) == displayed

    queue.observe(next_read, 2.5)
    if displayed is None:
        assert [cue.text for cue in queue._waiting] == [next_read]


# The part is shown at about 0.4 s and leaves the screen at 0.5 s. Its reading time ends at about
# 0.9 s, which is when an unrelated line may replace it.
@pytest.mark.parametrize(
    ("second", "replaces_at_once"), [("我能去吗？还是不能去？", True), ("他们走了", False)]
)
async def test_only_the_completed_line_cuts_the_reading_time(second, replaces_at_once) -> None:
    shown, requested = await play([("我能去", 0.5), (second, 0.7)], delays={"我能去": 0.35})
    assert requested == ["我能去", second]
    assert [text for text, _ in shown] == ["<我能去>", f"<{second}>"]
    assert (shown[1][1] < 0.7) is replaces_at_once


async def test_a_line_that_grows_twice_replaces_the_part_on_screen() -> None:
    first, second, third = "我能去", "我能去吗", "我能去吗还是不能去"
    shown, _ = await play(
        [(first, 0.7), (second, 0.06), (third, 0.7)], delays={first: 0.25, second: 0.3}
    )
    assert [text for text, _ in shown] == [f"<{first}>", f"<{third}>"]
    assert shown[1][1] < 0.95


async def test_a_failed_full_line_keeps_the_part_for_its_reading_time() -> None:
    shown, _ = await play(
        [("Where are", 0.5), ("Where are you going?", 0.7)],
        answers={"Where are you going?": ""},
        delays={"Where are": 0.35},
    )
    assert [text for text, _ in shown] == ["<Where are>", ""]
    assert shown[1][1] > 0.7


async def test_a_line_that_grows_late_is_a_new_line(monkeypatch) -> None:
    monkeypatch.setattr(ocr_fallback, "GROWS_WITHIN_S", 0.1)
    shown, _ = await play(
        [("Where are", 0.3), ("Where are you going?", 1.0)], delays={"Where are": 0.4}
    )
    assert [text for text, _ in shown] == ["<Where are>", "<Where are you going?>"]


@pytest.mark.parametrize(
    ("line", "partial", "expected"),
    [
        ("i can go", "i can", True),
        ("我能去吗", "我能去", True),
        ("他说我能去", "我能去", True),
        ("scant can", "can", True),
        ("나는 간다", "나는", True),
        ("i can't", "i can", False),
        ("scant", "can", False),
        ("나는", "나", False),
        ("route 125", "route 12", False),
        ("我能去", "我能去", False),
        ("我能去", "", False),
    ],
)
def test_extension_keeps_words_whole(line, partial, expected) -> None:
    assert extends(line, partial) is expected
