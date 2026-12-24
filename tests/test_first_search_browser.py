"""The first search in the built studio, from no key at all to a list of subtitles."""

import asyncio
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from playwright.sync_api import expect

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.overlay.server import OverlayServer
from meocosub2.subtitle_sources.aggregator import provider_availability
from meocosub2.subtitle_sources.failures import recent_failures
from tests.conftest import TEST_TOKEN
from tests.subtitle_sites import KEYS, TITLE, SubtitleSites
from tests.test_studio_browser import _search, _studio


@pytest.fixture
def sites(tmp_path, monkeypatch):
    provider_availability.reset()
    recent_failures.clear()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.status",
        lambda: engine.EngineStatus("idle", "Local translation is ready."),
    )
    monkeypatch.setattr("meocosub2.overlay.controller.engine.ensure_ready", AsyncMock())
    yield SubtitleSites().install(monkeypatch)
    provider_availability.reset()
    recent_failures.clear()


def _server(tmp_path, **config):
    return OverlayServer(AppConfig(**config), tmp_path / "config.toml", access_token=TEST_TOKEN)


def _pick_first_files(page):
    _search(page, TITLE)
    page.locator(".work-row").click()
    page.locator(".palette-result").filter(has_text=".en.srt").click()
    page.get_by_role("button", name=re.compile("^Target")).first.click()
    page.locator(".palette-result").filter(has_text=".zh.srt").click()


def test_a_viewer_without_a_key_gets_from_the_title_to_its_subtitles(sites, tmp_path):
    with _studio(_server(tmp_path), 1280, 800) as page:
        expect(page.get_by_role("heading", name="Two ways to get subtitles")).to_be_visible()
        _search(page, TITLE)
        expect(page.get_by_role("heading", name=f"To search for “{TITLE}”")).to_be_visible()
        assert sites.requests == []

        page.get_by_role("button", name="Set up a subtitle site").click()
        settings = page.get_by_role("dialog", name="Settings")
        expect(settings.get_by_role("button", name="SubDL Recommended")).to_have_attribute(
            "aria-expanded", "true"
        )
        expect(settings.get_by_label("OpenSubtitles key")).to_be_hidden()
        expect(settings.get_by_role("link", name="Open the key page at SubDL")).to_have_attribute(
            "href", "https://subdl.com/panel/api"
        )

        key = settings.get_by_label("SubDL key")
        check = settings.get_by_role("button", name="Save and check").first
        key.fill("mistyped")
        check.click()
        expect(settings.get_by_text("SubDL did not accept this key.")).to_be_visible()
        key.fill(f" {KEYS['subdl']} ")
        expect(settings.get_by_text("SubDL did not accept this key.")).to_have_count(0)
        check.click()
        expect(settings.get_by_text("Your key works.")).to_be_visible()
        assert sites.downloads == 0

        settings.get_by_role("button", name=f"Search for “{TITLE}”").click()
        expect(page.locator(".work-row")).to_have_count(1)
        expect(page.get_by_role("alert")).to_have_count(0)


def test_a_site_can_be_set_up_without_a_mouse(sites, tmp_path):
    with _studio(_server(tmp_path), 1280, 800) as page:

        def tab_to(control):
            for _ in range(40):
                if control.evaluate("element => element === document.activeElement"):
                    return
                page.keyboard.press("Tab")
            raise AssertionError("Tab never reached the control")

        page.keyboard.press("Tab")
        expect(page.locator('input[data-palette="true"]')).not_to_be_focused()
        tab_to(page.get_by_role("button", name="Set up a subtitle site"))
        page.keyboard.press("Enter")
        settings = page.get_by_role("dialog", name="Settings")
        expect(settings.get_by_role("button", name="SubDL Recommended")).to_be_focused()
        tab_to(settings.get_by_label("SubDL key"))
        page.keyboard.insert_text(KEYS["subdl"])
        page.keyboard.press("Enter")
        expect(settings.get_by_text("Your key works.")).to_be_visible()
        switch = settings.get_by_role("checkbox", name="Search this site")
        tab_to(switch)
        page.keyboard.press("Space")
        expect(switch).not_to_be_checked()


def test_what_was_found_comes_before_the_site_that_failed(sites, tmp_path):
    sites.search["opensubtitles"] = "500"
    server = _server(
        tmp_path, subdl_api_key=KEYS["subdl"], opensubtitles_api_key=KEYS["opensubtitles"]
    )
    with _studio(server, 1280, 800) as page:
        _search(page, TITLE)
        expect(page.locator(".work-row")).to_have_count(1)
        expect(page.locator(".source-remarks")).to_have_text(
            "OpenSubtitles has a problem on its side, not on yours. Try again later."
        )
        expect(page.get_by_role("alert")).to_have_count(0)


def test_a_failed_search_keeps_the_original_error_for_a_report(sites, tmp_path):
    sites.search["subdl"] = "403"
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800, "zh-CN") as page:
        _search(page, TITLE)
        notice = page.get_by_role("alert")
        expect(notice.get_by_text("SubDL 未接受你的密钥。")).to_be_visible()
        expect(notice.locator("code")).to_be_hidden()
        notice.get_by_text("技术详情").click()
        expect(notice.locator("code")).to_contain_text("Invalid API key")
        assert KEYS["subdl"] not in page.locator("body").inner_text()
        expect(notice.get_by_role("button", name="重试")).to_have_count(0)
        expect(page.get_by_role("button", name="翻译屏幕上的字幕")).to_have_count(1)
        notice.get_by_role("button", name="检查密钥").click()
        settings = page.get_by_role("dialog", name="设置")
        expect(settings.get_by_label("SubDL 密钥")).to_be_focused()
        expect(settings.get_by_text("SubDL 未接受此密钥。")).to_be_visible()
        expect(settings.get_by_text("使用中")).to_have_count(0)

        # The refusal goes away with its reason, and the search picks up where it stopped.
        sites.search.clear()
        settings.get_by_label("SubDL 密钥").fill(KEYS["subdl"] + "0")
        settings.get_by_label("SubDL 密钥").press("Enter")
        expect(settings.get_by_text("SubDL 未接受此密钥。")).to_be_visible()
        settings.get_by_label("SubDL 密钥").fill(KEYS["subdl"])
        settings.get_by_label("SubDL 密钥").press("Enter")
        expect(settings.get_by_text("密钥有效。")).to_be_visible()
        settings.get_by_role("button", name=f"搜索“{TITLE}”").click()
        expect(page.locator(".work-row")).to_have_count(1)
        expect(notice).to_have_count(0)


def test_a_file_that_cannot_be_downloaded_leaves_the_screen_to_translate(sites, tmp_path):
    sites.file["opensubtitles"] = "406"
    server = _server(tmp_path, opensubtitles_api_key=KEYS["opensubtitles"])
    with _studio(server, 1280, 800) as page:
        _pick_first_files(page)
        notice = page.get_by_role("alert")
        expect(notice).to_contain_text("You have used up today's free limit at OpenSubtitles.")
        with page.expect_response("**/api/session/prepare") as prepared:
            notice.get_by_role("button", name="Translate on-screen subtitles").click()
        session = prepared.value.json()["session"]
        assert session["session_mode"] == "ocr_fallback"
        assert session["source_file_id"] is None
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()


def test_an_unknown_title_comes_with_something_to_try(sites, tmp_path):
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        _search(page, "Harbour Lights")
        expect(page.get_by_role("heading", name="No titles found for")).to_be_visible()
        expect(page.get_by_text("Try the original title")).to_be_visible()
        expect(page.get_by_text("Leave out the episode.")).to_have_count(0)
        _search(page, "Paper Lantern Season 1")
        page.get_by_role("button", name="Search for “Paper Lantern”").click()
        expect(page.locator(".work-row")).to_have_count(1)
        expect(page.locator('input[data-palette="true"]')).to_be_focused()


def test_adding_a_site_searches_again_for_what_was_found_before(sites, tmp_path):
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        _search(page, TITLE)
        expect(page.locator(".work-row")).to_have_count(1)
        page.keyboard.press("Control+k")
        page.get_by_role("button", name="Open settings", exact=True).click()
        settings = page.get_by_role("dialog", name="Settings")
        settings.get_by_role("button", name="OpenSubtitles", exact=True).click()
        key = settings.get_by_label("OpenSubtitles key")
        key.fill("密钥 abc")
        settings.get_by_role("button", name="Save changes").click()
        expect(settings.get_by_text("OpenSubtitles: This is not a key.")).to_be_visible()
        settings.get_by_role("button", name="Reset").click()
        expect(settings.get_by_text("This is not a key.")).to_have_count(0)
        key.fill(KEYS["opensubtitles"])
        key.press("Enter")
        expect(settings.get_by_text("Your key works.")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".work-row")).to_have_count(1)
        expect(page.locator('input[data-palette="true"]')).to_have_value(TITLE)
        expect(page.get_by_text("Subtitle sites: 2")).to_be_visible()


def test_preparing_the_screen_translation_shows_that_it_works(sites, tmp_path, monkeypatch):
    release = threading.Event()

    async def slow_start():
        await asyncio.to_thread(release.wait, 10)

    monkeypatch.setattr("meocosub2.overlay.controller.engine.ensure_ready", slow_start)
    with _studio(_server(tmp_path), 1280, 800) as page:
        try:
            page.get_by_role("button", name="Translate on-screen subtitles").click()
            expect(page.get_by_role("button", name="Preparing")).to_be_disabled()
            expect(page.get_by_role("heading", name="Two ways")).to_have_count(0)
        finally:
            release.set()
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()
        expect(page.get_by_role("heading", name="Two ways")).to_have_count(0)


def test_the_screen_translation_is_downloaded_first_when_it_is_missing(
    sites, tmp_path, monkeypatch
):
    phase = ["needsSetup"]

    def status():
        return engine.EngineStatus(phase[0], "Model: 42% (ETA: 90s)", install_percent=42)

    def install():
        phase[0] = "installing"
        return status()

    monkeypatch.setattr("meocosub2.overlay.controller.engine.status", status)
    monkeypatch.setattr("meocosub2.overlay.controller.engine.install_engine", install)
    with _studio(_server(tmp_path), 1280, 800) as page:
        expect(page.get_by_text("about 1.1 GB")).to_be_visible()
        page.get_by_role("button", name="Translate on-screen subtitles").click()
        expect(
            page.get_by_role("heading", name="Downloading model: 42% · About 2 min left")
        ).to_be_visible()
        with page.expect_response("**/api/session/prepare"):
            phase[0] = "idle"
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()


def test_a_translation_that_cannot_be_downloaded_says_so_each_time(sites, tmp_path, monkeypatch):
    installs = []

    def install():
        installs.append(1)
        return engine.EngineStatus("failed", "The download stopped.")

    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.status",
        lambda: engine.EngineStatus("needsSetup", "Local translation needs setup."),
    )
    monkeypatch.setattr("meocosub2.overlay.controller.engine.install_engine", install)
    with _studio(_server(tmp_path), 1280, 800) as page:
        page.get_by_role("button", name="Translate on-screen subtitles").click()
        alert = page.get_by_role("alert").filter(has_text="The download stopped.")
        alert.get_by_role("button", name="Try again").click()
        expect(alert).to_be_visible()
        assert len(installs) == 2


def test_a_dismissed_failure_is_neither_an_empty_answer_nor_forgotten(sites, tmp_path):
    sites.search["subdl"] = "500"
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        for _ in range(2):
            _search(page, TITLE)
            notice = page.get_by_role("alert")
            expect(notice).to_contain_text("SubDL has a problem on its side")
            notice.get_by_role("button", name="Dismiss this message").click()
            expect(notice).to_have_count(0)
            expect(page.get_by_text("No titles found for")).to_have_count(0)
            expect(page.get_by_text("the search did not finish")).to_be_visible()


def test_setting_up_a_site_again_searches_for_the_newest_title(sites, tmp_path):
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        _search(page, "Harbour Lights")
        expect(page.get_by_role("heading", name="No titles found for")).to_be_visible()
        page.get_by_role("button", name="Open settings").click()
        settings = page.get_by_role("dialog", name="Settings")
        settings.get_by_role("button", name="SubDL Recommended").click()
        settings.get_by_label("SubDL key").fill("")
        settings.get_by_role("button", name="Save changes").click()
        expect(settings.get_by_text("Settings saved.")).to_be_visible()
        page.keyboard.press("Escape")

        _search(page, TITLE)
        page.get_by_role("button", name="Set up a subtitle site").click()
        settings.get_by_label("SubDL key").fill(KEYS["subdl"])
        settings.get_by_label("SubDL key").press("Enter")
        expect(settings.get_by_text("Your key works.")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".work-row")).to_contain_text(TITLE)


def test_a_key_saved_while_watching_starts_no_search(sites, tmp_path):
    server = _server(tmp_path, subdl_api_key=KEYS["subdl"])
    with _studio(server, 1280, 800) as page:
        _search(page, TITLE)
        expect(page.locator(".work-row")).to_have_count(1)
        page.get_by_role("button", name="Open settings").click()
        # The studio learns of the session with the state that saving sends back.
        server.controller._state.status = "running"
        server.controller._sync_task = SimpleNamespace(done=lambda: False)
        settings = page.get_by_role("dialog", name="Settings")
        settings.get_by_role("button", name="OpenSubtitles", exact=True).click()
        asked = len(sites.requests)
        settings.get_by_label("OpenSubtitles key").fill(KEYS["opensubtitles"])
        settings.get_by_label("OpenSubtitles key").press("Enter")
        expect(settings.get_by_text("Your key works.")).to_be_visible()
        expect(settings.get_by_role("button", name="Search for")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(page.get_by_role("button", name="Stop sync")).to_be_visible()
        server.controller._sync_task = None
        assert len(sites.requests) == asked + 1


@pytest.mark.parametrize("key", [KEYS["subdl"], ""])
def test_another_choice_takes_the_place_of_a_download_that_is_not_done(
    sites, tmp_path, monkeypatch, key
):
    phase = ["needsSetup"]

    def status():
        return engine.EngineStatus(phase[0], "Model: 42% (ETA: 90s)", install_percent=42)

    def install():
        phase[0] = "installing"
        return status()

    monkeypatch.setattr("meocosub2.overlay.controller.engine.status", status)
    monkeypatch.setattr("meocosub2.overlay.controller.engine.install_engine", install)
    with _studio(_server(tmp_path, subdl_api_key=key), 1280, 800) as page:
        prepared = []
        page.on(
            "request", lambda item: prepared.append(item.url) if "/prepare" in item.url else None
        )
        if key:
            _search(page, "Harbour Lights")
            page.get_by_role("button", name="Download 1.1 GB and translate the screen").click()
        else:
            page.get_by_role("button", name="Translate on-screen subtitles").click()
        expect(page.get_by_role("heading", name="Downloading model: 42%")).to_be_visible()
        _search(page, TITLE)
        choice = page.get_by_text(f"To search for “{TITLE}”")
        if key:
            choice = page.locator(".work-row")
        expect(choice).to_be_visible()
        phase[0] = "idle"
        expect(page.get_by_text("Translation ready")).to_be_visible()
        expect(choice).to_be_visible()
        assert prepared == []


def test_a_key_refused_by_a_search_is_not_shown_as_working(sites, tmp_path):
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        sites.search["subdl"] = "403"
        _search(page, TITLE)
        expect(page.get_by_role("alert")).to_be_visible()
        page.get_by_role("button", name="Open settings").click()
        settings = page.get_by_role("dialog", name="Settings")
        header = settings.get_by_role("button", name="SubDL Recommended")
        expect(header).not_to_contain_text("In use")
        header.click()
        refusal = settings.get_by_text("SubDL did not accept this key.")
        expect(refusal).to_be_visible()

        settings.get_by_label("SubDL key").fill("")
        settings.get_by_role("button", name="Save changes").click()
        expect(settings.get_by_text("Settings saved.")).to_be_visible()
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Open settings").click()
        expect(header).to_have_attribute("aria-expanded", "true")
        expect(refusal).to_have_count(0)


def test_a_site_that_is_down_leaves_another_way_in_the_settings(sites, tmp_path):
    sites.search["subdl"] = "500"
    with _studio(_server(tmp_path), 1280, 800) as page:
        page.get_by_role("button", name="Set up a subtitle site").click()
        settings = page.get_by_role("dialog", name="Settings")
        settings.get_by_label("SubDL key").fill(KEYS["subdl"])
        settings.get_by_label("SubDL key").press("Enter")
        expect(settings.get_by_text("Your key is saved.")).to_be_visible()
        expect(settings.get_by_text("In use", exact=True)).to_have_count(0)
        settings.get_by_role("button", name="Translate on-screen subtitles").click()
        expect(settings).to_have_count(0)
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()


def test_the_footer_says_that_the_source_comes_first(sites, tmp_path):
    with _studio(_server(tmp_path, subdl_api_key=KEYS["subdl"]), 1280, 800) as page:
        _search(page, TITLE)
        page.locator(".work-row").click()
        expect(page.get_by_role("button", name="Pick the source for timing")).to_be_disabled()
