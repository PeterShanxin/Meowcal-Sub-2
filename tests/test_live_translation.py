import asyncio
from unittest.mock import MagicMock

import pytest

from meocosub2 import live_translation
from meocosub2.config import AppConfig
from meocosub2.engine import EngineInstallError
from meocosub2.live_translation import LiveTranslator, open_live_translator
from meocosub2.models import PreparedRuntime
from meocosub2.names.table import NameTable

CARRIER = "My name is Holloway."


class Client:
    """Answers every line, and records what each request carried."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, list[tuple[str, str]]]] = []
        self.recent_lines: list[list[str]] = []
        self.release = asyncio.Event()
        self.release.set()
        self.rendering = "我叫霍洛威。"
        self.closed = False

    async def translate(self, text, source, target, context_lines=None, pairs=None, names=None):
        self.requests.append((text, list(names or [])))
        self.recent_lines.append(list(context_lines or []))
        await self.release.wait()
        if text == CARRIER:
            if not self.rendering:
                raise EngineInstallError("model files are missing")
            return self.rendering
        return f"译文{len(self.requests)}"

    async def close(self) -> None:
        self.closed = True

    @property
    def lines(self) -> list[str]:
        return [text for text, _ in self.requests]


@pytest.fixture
def client(monkeypatch) -> Client:
    monkeypatch.setattr(live_translation, "NAME_PAUSE_S", 0.0)
    return Client()


def translator(client: Client) -> LiveTranslator:
    return LiveTranslator(client, "en", "zh", NameTable(chinese_source=False))


async def pause() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_new_name_is_settled_in_the_pause_and_used_from_the_next_line(client) -> None:
    live = translator(client)
    await live.translate("Holloway, are you there?")
    assert client.lines == ["Holloway, are you there?"]
    await pause()
    assert client.lines[1:] == [CARRIER]
    await live.translate("I saw Holloway leave.")
    await live.translate("It is raining.")
    assert client.requests[2:] == [
        ("I saw Holloway leave.", [("Holloway", "霍洛威")]),
        ("It is raining.", []),
    ]


async def test_a_session_that_keeps_names_sends_no_recent_lines(client) -> None:
    keeping_names = translator(client)
    await keeping_names.translate("It is raining.")
    await keeping_names.translate("Take the umbrella.")
    assert client.recent_lines == [[], []]
    without = LiveTranslator(client, "ja", "zh")
    first = await without.translate("雨だ。")
    await without.translate("傘を持って。")
    assert client.recent_lines[2:] == [[], [first]]


async def test_a_line_already_waiting_goes_before_a_new_name(client) -> None:
    live = translator(client)
    await live.translate("Holloway, are you there?")
    client.release.clear()
    waiting = asyncio.create_task(live.translate("Run!"))
    await pause()
    assert client.lines == ["Holloway, are you there?", "Run!"]
    client.release.set()
    await waiting
    await pause()
    assert client.lines[2:] == [CARRIER]


async def test_a_repeated_line_is_answered_again_once_its_name_is_settled(client) -> None:
    live = translator(client)
    line = "Holloway, are you there?"
    first = await live.translate(line)
    assert await live.translate(line) == first
    await pause()
    settled = await live.translate(line)
    assert settled != first
    assert await live.translate(line) == settled


async def test_a_name_the_engine_could_not_answer_does_not_stop_the_session(client) -> None:
    client.rendering = ""
    live = translator(client)
    await live.translate("Holloway, are you there?")
    await pause()
    await live.translate("I saw Holloway leave.")
    await pause()
    assert client.lines == ["Holloway, are you there?", CARRIER, "I saw Holloway leave."]
    assert client.requests[-1][1] == []


async def test_closing_ends_a_name_request_in_progress(client) -> None:
    live = translator(client)
    await live.translate("Holloway, are you there?")
    client.release.clear()
    await pause()
    await live.close()
    assert client.closed
    assert len(asyncio.all_tasks()) == 1


@pytest.mark.parametrize(("with_source_file", "expected"), [(False, True), (True, False)])
async def test_only_a_session_without_a_source_file_keeps_names(
    monkeypatch, client, with_source_file, expected
) -> None:
    async def opened(_config):
        return client

    monkeypatch.setattr(live_translation, "open_translation_client", opened)
    source_files = [MagicMock()] if with_source_file else []
    runtime = PreparedRuntime("ocr_fallback", source_candidates=source_files)
    _, live = await open_live_translator(
        AppConfig(source_language="en", target_language="zh"), runtime
    )
    await live.translate("Holloway, are you there?")
    await pause()
    assert (CARRIER in client.lines) is expected
