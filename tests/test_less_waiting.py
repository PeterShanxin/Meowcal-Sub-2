"""What was searched or downloaded before is used again instead of making the viewer wait."""

import asyncio
import time
from dataclasses import replace

import pytest

from meocosub2.config import AppConfig
from meocosub2.errors import SubtitleSourceError
from meocosub2.subtitle_sources import (
    ProviderSearchCatalog,
    downloaded_files,
    recent_searches,
)
from meocosub2.subtitle_sources.aggregator import SubtitleSearchAggregator
from meocosub2.subtitle_sources.downloaded_files import DownloadedFiles
from tests.test_recent_searches import CountingProvider, open_episode, search, studio  # noqa: F401

SUBTITLES = "1\n00:00:01,000 --> 00:00:02,000\nHello\n"


class Source(CountingProvider):
    def __init__(self, folder) -> None:
        super().__init__()
        self.folder, self.content, self.downloads = folder, SUBTITLES, 0

    async def download(self, result):
        self.downloads += 1
        path = self.folder / "subdl" / result.id / "file.srt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.content)
        return path


@pytest.fixture
def source():
    return Source(downloaded_files.default_folder())


def started_app(source) -> SubtitleSearchAggregator:
    aggregator = SubtitleSearchAggregator(AppConfig())
    aggregator.providers = (source,)
    return aggregator


async def pick(aggregator):
    return (await aggregator.search_catalog("Rick and Morty", "en")).results[0]


async def test_a_downloaded_file_is_used_again_after_a_restart(source):
    app = started_app(source)
    first = await app.download(await pick(app))
    assert await app.download(await pick(app)) == first

    app = started_app(source)
    assert await app.download(await pick(app)) == first
    assert source.downloads == 1

    first.unlink()
    assert (await app.download(await pick(app))).read_text() == SUBTITLES
    assert source.downloads == 2


@pytest.mark.parametrize("content", ["", "<html>Too many requests</html>"])
async def test_a_file_without_subtitles_is_downloaded_again(source, content):
    app = started_app(source)
    source.content = content
    await app.download(await pick(app))
    source.content = SUBTITLES
    assert (await app.download(await pick(app))).read_text() == SUBTITLES


def test_old_files_make_room(tmp_path, monkeypatch):
    monkeypatch.setattr(downloaded_files, "KEEP_AT_MOST", 2)
    files = DownloadedFiles(tmp_path)
    paths = [tmp_path / "subdl" / str(number) / "file.srt" for number in range(4)]
    for path in paths:
        path.parent.mkdir(parents=True)
        path.write_text(SUBTITLES)
    now = time.time()
    clock = iter(range(100))
    monkeypatch.setattr(downloaded_files.time, "time", lambda: now + next(clock))
    for number, path in enumerate(paths[:3]):
        files.keep(str(number), path)
    assert [path.parent.exists() for path in paths] == [False, True, True, True]

    monkeypatch.setattr(downloaded_files.time, "time", lambda: now + downloaded_files.KEEP_S + 200)
    files.keep("3", paths[3])
    assert [path.parent.exists() for path in paths] == [False, False, False, True]


def test_a_file_shared_by_two_results_stays_while_one_is_kept(tmp_path, monkeypatch):
    path = tmp_path / "assrt" / "1" / "file.srt"
    path.parent.mkdir(parents=True)
    path.write_text(SUBTITLES)
    files = DownloadedFiles(tmp_path)
    files.keep("simplified", path)
    later = time.time() + downloaded_files.KEEP_S + 1
    monkeypatch.setattr(downloaded_files.time, "time", lambda: later)
    files.keep("english", path)
    assert files.get("simplified") is None
    assert files.get("english") == path


@pytest.mark.parametrize(
    "saved", ["not json", "[]", '{"a": 1}', '{"a": {"file": "../../secret.srt", "used": 1}}']
)
def test_a_damaged_list_is_no_reason_to_fail(tmp_path, saved):
    folder = tmp_path / "cache" / "app"
    folder.mkdir(parents=True)
    (tmp_path / "secret.srt").write_text("keep")
    (folder / "files.json").write_text(saved)
    files = DownloadedFiles(folder)
    assert files.get("a") is None
    path = folder / "b.srt"
    path.write_text(SUBTITLES)
    files.keep("b", path)
    assert DownloadedFiles(folder).get("b") == path
    assert (tmp_path / "secret.srt").exists()


async def test_the_list_holds_no_link(source):
    app = started_app(source)
    result = await pick(app)
    result.provider_result = replace(result.provider_result, download_ref="/subtitle/private.zip")
    await app.download(result)
    saved = (source.folder / "files.json").read_text()
    assert "file.srt" in saved
    assert "private" not in saved


async def test_an_old_answer_shows_while_the_new_one_is_on_its_way(source, monkeypatch):
    app = started_app(source)
    before = await pick(app)
    monkeypatch.setattr(recent_searches, "KEEP_S", 0)
    answered = asyncio.Event()
    answer = source.search_catalog

    async def slow(*question):
        await answered.wait()
        return await answer(*question)

    source.search_catalog = slow
    shown = []

    async def show(succeeded, settled, interim) -> None:
        shown.append((succeeded, settled, [item.result_id for item in interim.results]))
        answered.set()

    await asyncio.wait_for(app.search_catalog("Rick and Morty", "en", on_provider_update=show), 5)
    assert shown == [([], [], [before.result_id]), (["subdl"], ["subdl"], [before.result_id])]


@pytest.mark.parametrize("raises", [True, False])
async def test_an_old_answer_stands_in_for_a_source_that_fails(source, monkeypatch, raises):
    app = started_app(source)
    before = await pick(app)
    monkeypatch.setattr(recent_searches, "KEEP_S", 0)

    async def fail(*_question):
        if raises:
            raise SubtitleSourceError("SubDL is down.")
        return ProviderSearchCatalog(matches=[], results=[], warnings=["SubDL is down."])

    source.search_catalog = fail
    found = await app.search_catalog("Rick and Morty", "en")
    assert [item.result_id for item in found.results] == [before.result_id]
    assert "SubDL is down." in found.warnings[0]


async def test_a_source_that_finds_nothing_any_more_clears_the_old_answer(source, monkeypatch):
    app = started_app(source)
    await pick(app)
    monkeypatch.setattr(recent_searches, "KEEP_S", 0)
    source.answer = ProviderSearchCatalog(matches=[], results=[])
    assert (await app.search_catalog("Rick and Morty", "en")).results == []


async def test_an_episode_and_its_season_are_looked_up_together(studio, monkeypatch):  # noqa: F811
    controller, source = studio
    await search(controller)
    monkeypatch.setattr(
        "meocosub2.overlay.controller._should_hydrate_season_neighbors", lambda *_: True
    )
    both = asyncio.Barrier(2)
    answer = source.search_catalog

    async def together(*question):
        await both.wait()
        return await answer(*question)

    source.search_catalog = together
    assert await asyncio.wait_for(open_episode(controller), 5)
    assert {query for query, _ in source.asked[1:]} == {
        "Rick and Morty S04",
        "Rick and Morty S04E08",
    }
