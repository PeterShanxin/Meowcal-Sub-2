"""Changing the target language of a running session."""

import asyncio
from dataclasses import replace
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from meocosub2.auth import TOKEN_HEADER
from meocosub2.bilingual import is_written_in, split_bilingual
from meocosub2.config import load_config
from meocosub2.engine import EngineInstallError
from meocosub2.errors import TranslationError
from meocosub2.live_translation import LiveTranslator
from meocosub2.models import PreparedRuntime, SourceSubtitleCandidate
from meocosub2.overlay.title_identity import result_belongs_to_match
from meocosub2.subtitle_sources import (
    AggregatedSearchCatalog,
    AggregatedSubtitleResult,
    AggregatedTitleMatch,
)
from meocosub2.subtitles import align_subtitles, load_subtitle_file
from tests.conftest import TEST_TOKEN, studio_client
from tests.test_subtitle_editor import editor_server
from tests.test_watch_history import _state, _work

JAPANESE = (
    "1\n00:00:01,000 --> 00:00:02,000\n\u4eba\u5de5\u5b57\u5e55\u4e00\n\n"
    "2\n00:00:03,000 --> 00:00:04,000\n\u4eba\u5de5\u5b57\u5e55\u4e8c\n"
)
EPISODE = AggregatedTitleMatch(
    id="episode",
    title="Pilot",
    year=2020,
    imdb_id="tt0000001",
    tmdb_id=None,
    media_type="episode",
    season=1,
    episode=2,
    parent_title="Paper Lanterns",
)


def result(result_id: str, language: str, **changes) -> AggregatedSubtitleResult:
    values = {
        "match_id": "elsewhere",
        "provider": "demo",
        "provider_label": "Demo",
        "title": "Paper Lanterns S01E02",
        "year": 2020,
        "imdb_id": "tt0000001",
        "media_type": "episode",
        "download_count": 0,
        "file_name": f"{result_id}.srt",
        "season": 1,
        "episode": 2,
        "parent_title": "Paper Lanterns",
        "provider_result": SimpleNamespace(display_label=lambda: result_id),
        **changes,
    }
    return AggregatedSubtitleResult(result_id=result_id, language=language, **values)


@pytest.fixture
def screen(monkeypatch):
    """What OCR reads, one line until it is changed."""
    shown = SimpleNamespace(text="Hello world")

    async def ocr(*_args, **_kwargs) -> str:
        await asyncio.sleep(0)
        return shown.text

    monkeypatch.setattr("meocosub2.sync.ocr_image", ocr)
    monkeypatch.setattr("meocosub2.sync.capture_region", lambda region: MagicMock())
    monkeypatch.setattr(
        "meocosub2.overlay.live_session._open_index",
        AsyncMock(side_effect=EngineInstallError("no index")),
    )
    monkeypatch.setattr("meocosub2.overlay.controller.engine.ensure_ready", AsyncMock())
    return shown


@pytest.fixture
def translators(monkeypatch):
    """The AI answers with the language it was asked for."""
    opened: dict[str, MagicMock] = {}

    async def open_it(config, runtime=None):
        language = config.target_language
        client = MagicMock(close=AsyncMock())
        client.translate = AsyncMock(side_effect=lambda text, *a, **k: f"{language}:{text}")
        opened[language] = client
        return client, LiveTranslator(client, config.source_language, language)

    monkeypatch.setattr("meocosub2.overlay.live_session.open_live_translator", open_it)
    return opened


async def running(tmp_path: Path, mocker, runtime: PreparedRuntime | None = None):
    mocker.patch(
        "meocosub2.overlay.controller.prepare_ocr",
        return_value=SimpleNamespace(warning_message="", engine="windows", available=True),
    )
    server = editor_server(tmp_path)
    controller = server.controller
    controller.config = replace(
        controller.config, capture_interval_ms=10, source_language="en", target_language="zh"
    )
    controller._state.prepared_session.feature_id = "episode"
    controller._search_catalog = AggregatedSearchCatalog(matches=[EPISODE], results=[])
    if runtime is not None:
        controller._prepared_runtime = runtime
        controller._state.prepared_session.session_mode = "ocr_fallback"
    await controller.start_session("initial")
    return server


async def change_on_the_live_controls(server, language: str) -> int:
    # In the loop that runs the session, where TestClient would use its own.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(server.app),
        base_url="http://testserver",
        headers={TOKEN_HEADER: TEST_TOKEN},
    ) as client:
        answer = await client.post("/api/session/target-language", json={"language": language})
    return answer.status_code


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


async def shows(controller, text: str) -> None:
    await until(lambda: controller._state.last_subtitle == text)


async def test_ai_takes_over_the_matched_line_and_the_match_is_kept(
    tmp_path, mocker, screen, translators
):
    controller = (await running(tmp_path, mocker)).controller
    await shows(controller, "你好世界")
    session = controller._live._session
    anchor = session._timeline.anchor_ms
    matcher = session._matchers["source-1"]

    answer = await controller.change_target_language("ja")

    assert answer == {"language": "ja", "targetFileId": None, "usesFile": False}
    await shows(controller, "ja:Hello world")
    assert controller._live._session is session
    assert session._matchers["source-1"] is matcher
    assert session._timeline.anchor_ms == anchor
    assert load_config(tmp_path / "config.toml").target_language == "ja"
    prepared = controller._state.prepared_session
    assert (prepared.target_match_mode, prepared.used_translation) == ("local_translation", True)

    # Going back finds the file and the lines it had before.
    await controller.change_target_language("zh")
    await shows(controller, "你好世界")
    assert controller._state.prepared_session.target_file_id == "target-1"
    await controller.stop_session()
    translators["ja"].close.assert_awaited_once()


async def test_a_file_for_the_same_episode_is_found_and_used(tmp_path, mocker, screen, translators):
    controller = (await running(tmp_path, mocker)).controller
    path = tmp_path / "found.srt"
    path.write_text(JAPANESE, encoding="utf-8")
    controller._aggregator = SimpleNamespace(
        search_catalog=AsyncMock(
            return_value=AggregatedSearchCatalog(
                matches=[],
                results=[
                    result("next-episode", "ja", episode=3, download_count=9),
                    result("found", "ja"),
                ],
            )
        ),
        download=AsyncMock(return_value=path),
    )
    await shows(controller, "你好世界")

    answer = await controller.change_target_language("ja")

    assert answer["targetFileId"] == "found" and answer["usesFile"]
    await shows(controller, "人工字幕一")
    assert controller._aggregator.search_catalog.await_args.args == (
        "Paper Lanterns S01E02",
        "ja",
    )
    # The studio offers what the session uses.
    assert [item["resultId"] for item in controller._state.search_results] == ["found"]
    assert controller._state.selected_target_file_id == "found"
    assert not translators
    await controller.stop_session()


@pytest.mark.parametrize("language", ["ja", "zht"])
async def test_the_history_remembers_the_files_that_were_on_screen_last(
    tmp_path, mocker, screen, translators, language
):
    server = await running(tmp_path, mocker)
    controller, history = server.controller, server.controller.watch_history
    series = _work("Paper Lanterns", {1: [2, 3]})
    series["seasons"][0]["episodes"][0]["matchId"] = "episode"
    history.record(_state(_work("Harbor"), "film:Harbor"))
    controller._state.search_works = [series]
    history.record(controller.state_snapshot())
    path = tmp_path / "found.srt"
    path.write_text(JAPANESE, encoding="utf-8")
    controller._aggregator = SimpleNamespace(
        search_catalog=AsyncMock(
            return_value=AggregatedSearchCatalog(matches=[], results=[result("found", language)])
        ),
        download=AsyncMock(return_value=path),
    )

    for code, file_id in [(language, "found"), ("zh", "target-1"), ("ko", None)]:
        assert await change_on_the_live_controls(server, code) == 200
        assert [title.title for title in history.titles([])] == ["Paper Lanterns", "Harbor"]
        watched = history.titles([])[0]
        assert (watched.sourceResultId, watched.targetResultId) == ("source-1", file_id)
        assert (watched.episode, watched.next.episode) == (2, 3)

    await controller.stop_session()


async def test_a_change_that_the_history_cannot_take_still_counts(
    tmp_path, mocker, screen, translators
):
    server = await running(tmp_path, mocker)
    controller = server.controller
    controller._state.search_works = [_work("Paper Lanterns", primaryMatchId="episode")]
    mocker.patch("meocosub2.overlay.watch_history.replace_file", side_effect=PermissionError)
    assert await change_on_the_live_controls(server, "ja") == 200
    assert [title.title for title in controller.watch_history.titles([])] == ["Paper Lanterns"]

    async def lookup_ends() -> None:
        """An episode lookup clears the prepared session, also while another one runs."""
        controller._state.prepared_session = None

    mocker.patch.object(controller, "_emit_app_state", lookup_ends)
    assert await change_on_the_live_controls(server, "ko") == 200
    await controller.stop_session()


async def test_a_session_that_reads_the_screen_goes_on_in_the_new_language(
    tmp_path, mocker, screen, translators
):
    runtime = PreparedRuntime("ocr_fallback")
    controller = (await running(tmp_path, mocker, runtime)).controller
    await shows(controller, "zh:Hello world")

    await controller.change_target_language("ja")

    await shows(controller, "ja:Hello world")
    assert controller._state.subtitle_match == "translating"
    task = controller._sync_task
    await controller.stop_session()
    assert task.cancelled() and controller._live is None


async def test_the_last_choice_wins_and_a_stop_wins_over_both(
    tmp_path, mocker, screen, translators
):
    controller = (await running(tmp_path, mocker)).controller
    release = asyncio.Event()

    async def search(*_args):
        await release.wait()
        return []

    mocker.patch("meocosub2.overlay.controller.search_title", new=search)
    first = asyncio.create_task(controller.change_target_language("ja"))
    await asyncio.sleep(0.02)
    second = asyncio.create_task(controller.change_target_language("ko"))
    await asyncio.sleep(0.02)
    release.set()
    with pytest.raises(RuntimeError, match="session changed"):
        await first
    await second
    assert controller.config.target_language == "ko"

    release.clear()
    late = asyncio.create_task(controller.change_target_language("fr"))
    await asyncio.sleep(0.02)
    await controller.stop_session()
    release.set()
    with pytest.raises(RuntimeError, match="session changed"):
        await late
    assert controller.config.target_language == "ko"


def provider(tmp_path: Path, found: list[AggregatedSubtitleResult], release: asyncio.Event):
    """Answers every search with `found`, once released. No two searches score a file the same."""
    scores = count()
    path = tmp_path / "found.srt"
    path.write_text(JAPANESE, encoding="utf-8")

    async def search_catalog(*_args) -> AggregatedSearchCatalog:
        await release.wait()
        results = [replace(item, match_score=next(scores)) for item in found]
        return AggregatedSearchCatalog(matches=[], results=results)

    return SimpleNamespace(search_catalog=search_catalog, download=AsyncMock(return_value=path))


@pytest.mark.parametrize("listed", [True, False])
async def test_a_simplified_file_is_not_shown_as_traditional(
    tmp_path, mocker, screen, translators, listed
):
    controller = (await running(tmp_path, mocker)).controller
    simplified = result("simplified", "zh", match_id="episode")
    controller._search_catalog.results.extend([simplified] if listed else [])
    release = asyncio.Event()
    release.set()
    controller._aggregator = provider(tmp_path, [simplified], release)
    await shows(controller, "你好世界")

    answer = await controller.change_target_language("zht")

    assert answer == {"language": "zht", "targetFileId": None, "usesFile": False}
    await shows(controller, "zht:Hello world")
    await controller.stop_session()


async def test_a_language_chosen_twice_lists_its_file_once(tmp_path, mocker, screen, translators):
    controller = (await running(tmp_path, mocker)).controller
    release = asyncio.Event()
    controller._aggregator = provider(tmp_path, [result("found", "ja")], release)
    choices = [asyncio.create_task(controller.change_target_language("ja")) for _ in range(2)]
    await asyncio.sleep(0.02)
    release.set()
    await asyncio.gather(*choices, return_exceptions=True)
    assert [item["resultId"] for item in controller._state.search_results] == ["found"]
    await controller.stop_session()


async def test_going_back_before_the_change_is_ready_keeps_the_viewers_own_file(
    tmp_path, mocker, screen, translators
):
    controller = (await running(tmp_path, mocker)).controller
    controller._search_catalog.results.append(result("popular", "zh", match_id="episode"))
    release = asyncio.Event()
    controller._aggregator = provider(tmp_path, [], release)
    await shows(controller, "你好世界")

    left = asyncio.create_task(controller.change_target_language("ja"))
    await asyncio.sleep(0.02)
    answer = await controller.change_target_language("zh")
    release.set()
    with pytest.raises(RuntimeError, match="session changed"):
        await left

    assert answer["targetFileId"] == "target-1"
    controller._aggregator.download.assert_not_awaited()
    await controller.stop_session()


async def test_the_old_language_stays_when_nothing_can_translate(
    tmp_path, mocker, monkeypatch, screen, translators
):
    controller = (await running(tmp_path, mocker)).controller
    await shows(controller, "你好世界")
    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.ensure_ready",
        AsyncMock(side_effect=EngineInstallError("missing")),
    )
    for language, error in [("ja", TranslationError), ("en", ValueError), ("xx", ValueError)]:
        with pytest.raises(error):
            await controller.change_target_language(language)
    assert controller.config.target_language == "zh"
    assert controller._state.last_subtitle == "你好世界"
    await controller.stop_session()


@pytest.mark.parametrize("found", [None, "english"])
async def test_a_file_without_a_language_is_not_taken_for_english(
    tmp_path, mocker, screen, translators, found
):
    controller = (await running(tmp_path, mocker)).controller
    controller._state.prepared_session.source_language = "ja"
    unknown = result("unknown", "", match_id="episode", download_count=9)
    controller._search_catalog.results.append(unknown)
    path = tmp_path / "found.srt"
    path.write_text(JAPANESE, encoding="utf-8")
    controller._aggregator = SimpleNamespace(
        search_catalog=AsyncMock(
            return_value=AggregatedSearchCatalog(
                matches=[], results=[result(found, "en")] if found else []
            )
        ),
        download=AsyncMock(return_value=path),
    )
    await shows(controller, "你好世界")

    answer = await controller.change_target_language("en")

    assert (answer["targetFileId"], answer["usesFile"]) == (found, bool(found))
    await shows(controller, "人工字幕一" if found else "en:Hello world")
    # The viewer can still pick it from the list.
    assert "unknown" in [item["resultId"] for item in controller._state.search_results]
    await controller.stop_session()


@pytest.mark.parametrize(
    ("error", "status"), [(ValueError, 400), (RuntimeError, 409), (TranslationError, 503)]
)
def test_a_refused_change_says_why(tmp_path, error, status):
    server = editor_server(tmp_path)
    server.controller.change_target_language = AsyncMock(side_effect=error("the reason"))
    with studio_client(server) as client:
        answer = client.post("/api/session/target-language", json={"language": "ja"})
    assert (answer.status_code, answer.json()["detail"]) == (status, "the reason")


def test_a_style_preview_is_shown_and_not_saved(tmp_path):
    server = editor_server(tmp_path)
    emitted = []
    server.app_connections.publish = emitted.append
    with studio_client(server) as client:
        client.post("/api/overlay/style-preview", json={"overlay": {"fontSize": 40}})
    assert emitted[-1]["style"]["fontSize"] == 40 and emitted[-1]["sample"]
    assert server.controller.config.overlay_font_size == 28
    assert not (tmp_path / "config.toml").exists()


ROWS = {
    "zh": [
        "\u8fd9\u8258\u7eb8\u8239\u6f02\u8fc7\u4e86\u6865",
        "\u6211\u4eec\u8fd8\u5728\u7b49\u4ed6\u56de\u6765",
    ],
    "zht": [
        "\u9019\u8258\u7d19\u8239\u6f02\u904e\u4e86\u6a4b",
        "\u6211\u5011\u9084\u5728\u7b49\u4ed6\u56de\u4f86",
    ],
    "ja": [
        "\u7d19\u306e\u8239\u304c\u6a4b\u306e\u4e0b\u3092\u901a\u3063\u305f",
        "\u5f7c\u306e\u5e30\u308a\u3092\u5f85\u3063\u3066\u3044\u308b",
    ],
    "ko": ["\uc885\uc774\ubc30\uac00 \ub2e4\ub9ac\ub97c \uc9c0\ub098\uac14\ub2e4"],
    "en": ["The paper boat passed the bridge"],
}


@pytest.mark.parametrize("written", ROWS)
def test_a_file_is_only_taken_for_the_language_it_is_written_in(written):
    taken = [
        language for language in [*ROWS, "yue", "fr"] if is_written_in(ROWS[written], language)
    ]
    assert taken == [written]


async def test_the_chinese_rows_of_a_bilingual_file_are_not_shown_as_japanese(
    tmp_path, mocker, screen, translators
):
    source = tmp_path / "both.srt"
    cues = zip(["Hello world", "Another line"], ROWS["zh"], strict=True)
    source.write_text(
        "\n".join(
            f"{n}\n00:00:0{n},000 --> 00:00:0{n},900\n{text}\n{row}\n"
            for n, (text, row) in enumerate(cues, 1)
        ),
        encoding="utf-8",
    )
    lines = load_subtitle_file(source)
    split_bilingual(lines, "en", "zh")
    pair = align_subtitles(lines, [])
    candidate = SourceSubtitleCandidate("source-1", "both.srt", "Local", "en", str(source), pair)
    controller = (
        await running(
            tmp_path, mocker, PreparedRuntime("subtitle_pair", source_candidates=[candidate])
        )
    ).controller
    controller._state.prepared_session.session_mode = "subtitle_pair"
    await shows(controller, ROWS["zh"][0])

    await controller.change_target_language("ja")

    await shows(controller, "ja:Hello world")
    assert controller._state.prepared_session.target_match_mode == "local_translation"
    await controller.stop_session()


@pytest.mark.parametrize(
    ("changes", "same"),
    [
        ({}, True),
        ({"episode": 3}, False),
        ({"imdb_id": "0000001"}, True),
        ({"imdb_id": "tt0000009"}, False),
        ({"imdb_id": None}, True),
        ({"imdb_id": None, "parent_title": "Paper Boats"}, False),
    ],
)
def test_only_files_for_the_same_episode_count(changes, same):
    assert result_belongs_to_match(result("a", "ja", **changes), EPISODE) is same


def test_a_remake_is_another_film():
    film = replace(EPISODE, media_type="movie", season=None, episode=None, imdb_id=None)
    film = replace(film, title="Paper Lanterns", parent_title=None)
    found = result("a", "ja", season=None, episode=None, parent_title=None, title="Paper Lanterns")
    assert result_belongs_to_match(found, film)
    assert not result_belongs_to_match(replace(found, year=1960), film)


async def test_files_are_searched_only_in_a_language_that_has_none(tmp_path):
    controller = editor_server(tmp_path).controller
    english = replace(result("english", "en"), match_id="episode")
    controller._search_catalog = AggregatedSearchCatalog(matches=[EPISODE], results=[english])
    search = AsyncMock(
        return_value=AggregatedSearchCatalog(
            matches=[], results=[result("next-episode", "ja", episode=3), result("found", "ja")]
        )
    )
    controller._aggregator = SimpleNamespace(search_catalog=search)
    controller._state.source_language, controller._state.target_language = "en", "ja"

    found = await controller.find_files("episode")

    assert search.await_args.args == ("Paper Lanterns S01E02", "en,ja")
    assert [item["resultId"] for item in found["search_results"]] == ["english", "found"]

    # Reversing the pair needs no other file.
    controller._state.source_language, controller._state.target_language = "ja", "en"
    await controller.find_files("episode")
    search.assert_awaited_once()
    with pytest.raises(ValueError, match="not found"):
        await controller.find_files("elsewhere")


async def test_files_found_in_languages_changed_meanwhile_are_left_out(tmp_path):
    controller = editor_server(tmp_path).controller
    controller._search_catalog = AggregatedSearchCatalog(matches=[EPISODE], results=[])

    async def search(*_args):
        await controller.save_config_payload({"languages": {"source": "en", "target": "fr"}})
        return AggregatedSearchCatalog(matches=[], results=[result("late", "ja")])

    controller._aggregator = SimpleNamespace(search_catalog=search)
    controller._state.source_language, controller._state.target_language = "en", "ja"

    assert (await controller.find_files("episode"))["search_results"] == []
