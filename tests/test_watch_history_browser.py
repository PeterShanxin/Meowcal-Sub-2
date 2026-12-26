"""Going back to a watched title, and on to its next episode, in the built studio."""

import asyncio
import re
from unittest.mock import AsyncMock

import pytest
from playwright.sync_api import expect

from meocosub2.capture import OcrResolution
from meocosub2.config import AppConfig
from meocosub2.models import SearchRequest
from meocosub2.overlay.server import OverlayServer
from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import ProviderSearchCatalog
from tests.conftest import TEST_TOKEN
from tests.test_studio_browser import _match, _result, _search, _studio, no_engine  # noqa: F401

# Harbor S01E03 is listed by its neighbours alone: nobody has subtitles for it.
EPISODES = [(1, 1), (1, 2), (1, 4), (2, 1)]


def _titles():
    film = _match("film", "Paper Lanterns", "movie")
    episodes = [
        _match(f"ep-{s}-{e}", f"Part {e}", "episode", season=s, episode=e, parent_title="Harbor")
        for s, e in EPISODES
    ]
    return [film, *episodes]


async def _catalog(self, query, languages):
    matches = _titles()
    files = [
        _result(match, f"{match.parent_title or match.title}.{match.id}.{language}.srt", language)
        for match in matches
        for language in ("en", "zh")
    ]
    return ProviderSearchCatalog(matches=matches, results=files)


@pytest.fixture
def new_server(tmp_path, monkeypatch):
    async def download(self, result):
        path = tmp_path / result.file_name
        path.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
        return path

    async def run_nothing(self, runtime, config):
        await asyncio.sleep(600)

    controller = "meocosub2.overlay.controller"
    monkeypatch.setattr(SubdlProvider, "search_catalog", _catalog)
    monkeypatch.setattr(SubdlProvider, "download", download)
    monkeypatch.setattr(f"{controller}.prepare_session_translation", AsyncMock(return_value=""))
    monkeypatch.setattr(f"{controller}.restore_session_translation", AsyncMock(return_value=""))
    monkeypatch.setattr(
        f"{controller}.prepare_ocr", AsyncMock(return_value=OcrResolution("en-US", "en-US"))
    )
    monkeypatch.setattr(f"{controller}.GuiController._run_sync_loop", run_nothing)

    def build():
        config = AppConfig(
            subdl_api_key="key", opensubtitles_enabled=False, capture_region=[0, 0, 9, 9]
        )
        return OverlayServer(config, tmp_path / "config.toml", access_token=TEST_TOKEN)

    return build


def _watch(server, title, season=None, episode=None):
    """Watch one title in an earlier run of the app, with OCR if it has no source file."""

    async def session():
        controller = server.controller
        found = await controller.search(SearchRequest(title, "en", "zh"))
        works = {work["title"]: work for work in found["works"]}
        if season is None:
            match_id = works["Paper Lanterns"]["primaryMatchId"]
        else:
            hydrated = await controller.hydrate_episode(
                work_id=works["Harbor"]["id"], title="Harbor", season=season, episode=episode
            )
            match_id = hydrated["matchId"]
        source, target = (
            next(
                (
                    result["resultId"]
                    for result in controller.state_snapshot()["search_results"]
                    if result["matchId"] == match_id and result["language"] == language
                ),
                None,
            )
            for language in ("en", "zh")
        )
        mode = "subtitle_pair" if source else "ocr_fallback"
        await controller.prepare_session(mode, match_id, source, target)
        await controller.start_session()
        await controller.stop_session()

    asyncio.run(session())


def _tab(page, name):
    return page.get_by_role("button", name=re.compile(rf"^{name} \d+$"))


def test_the_next_episode_is_one_click_after_stopping(new_server):
    with _studio(new_server(), 1280, 900) as page:
        _search(page, "Harbor")
        page.get_by_role("button", name=re.compile("Harbor.*2021")).click()
        page.get_by_role("button", name=re.compile("Season 1")).click()
        page.get_by_role("button", name=re.compile("S01E01")).click()
        page.get_by_role("button", name=re.compile(r"Harbor\.ep-1-1\.en")).click()
        page.get_by_role("button", name=re.compile(r"Harbor\.ep-1-1\.zh")).click()
        start = page.get_by_role("button", name="Start OCR and sync")
        expect(start).to_be_enabled()
        following = page.get_by_role("button", name="Next episode S01E02", exact=True)
        expect(following).to_have_count(0)
        start.click()
        page.get_by_role("button", name="Stop sync").press("Enter")

        following.click()
        expect(page.get_by_text("Harbor.ep-1-2.en.srt")).to_be_visible()
        expect(following).to_have_count(0)


def test_a_new_run_opens_on_the_last_titles(new_server):
    earlier = new_server()
    _watch(earlier, "lanterns")
    _watch(earlier, "harbor", 1, 1)
    with _studio(new_server(), 1280, 900) as page:
        rows = page.locator(".watched-row")
        expect(rows).to_have_count(2)
        expect(rows.nth(0)).to_contain_text("HarborLast watched S01E01")
        expect(rows.nth(1)).to_contain_text("Paper Lanterns2021")
        expect(rows.nth(1).get_by_role("button", name=re.compile("Next episode"))).to_have_count(0)

        with page.expect_request("**/api/search") as search:
            rows.nth(0).get_by_role("button", name="Next episode S01E02").click()
        assert search.value.post_data_json["title"] == "harbor"
        expect(page.get_by_text("Harbor.ep-1-2.en.srt")).to_be_visible()


@pytest.mark.parametrize("row, file", [(0, "Harbor.ep-1-4"), (1, "Paper Lanterns.film")])
def test_a_title_comes_back_ready_with_its_own_files(new_server, row, file):
    earlier = new_server()
    _watch(earlier, "lanterns")
    _watch(earlier, "harbor", 1, 4)
    with _studio(new_server(), 1280, 900) as page:
        with page.expect_response("**/api/session/prepare") as prepared:
            page.locator(".watched-title").nth(row).click()
        session = prepared.value.json()["session"]
        assert session["source_file_name"] == f"{file}.en.srt"
        assert session["target_file_name"] == f"{file}.zh.srt"
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()


def test_a_title_watched_with_ocr_and_a_target_file_comes_back_ready(new_server, monkeypatch):
    async def only_targets(self, query, languages):
        found = await _catalog(self, query, languages)
        found.results = [result for result in found.results if result.language == "zh"]
        return found

    monkeypatch.setattr(SubdlProvider, "search_catalog", only_targets)
    _watch(new_server(), "lanterns")
    with _studio(new_server(), 1280, 900) as page:
        with page.expect_response("**/api/session/prepare") as prepared:
            page.locator(".watched-title").click()
        session = prepared.value.json()["session"]
        assert session["session_mode"] == "ocr_fallback"
        assert session["target_file_name"] == "Paper Lanterns.film.zh.srt"


def test_a_watched_title_that_is_not_found_says_so(new_server, monkeypatch):
    async def nothing(self, query, languages):
        return ProviderSearchCatalog(matches=[], results=[])

    _watch(new_server(), "harbor", 1, 1)
    with _studio(new_server(), 1280, 900) as page:
        monkeypatch.setattr(SubdlProvider, "search_catalog", nothing)
        page.locator(".watched-title").click()
        expect(page.get_by_text("No titles found for “harbor”")).to_be_visible()
        page.locator('input[data-palette="true"]').fill("")
        expect(page.locator(".watched-row")).to_have_count(1)


def test_an_episode_without_subtitles_goes_on_with_ocr(new_server):
    _watch(new_server(), "harbor", 1, 2)
    with _studio(new_server(), 1280, 900) as page:
        page.get_by_role("button", name="Next episode S01E03").click()
        page.get_by_role("button", name=re.compile("Use on-screen OCR")).click()
        with page.expect_response("**/api/session/prepare") as prepared:
            page.get_by_role("button", name=re.compile("OCR fallback only")).click()
        assert "S01E03" in prepared.value.json()["session"]["title"]
        page.get_by_role("button", name="Start OCR and sync").click()
        page.get_by_role("button", name="Stop sync").press("Enter")
        expect(page.get_by_role("button", name="Next episode S01E04")).to_be_visible()
        _tab(page, "Titles").click()
        expect(page.get_by_role("button", name=re.compile("S01E03"))).to_contain_text(
            "No subtitles found"
        )


def test_the_last_listed_episode_offers_no_next_one(new_server):
    _watch(new_server(), "harbor", 2, 1)
    with _studio(new_server(), 1280, 900) as page:
        expect(page.locator(".watched-row")).to_contain_text("Last watched S02E01")
        expect(page.get_by_role("button", name=re.compile("Next episode"))).to_have_count(0)


def test_arrows_and_enter_reach_the_title_and_its_next_episode(new_server):
    earlier = new_server()
    _watch(earlier, "lanterns")
    _watch(earlier, "harbor", 1, 1)
    with _studio(new_server(), 1280, 900) as page:
        focused = page.locator('.watched [data-focused="true"]')
        expect(page.locator(".watched-row")).to_have_count(2)
        page.keyboard.press("ArrowDown")
        expect(focused).to_contain_text("Harbor")
        page.keyboard.press("ArrowRight")
        expect(focused).to_have_text("Next episode S01E02")
        page.keyboard.press("ArrowDown")
        expect(focused).to_contain_text("Paper Lanterns")
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        expect(page.get_by_text("Harbor.ep-1-2.en.srt")).to_be_visible()


def test_the_history_stays_reachable_over_search_results(new_server):
    _watch(new_server(), "harbor", 1, 1)
    with _studio(new_server(), 1280, 900) as page:
        _search(page, "Paper")
        expect(page.locator(".work-row")).to_have_count(2)
        page.get_by_role("button", name="Recently watched", exact=True).click()
        expect(page.locator(".watched-row")).to_have_count(1)
        page.get_by_role("button", name="Back to results").click()
        expect(page.locator(".work-row")).to_have_count(2)

        page.get_by_role("button", name="Recently watched", exact=True).click()
        page.locator(".watched-row").hover()
        page.get_by_role("button", name="Remove Harbor from recently watched").click()
        expect(page.locator(".work-row")).to_have_count(2)
        expect(page.get_by_role("button", name="Recently watched", exact=True)).to_have_count(0)


def test_typing_over_the_history_goes_back_to_the_results(new_server):
    _watch(new_server(), "harbor", 1, 1)
    with _studio(new_server(), 1280, 900) as page:
        search = _search(page, "Paper")
        page.get_by_role("button", name="Recently watched", exact=True).click()
        expect(page.locator(".watched-row")).to_have_count(1)
        search.fill("Paper")
        expect(page.locator(".watched-row")).to_have_count(0)
        expect(page.locator(".work-row")).to_have_count(2)
        search.fill("")
        expect(page.locator(".watched-row")).to_have_count(1)


def test_a_failed_search_leaves_the_history_in_place(new_server, monkeypatch):
    _watch(new_server(), "harbor", 1, 1)

    async def offline(self, query, languages):
        raise RuntimeError("offline")

    with _studio(new_server(), 1280, 900) as page:
        monkeypatch.setattr(SubdlProvider, "search_catalog", offline)
        page.get_by_role("button", name="Next episode S01E02").click()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(page.locator(".watched-row")).to_have_count(1)

        monkeypatch.setattr(SubdlProvider, "search_catalog", _catalog)
        page.get_by_role("button", name="Next episode S01E02").click()
        expect(page.get_by_text("Harbor.ep-1-2.en.srt")).to_be_visible()


@pytest.mark.parametrize("width", [420, 1280])
@pytest.mark.parametrize("language", ["en", "zh-CN"])
def test_a_long_title_leaves_room_for_the_next_episode(new_server, width, language):
    earlier = new_server()
    _watch(earlier, "harbor", 1, 1)
    earlier.controller.watch_history._titles[0].title = "The harbour lights " * 12
    earlier.controller.watch_history._save()
    server = new_server()
    server.controller.config.ui_language = language
    with _studio(server, width, 900) as page:
        row = page.locator(".watched-row")
        following = row.locator(".watched-button")
        expect(following).to_be_visible()
        outer, inner = row.bounding_box(), following.bounding_box()
        assert inner["x"] + inner["width"] <= outer["x"] + outer["width"]
        name = row.locator(".watched-name").bounding_box()
        assert name["x"] + name["width"] <= inner["x"]
        assert name["width"] > 60
