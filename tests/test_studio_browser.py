"""Drive the built studio through the paths a viewer takes, with synthetic providers."""

import asyncio
import contextlib
import json
import re
import threading
from dataclasses import replace
from unittest.mock import AsyncMock
from urllib.parse import urljoin

import pytest
from playwright.sync_api import expect, sync_playwright

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.overlay.server import OverlayServer
from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import (
    AggregatedEpisode,
    ProviderSearchCatalog,
    ProviderSubtitleMatch,
    ProviderSubtitleResult,
)
from tests.conftest import TEST_TOKEN
from tests.studio_http import running_studio
from tests.test_subtitle_editor import editor_server


def _match(match_id, title, media_type, **extra):
    return ProviderSubtitleMatch(
        match_id, "subdl", "SubDL", title, 2021, None, None, media_type, **extra
    )


def _result(match, file_name, language="en"):
    return ProviderSubtitleResult(
        f"{match.id}-{language}",
        match.id,
        "subdl",
        "SubDL",
        match.title,
        match.year,
        None,
        match.media_type,
        language,
        100,
        file_name,
        season=match.season,
        episode=match.episode,
        parent_title=match.parent_title,
    )


async def _catalog(self, query, languages):
    if query == "nothing":
        return ProviderSearchCatalog(matches=[], results=[])
    movie = _match("movie", "Paper Lanterns", "movie")
    episodes = [
        _match(f"ep-{n}", f"Episode {n}", "episode", season=1, episode=n, parent_title="Harbor")
        for n in (1, 2)
    ]
    return ProviderSearchCatalog(
        matches=[movie, *episodes],
        results=[
            _result(movie, "Paper.Lanterns.2021.WEB-DL.1080p.en.srt"),
            _result(movie, "Paper.Lanterns.2021.WEB-DL.1080p.zh.srt", "zh"),
            *(_result(ep, f"Harbor.S01E0{ep.episode}.en.srt") for ep in episodes),
        ],
    )


@contextlib.contextmanager
def _studio(app, width, height, locale="en-US", *, scrollbars=False):
    with running_studio(app) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            ignore_default_args=["--hide-scrollbars"] if scrollbars else []
        )
        try:
            page = browser.new_page(viewport={"width": width, "height": height}, locale=locale)
            page.set_default_timeout(7000)
            page.route(
                "https://fonts.googleapis.com/**",
                lambda route: route.fulfill(status=200, content_type="text/css", body=""),
            )
            page.goto(f"{url}/?token={TEST_TOKEN}")
            yield page
        finally:
            browser.close()


@pytest.fixture(autouse=True)
def no_engine(monkeypatch):
    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.status",
        lambda: engine.EngineStatus("needsSetup", "Local translation needs setup."),
    )
    monkeypatch.setattr("meocosub2.overlay.controller.engine.ensure_ready", AsyncMock())


@pytest.fixture
def search_server(tmp_path, monkeypatch):
    async def download(self, result):
        path = tmp_path / result.file_name
        path.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
        return path

    monkeypatch.setattr(SubdlProvider, "search_catalog", _catalog)
    monkeypatch.setattr(SubdlProvider, "download", download)
    return OverlayServer(
        AppConfig(subdl_api_key="key", opensubtitles_enabled=False, capture_region=[0, 0, 9, 9]),
        tmp_path / "config.toml",
        access_token=TEST_TOKEN,
    )


def _prepared_server(tmp_path):
    server = editor_server(tmp_path)
    # Without a source credential the studio shows its setup card instead.
    server.controller.config.subdl_api_key = "key"
    return server


def _search(page, title):
    search = page.locator('input[data-palette="true"]')
    search.fill(title)
    search.press("Enter")
    return search


def test_language_switch_research_uses_the_saved_language_pair(search_server):
    with _studio(search_server, 1280, 900) as page:
        _search(page, "Paper")
        expect(page.locator(".work-row")).to_have_count(2)
        page.get_by_role("button", name="Source language: EN", exact=True).click()
        with page.expect_request("**/api/search") as requested:
            page.get_by_role("button", name="Traditional Chinese zht", exact=True).click()
        assert requested.value.post_data_json["sourceLanguage"] == "zht"
        assert requested.value.post_data_json["targetLanguage"] == "zh"
        expect(page.get_by_role("button", name="Source language: ZHT", exact=True)).to_be_visible()


def test_new_target_is_searchable_in_both_choosers_and_cannot_swap_into_ocr(search_server):
    with _studio(search_server, 1000, 800, locale="zh-CN") as page:
        target = page.locator("button.language-trigger.target")
        target.click()
        menu = page.locator(".language-menu:popover-open")
        menu.get_by_role("searchbox").fill("Indonesian")
        option = menu.get_by_role("button", pressed=False)
        expect(option).to_have_text(re.compile("印度尼西亚语.*id"))
        with page.expect_response("**/api/config") as saved:
            option.click()
        assert saved.value.json()["languages"] == {"source": "en", "target": "id"}
        target.click()
        menu.get_by_role("searchbox").fill("English")
        expect(menu.get_by_role("button")).to_be_disabled()
        page.keyboard.press("Escape")
        page.locator("button.language-trigger.source").click()
        menu.get_by_role("searchbox").fill("Indonesian")
        expect(menu.get_by_role("button")).to_have_count(0)
        page.keyboard.press("Escape")

        page.get_by_role("button", name="打开设置", exact=True).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="翻译", exact=True).click()
        dialog.locator(".language-trigger.source").click()
        menu.get_by_role("searchbox").fill("Japanese")
        menu.get_by_role("button", name="日语 ja", exact=True).click()
        expect(dialog.get_by_label("屏幕文字的语言")).to_have_count(0)
        dialog.locator(".language-trigger.target").click()
        menu.get_by_role("searchbox").fill("id")
        expect(menu.get_by_role("button", pressed=True)).to_contain_text("印度尼西亚语")
        menu.get_by_role("searchbox").fill("x-local")
        menu.get_by_role("button", name=re.compile("x-local")).click()
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="保存更改", exact=True).click()
        assert saved.value.json()["languages"]["target"] == "x-local"
        assert saved.value.json()["capture"]["ocrLanguage"] == "ja-JP"


def test_copy_session_report_uses_only_validated_diagnostics(search_server, monkeypatch):
    from meocosub2 import event_log, runtime_diagnostics
    from meocosub2.capture import OcrResolution

    monkeypatch.setattr(runtime_diagnostics, "_windows_build", lambda: 26300)
    with _studio(search_server, 1280, 900) as page:
        page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
          value: {writeText: async text => { window.copied = text; }},
          configurable: true
        })""")
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Diagnostics", exact=True).click()
        copy = dialog.get_by_role("button", name="Copy report", exact=True)
        copy.click()
        expect(dialog.get_by_text("No report yet.", exact=False)).to_be_visible()
        assert page.evaluate("window.copied") is None
        session = runtime_diagnostics.Session(AppConfig(), OcrResolution("en-US", "en-US"), False)
        event_log._save_runtime_report(session)
        copy.click()
        expect(dialog.get_by_text("Report copied.", exact=True)).to_be_visible()
        copied = page.evaluate("window.copied")
        assert json.loads(copied) == event_log.latest_runtime_report()
        assert not search_server.controller.config.debug_mode
        page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
        copy.click()
        expect(dialog.get_by_role("textbox", name="Session report")).to_have_value(copied)


def test_subtitle_recognition_survives_settings_save_and_reload(search_server):
    with _studio(search_server, 1280, 900) as page:
        for value in ("ppOcrV6", "windows", "auto"):
            page.get_by_role("button", name="Open settings", exact=True).click()
            dialog = page.get_by_role("dialog", name="Settings", exact=True)
            dialog.get_by_role("button", name="Translation", exact=True).click()
            choice = dialog.get_by_role("combobox", name="Subtitle recognition", exact=True)
            choice.select_option(value)
            with page.expect_response("**/api/config") as saved:
                dialog.get_by_role("button", name="Save changes", exact=True).click()
            assert saved.value.ok
            assert saved.value.json()["capture"]["ocrEngine"] == value
            assert search_server.controller.config.ocr_engine == value
            page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
            page.get_by_role("button", name="Open settings", exact=True).click()
            dialog = page.get_by_role("dialog", name="Settings", exact=True)
            dialog.get_by_role("button", name="Translation", exact=True).click()
            expect(
                dialog.get_by_role("combobox", name="Subtitle recognition", exact=True)
            ).to_have_value(value)
            dialog.get_by_role("button", name="Close settings", exact=True).click()


def test_closing_settings_drops_what_was_not_saved(search_server):
    with _studio(search_server, 1280, 900) as page:
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        choice = dialog.get_by_role("combobox", name="Subtitle recognition", exact=True)
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog.get_by_role("button", name="Translation", exact=True).click()
        choice.select_option("windows")
        expect(dialog.get_by_role("button", name="Save changes", exact=True)).to_be_enabled()
        dialog.get_by_role("button", name="Close settings", exact=True).click()
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog.get_by_role("button", name="Translation", exact=True).click()
        expect(choice).to_have_value("auto")
        expect(dialog.get_by_role("button", name="Save changes", exact=True)).to_be_disabled()


def test_the_overlay_can_be_put_in_recordings_from_the_keyboard(search_server):
    with _studio(search_server, 1280, 900) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Subtitle style", exact=True).click()
        switch = dialog.get_by_role("checkbox", name="Show overlay in recordings and streams")
        expect(switch).not_to_be_checked()
        switch.focus()
        page.keyboard.press("Space")
        expect(switch).to_be_checked()
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="Save changes", exact=True).click()
        assert saved.value.json()["overlay"]["showInScreenCapture"] is True
        assert search_server.controller.config.overlay_in_screen_capture
        # It is not a part of the style.
        expect(dialog.get_by_role("button", name="Restore default style")).to_be_disabled()


def test_technical_values_stay_in_use_until_the_viewer_restores_them(search_server):
    config = search_server.controller.config
    config.fuzzy_threshold, config.capture_interval_ms = 72, 400
    with _studio(search_server, 1280, 900) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Translation", exact=True).click()
        assert dialog.get_by_role("spinbutton").count() == 0
        recognition = dialog.get_by_role("combobox", name="Subtitle recognition", exact=True)
        recognition.select_option("windows")
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="Save changes", exact=True).click()
        assert saved.value.json()["matching"]["fuzzyThreshold"] == 72
        assert saved.value.json()["capture"]["intervalMs"] == 400

        dialog.get_by_role("button", name="Restore defaults", exact=True).click()
        expect(dialog.get_by_text("Technical values you changed", exact=False)).to_have_count(0)
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="Save changes", exact=True).click()
        body = saved.value.json()
        assert body["matching"] == {"fuzzyThreshold": 65, "windowSize": 30, "windowBackward": 5}
        assert body["capture"]["intervalMs"] == 250
        assert body["capture"]["ocrEngine"] == "windows"
        assert body["subtitleSources"]["subdl"]["apiKey"] == "key"


def test_a_custom_source_language_asks_which_text_to_read(search_server):
    config = search_server.controller.config
    config.source_language, config.ocr_language = "x-local", "sv-SE"
    with _studio(search_server, 1280, 900) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Translation", exact=True).click()
        tag = dialog.get_by_role("textbox", name="On-screen text language", exact=True)
        expect(tag).to_have_value("sv-SE")
        tag.fill("nb-NO")
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="Save changes", exact=True).click()
        assert saved.value.json()["capture"]["ocrLanguage"] == "nb-NO"


def test_the_subtitle_style_is_shown_before_it_is_saved(search_server):
    search_server.controller.config.overlay_font_family = "Georgia"
    with _studio(search_server, 1280, 900) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Subtitle style", exact=True).click()
        plate = dialog.get_by_text("Subtitles look like this", exact=True)
        expect(plate).to_have_css("font-family", re.compile("Georgia"))
        dialog.get_by_role("slider", name="Text size").fill("40")
        dialog.get_by_role("button", name="Yellow", exact=True).click()
        dialog.get_by_role("button", name="Light", exact=True).click()
        expect(plate).to_have_css("font-size", "40px")
        expect(plate).to_have_css("color", "rgb(94, 67, 0)")
        expect(plate).to_have_css("background-color", "rgba(255, 255, 255, 0.75)")
        assert search_server.controller.config.overlay_font_size == 28
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("button", name="Save changes", exact=True).click()
        assert saved.value.json()["overlay"]["fontFamily"] == "Georgia"
        assert saved.value.json()["overlay"]["fontSize"] == 40

        restore = dialog.get_by_role("button", name="Restore default style", exact=True)
        restore.click()
        expect(restore).to_be_disabled()
        expect(plate).to_have_css("font-size", "28px")
        expect(plate).to_have_css("font-family", re.compile("Aptos"))


@pytest.mark.parametrize("has_target", [True, False])
def test_no_source_requires_explicit_ocr_choice_before_preparing_target(
    search_server, monkeypatch, has_target
):
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"

    async def catalog(self, query, languages):
        movie = _match("movie", "Paper Lanterns", "movie")
        return ProviderSearchCatalog(
            [movie], [_result(movie, "Paper.en.srt")] if has_target else []
        )

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    with _studio(search_server, 1000, 800) as page:
        _search(page, "Paper")
        page.get_by_role("button", name=re.compile("Paper Lanterns.*2021")).click()
        expect(page.get_by_role("button", name="Source 0", exact=True)).to_be_visible()
        expect(page.get_by_text("No matching source file.", exact=False)).to_be_visible()
        page.get_by_role("button", name=re.compile(r"^Target \d+$")).click()
        page.get_by_text("Paper.en.srt" if has_target else "OCR fallback only", exact=True).click()
        expect(page.get_by_text("Select a source subtitle first,", exact=False)).to_be_visible()
        page.get_by_role("button", name="Source 0", exact=True).click()
        page.get_by_role("button", name=re.compile("Use on-screen OCR")).click()
        expect(page.get_by_text("Local translation", exact=True)).to_have_count(0)
        with page.expect_request("**/api/session/prepare") as prepare:
            page.get_by_text(
                "Paper.en.srt" if has_target else "OCR fallback only", exact=True
            ).click()
        assert prepare.value.post_data_json["mode"] == "ocr_fallback"
        assert prepare.value.post_data_json["sourceResultId"] is None
        assert bool(prepare.value.post_data_json["targetResultId"]) is has_target
        expect(page.get_by_text("Session ready", exact=True)).to_be_visible()


def test_language_change_discards_old_inspection_of_the_same_file(search_server, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    calls = 0

    async def inspect(source_file_id, feature_id=None):
        nonlocal calls
        calls += 1
        old = calls == 1
        if old:
            started.set()
            assert await asyncio.to_thread(release.wait, 15)
        return {
            "sourceFileId": source_file_id,
            "fileName": "Paper.en.srt",
            "featureId": feature_id,
            "carriesTranslation": old,
            "totalCues": 10,
            "translatedCues": 10 if old else 0,
        }

    monkeypatch.setattr(search_server.controller, "inspect_source", inspect)
    try:
        with _studio(search_server, 1000, 800) as page:
            _search(page, "Paper")
            title = page.get_by_role("button", name=re.compile("Paper Lanterns.*2021"))
            title.click()
            page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt", exact=True).click()
            assert started.wait(3)
            page.get_by_role("button", name="Target language: zh", exact=True).click()
            page.get_by_role("button", name="Japanese ja", exact=True).click()
            title.click()
            page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt", exact=True).click()
            expect(page.get_by_text("Local translation", exact=True)).to_be_visible()
            with page.expect_response("**/api/source/inspect"):
                release.set()
            page.evaluate(
                "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
            )
            expect(
                page.get_by_text("Translation inside the source file", exact=True)
            ).to_have_count(0)
    finally:
        release.set()


def test_keyboard_reaches_an_episode_in_the_wide_title_grid(search_server):
    with _studio(search_server, 1280, 900) as page:
        search = _search(page, "Harbor")
        expect(page.locator(".work-row")).to_have_count(2)
        for key in ("ArrowDown", "Enter", "ArrowDown", "Enter", "ArrowDown", "Enter"):
            search.press(key)
        expect(page.get_by_text("Harbor.S01E01.en.srt")).to_be_visible()


def test_results_have_native_keyboard_activation_and_expansion_state(search_server):
    with _studio(search_server, 1280, 900) as page:
        search = _search(page, "Harbor")
        expect(page.locator(".work-row")).to_have_count(2)
        page.get_by_role("button", name="OVA / Specials", exact=True).focus()
        page.keyboard.press("Tab")
        title = page.get_by_role("button", name=re.compile("Harbor.*2021"))
        expect(title).to_be_focused()
        expect(title).to_have_attribute("aria-expanded", "false")
        page.keyboard.press("Enter")
        expect(title).to_have_attribute("aria-expanded", "true")
        expect(search).to_be_focused()
        title.focus()
        page.keyboard.press("Tab")
        season = page.get_by_role("button", name=re.compile("Season 1"))
        expect(season).to_be_focused()
        page.keyboard.press("Space")
        expect(season).to_have_attribute("aria-expanded", "true")
        season.focus()
        page.keyboard.press("Tab")
        episode = page.get_by_role("button", name=re.compile("Episode 1"))
        expect(episode).to_be_focused()
        page.keyboard.press("Enter")
        source = page.locator(".palette-result").filter(has_text="Harbor.S01E01.en.srt")
        expect(source).to_be_visible()
        expect(search).to_be_focused()
        source.focus()
        page.keyboard.press("ArrowRight")
        expect(search).to_have_attribute("placeholder", "Filter target subtitles…")
        expect(page.locator(".palette-result").first).to_be_focused()
        page.keyboard.press("ArrowLeft")
        expect(source).to_be_focused()
        page.keyboard.press("Space")
        expect(search).to_be_focused()
        expect(search).to_have_attribute("placeholder", "Filter target subtitles…")
        search.press("Shift+Tab")
        expect(source).to_have_attribute("aria-pressed", "true")


def test_result_arrows_move_real_focus_without_capturing_filter_keys(search_server):
    with _studio(search_server, 1280, 900) as page:
        _search(page, "Harbor")
        expect(page.locator(".work-row")).to_have_count(2)
        filter_button = page.get_by_role("button", name="OVA / Specials", exact=True)
        filter_button.focus()
        page.keyboard.press("ArrowDown")
        expect(filter_button).to_be_focused()
        expect(page.locator('.work-row[data-focused="true"]')).to_have_count(0)
        page.keyboard.press("Tab")
        expect(page.locator(".work-row").first).to_be_focused()
        page.keyboard.press("ArrowRight")
        expect(page.locator(".work-row").nth(1)).to_be_focused()


def test_episode_finds_more_files_when_title_search_has_both_languages(search_server, monkeypatch):
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    exact_queries = []

    async def catalog(self, query, languages):
        episode = _match("ep-1", "Episode 1", "episode", season=1, episode=1, parent_title="Harbor")
        if query == "Harbor S01E01":
            exact_queries.append(query)
            return ProviderSearchCatalog(
                matches=[episode],
                results=[
                    replace(_result(episode, "Harbor.S01E01.other-release.en.srt"), id="en-other")
                ],
            )
        return ProviderSearchCatalog(
            matches=[episode],
            results=[
                _result(episode, "Harbor.S01E01.en.srt"),
                _result(episode, "Harbor.S01E01.zh.srt", "zh"),
            ],
        )

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    with _studio(search_server, 1280, 900) as page:
        _search(page, "Harbor")
        page.get_by_text("Harbor", exact=True).click()
        card = page.locator(".work-card").filter(has_text="Harbor")
        card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
        card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
        expect(page.get_by_text("Harbor.S01E01.zh.srt")).to_be_visible()
        page.get_by_role("button", name=re.compile(r"^Target \d+$")).click()
        expect(page.get_by_text("Harbor.S01E01.en.srt")).to_be_visible()
        expect(page.get_by_text("Harbor.S01E01.other-release.en.srt")).to_be_visible()
        page.get_by_role("button", name=re.compile(r"^Titles \d+$")).click()
        card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
        assert exact_queries == ["Harbor S01E01"]


def test_populated_episode_waits_for_season_sweep_before_exact_language_lookup(
    search_server, monkeypatch
):
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    season_started = threading.Event()
    release_season = threading.Event()
    exact_queries = []
    queries = []

    async def catalog(self, query, languages):
        queries.append(query)
        if query == "Harbor S01":
            season_started.set()
            assert await asyncio.to_thread(release_season.wait, 10)
            return await _catalog(self, query, languages)
        if query == "Harbor S01E01":
            exact_queries.append(query)
            episode = _match(
                "ep-1", "Episode 1", "episode", season=1, episode=1, parent_title="Harbor"
            )
            return ProviderSearchCatalog(
                matches=[episode], results=[_result(episode, "Harbor.S01E01.zh.srt", "zh")]
            )
        return await _catalog(self, query, languages)

    aggregate = search_server.controller._aggregator.search_catalog

    async def add_skeleton(query, languages, **kwargs):
        result = await aggregate(query, languages, **kwargs)
        if query == "Harbor":
            for work in result.works:
                if work.title == "Harbor":
                    work.seasons[0].episodes.append(
                        AggregatedEpisode(1, 3, "Episode 3", "skeleton:1:3")
                    )
        return result

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    monkeypatch.setattr(search_server.controller._aggregator, "search_catalog", add_skeleton)
    try:
        with _studio(search_server, 1280, 900) as page:
            _search(page, "Harbor")
            page.get_by_text("Harbor", exact=True).click()
            card = page.locator(".work-card").filter(has_text="Harbor")
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            assert season_started.wait(5), queries
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
            assert exact_queries == []
            release_season.set()
            expect(page.get_by_text("Harbor.S01E01.zh.srt")).to_be_visible()
            assert exact_queries == ["Harbor S01E01"]
    finally:
        release_season.set()


def test_older_episode_lookup_does_not_replace_newer_selection(search_server, monkeypatch):
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    first_started = threading.Event()
    release_first = threading.Event()
    queries = []

    async def catalog(self, query, languages):
        queries.append(query)
        if query == "Harbor S01E01":
            first_started.set()
            assert await asyncio.to_thread(release_first.wait, 10)
        if query in {"Harbor S01E01", "Harbor S01E02"}:
            episode_no = int(query[-2:])
            episode = _match(
                f"ep-{episode_no}",
                f"Episode {episode_no}",
                "episode",
                season=1,
                episode=episode_no,
                parent_title="Harbor",
            )
            return ProviderSearchCatalog(
                matches=[episode],
                results=[_result(episode, f"Harbor.S01E{episode_no:02d}.zh.srt", "zh")],
            )
        return await _catalog(self, query, languages)

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    try:
        with _studio(search_server, 1280, 900) as page:
            _search(page, "Harbor")
            page.get_by_text("Harbor", exact=True).click()
            card = page.locator(".work-card").filter(has_text="Harbor")
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
            assert first_started.wait(5), queries
            card.locator(".work-nested").get_by_text("S01E02", exact=False).click()
            expect(page.get_by_text("Harbor.S01E02.zh.srt")).to_be_visible()
            with page.expect_response(
                lambda response: (
                    response.url.endswith("/api/search/episode")
                    and response.request.post_data_json["episode"] == 1
                )
            ):
                release_first.set()
            page.wait_for_timeout(200)
            expect(page.get_by_text("Harbor.S01E02.zh.srt")).to_be_visible()
            expect(page.get_by_text("Harbor.S01E01.zh.srt")).to_have_count(0)
    finally:
        release_first.set()


def test_reselecting_busy_episode_uses_its_pending_lookup(search_server, monkeypatch):
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    started = threading.Event()
    release = threading.Event()
    exact_queries = []

    async def catalog(self, query, languages):
        if query == "Harbor S01E01":
            exact_queries.append(query)
            started.set()
            assert await asyncio.to_thread(release.wait, 10)
            episode = _match(
                "ep-1", "Episode 1", "episode", season=1, episode=1, parent_title="Harbor"
            )
            return ProviderSearchCatalog(
                matches=[episode], results=[_result(episode, "Harbor.S01E01.zh.srt", "zh")]
            )
        return await _catalog(self, query, languages)

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    try:
        with _studio(search_server, 1280, 900) as page:
            search = _search(page, "Harbor")
            page.get_by_text("Harbor", exact=True).click()
            card = page.locator(".work-card").filter(has_text="Harbor")
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
            assert started.wait(5)
            busy_episode = card.get_by_role("button", name=re.compile("S01E01"))
            expect(busy_episode).to_be_disabled()
            expect(busy_episode).to_have_attribute("aria-busy", "true")
            card.get_by_role("button", name=re.compile("Season 1")).focus()
            page.keyboard.press("ArrowDown")
            expect(busy_episode).to_be_focused()
            page.keyboard.press("Enter")
            expect(card.get_by_role("button", name=re.compile("S01E02"))).to_be_visible()
            expect(busy_episode).to_be_focused()
            card.locator(".work-row").focus()
            search.focus()
            for _ in range(2):
                search.press("ArrowDown")
            search.press("Enter")
            release.set()
            expect(page.get_by_text("Harbor.S01E01.zh.srt")).to_be_visible()
            assert exact_queries == ["Harbor S01E01"]
    finally:
        release.set()


@pytest.mark.parametrize("lookup", ["episode", "season"])
def test_old_lookup_does_not_keep_new_search_shimmering(search_server, monkeypatch, lookup):
    started = threading.Event()
    release = threading.Event()
    held_query = "Harbor S01" if lookup == "season" else "Harbor S01E01"

    async def catalog(self, query, languages):
        if query == held_query:
            started.set()
            assert await asyncio.to_thread(release.wait, 10)
        return await _catalog(self, query, languages)

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    if lookup == "season":
        aggregate = search_server.controller._aggregator.search_catalog

        async def add_skeleton(query, languages, **kwargs):
            result = await aggregate(query, languages, **kwargs)
            if query == "Harbor":
                for work in result.works:
                    if work.title == "Harbor":
                        work.seasons[0].episodes.append(
                            AggregatedEpisode(1, 3, "Episode 3", "skeleton:1:3")
                        )
            return result

        monkeypatch.setattr(search_server.controller._aggregator, "search_catalog", add_skeleton)
    try:
        with _studio(search_server, 1280, 900) as page:
            _search(page, "Harbor")
            page.get_by_text("Harbor", exact=True).click()
            card = page.locator(".work-card").filter(has_text="Harbor")
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            if lookup == "episode":
                card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
            assert started.wait(5)
            with page.expect_response(
                lambda response: (
                    response.url.endswith("/api/search")
                    and response.request.post_data_json["title"] == "nothing"
                )
            ):
                _search(page, "nothing")
            with page.expect_response(
                lambda response: (
                    response.url.endswith(f"/api/search/{lookup}")
                    and response.request.post_data_json["season"] == 1
                )
            ):
                release.set()
            expect(page.locator(".search-shimmer")).to_have_count(0)
            expect(page.get_by_text("No titles found for “nothing”")).to_be_visible()
            assert search_server.controller._state.search_results == []
    finally:
        release.set()


def test_episode_lookup_waits_for_progressive_title_search(search_server, monkeypatch):
    search_server.controller._state.source_language = "zh"
    search_server.controller._state.target_language = "en"
    search_server.controller.config.source_language = "zh"
    search_server.controller.config.target_language = "en"
    slow_started = threading.Event()
    release_slow = threading.Event()
    exact_queries = []

    class SlowProvider:
        provider_code = "slow"
        provider_label = "Slow"

        async def search_catalog(self, query, languages):
            if query == "Harbor":
                slow_started.set()
                assert await asyncio.to_thread(release_slow.wait, 10)
            return ProviderSearchCatalog(matches=[], results=[])

    async def catalog(self, query, languages):
        if query == "Harbor S01E01":
            exact_queries.append(query)
            episode = _match(
                "ep-1", "Episode 1", "episode", season=1, episode=1, parent_title="Harbor"
            )
            return ProviderSearchCatalog(
                matches=[episode], results=[_result(episode, "Harbor.S01E01.zh.srt", "zh")]
            )
        return await _catalog(self, query, languages)

    search_server.controller._aggregator.providers = (
        *search_server.controller._aggregator.providers,
        SlowProvider(),
    )
    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    try:
        with _studio(search_server, 1280, 900) as page:
            _search(page, "Harbor")
            assert slow_started.wait(5)
            page.get_by_text("Harbor", exact=True).click()
            card = page.locator(".work-card").filter(has_text="Harbor")
            card.locator(".work-nested").get_by_text("Season 1", exact=True).click()
            card.locator(".work-nested").get_by_text("S01E01", exact=False).click()
            assert exact_queries == []
            release_slow.set()
            expect(page.get_by_text("Harbor.S01E01.zh.srt")).to_be_visible()
            assert exact_queries == ["Harbor S01E01"]
    finally:
        release_slow.set()


@pytest.mark.parametrize("configured", [True, False])
def test_live_screen_translation_needs_no_catalog_title(search_server, configured):
    if not configured:
        search_server.controller.config.subdl_api_key = ""
    with _studio(search_server, 1280, 900) as page:
        translate = page.get_by_role("button", name="Translate on-screen subtitles")
        if configured:
            expect(translate).to_have_count(0)
            _search(page, "nothing")
            expect(page.get_by_text("No titles found for “nothing”")).to_be_visible()
        with page.expect_response("**/api/session/prepare") as prepared:
            translate.click()
        session = prepared.value.json()["session"]
        assert session["feature_id"] is None
        assert session["target_match_mode"] == "direct_translation"
        assert session["title"] == ("nothing" if configured else "")
        expect(page.get_by_text("Session ready", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()


def test_prepare_error_starts_repair_and_only_downloads_after_consent(search_server, monkeypatch):
    from meocosub2.errors import TranslationError

    search_server.controller.config.subdl_api_key = ""
    monkeypatch.setattr(
        search_server.controller,
        "prepare_session",
        AsyncMock(side_effect=TranslationError("Model missing")),
    )

    import time

    from meocosub2.engine import repair

    # Exercise both requests through the real server and worker progress callback.
    search_server.controller.config.ocr_engine = "windows"
    core = AsyncMock()
    release_core = threading.Event()
    release_ocr = threading.Event()
    operation_ids = []
    observed_status = []
    observed_progress = []
    original_status = search_server.controller.get_engine_status_payload

    async def status():
        observed_status.append(time.monotonic())
        return await original_status()

    async def check(method, params, *, progress, **_):
        assert method == "checkRepair" and params["requireTranslation"]
        allow_download = params["allowDownload"]
        progress("Automatic trial: 2/5" if allow_download else "Repair: model 42%")
        assert await asyncio.to_thread(release_core.wait, 15)
        return {
            "translation": {"state": "restored" if allow_download else "needsDownload"},
            "acceleration": {"state": "notInstalled"},
        }

    async def probe(*_):
        assert await asyncio.to_thread(release_ocr.wait, 15)
        return {"state": "healthy", "detail": "Windows OCR · en-US"}

    from meocosub2.overlay import asset_repair

    monkeypatch.setattr(core, "request", check)
    monkeypatch.setattr(engine, "_core", lambda: core)
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(repair, "_check_bge", lambda *_: {"state": "notInstalled"})
    monkeypatch.setattr(asset_repair, "check_ocr", probe)
    monkeypatch.setattr(search_server.controller, "get_engine_status_payload", status)

    def observe(request):
        if "/api/engine/repair/progress?" in request.url:
            observed_progress.append(request.url)

    with _studio(search_server, 900, 700) as page:
        page.get_by_role("button", name="Translate on-screen subtitles").click()
        error = page.get_by_role("alert").filter(has_text="Model missing")
        with page.expect_request("**/api/engine/repair") as checked:
            error.get_by_role("button", name="Check & Repair").click()
        first = checked.value.post_data_json
        operation_ids.append(first.pop("operationId"))
        assert first == {"allowDownload": False, "requireTranslation": True}
        dialog = page.get_by_role("dialog", name="Settings")
        page.on("request", observe)
        expect(dialog).to_have_css("background-color", "rgb(18, 18, 24)")
        expect(
            dialog.get_by_role("progressbar", name="Verifying the translation model · 42%")
        ).to_have_attribute("value", "42")
        expect(dialog.locator(".repair-spinner")).to_have_css("animation-name", "repair-turn")
        page.emulate_media(reduced_motion="reduce")
        expect(dialog.locator(".repair-spinner")).to_have_css("animation-name", "none")
        before = list(observed_status)
        expect(dialog.get_by_text(re.compile(r"Elapsed 0:0[1-9]"))).to_be_visible()
        assert before == observed_status
        assert any(operation_ids[0] in url for url in observed_progress)
        release_core.set()
        expect(dialog.get_by_text("Checking OCR…", exact=True)).to_be_visible()
        expect(dialog.get_by_role("progressbar")).to_have_count(0)
        expect(dialog.get_by_text("Download needed", exact=True)).to_be_visible()
        expect(dialog.get_by_text("Subtitle matching", exact=True)).to_be_visible()
        expect(dialog.get_by_role("button", name="Download and repair")).to_have_count(0)
        release_ocr.set()
        expect(dialog.get_by_text("Download needed", exact=True)).to_be_visible()
        expect(dialog.get_by_role("button", name="Download and repair")).to_be_enabled()
        release_core.clear()
        with page.expect_request("**/api/engine/repair") as downloaded:
            dialog.get_by_role("button", name="Download and repair").click()
        second = downloaded.value.post_data_json
        operation_ids.append(second.pop("operationId"))
        assert operation_ids[0] != operation_ids[1]
        assert second == {
            "allowDownload": True,
            "requireTranslation": True,
        }
        expect(dialog.get_by_text("Testing translation performance · trial 2 of 5")).to_be_visible()
        expect(dialog.get_by_role("progressbar")).to_have_count(0)
        expect(dialog.get_by_text("Download needed", exact=True)).to_have_count(0)
        release_core.set()
        expect(dialog.get_by_text("Repaired", exact=True)).to_be_visible()
        expect(dialog.locator(".repair-running")).to_have_count(0)


def test_skipped_acceleration_is_optional_and_retries_in_the_repair_result(
    search_server, monkeypatch
):
    from meocosub2.core_client import CoreError
    from meocosub2.engine import repair
    from meocosub2.overlay import asset_repair

    profile = {
        "componentId": "snapdragon",
        "downloadBytes": 23_000_000,
        "canDownload": True,
        "offer": False,
        "canCalibrate": True,
        "selected": "gpu",
    }
    attempts = []
    checks = []
    installed = False
    release_download = threading.Event()

    class Core:
        process_generation = 1
        hello_result = {"capabilities": ["automaticProfile"]}

        async def request(self, method, params, *, progress, **_):
            nonlocal installed
            if method == "checkRepair":
                checks.append(params)
                return {
                    "translation": {"state": "healthy"},
                    "acceleration": {"state": "healthy" if installed else "notInstalled"},
                }
            assert method == "configureAutomatic" and params == {"action": "download"}
            attempts.append(params)
            progress("Acceleration 1/2: 42% (ETA: 85s)")
            assert await asyncio.to_thread(release_download.wait, 15)
            if len(attempts) == 1:
                raise CoreError("OFFLINE", "Offline")
            installed = True
            return {**profile, "canDownload": False, "selected": "gpu"}

    # The read-only profile uses a separate Core, as it does in the studio.
    class Control:
        def __init__(self, _):
            pass

        async def request(self, method, params, **_):
            assert method == "automaticProfile" and params == {}
            return {**profile, "canDownload": not installed}

        def abort(self):
            pass

    monkeypatch.setattr(engine, "_core", Core)
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "CoreClient", Control)
    monkeypatch.setattr(engine, "resolve_core_executable", lambda: "fixture")
    monkeypatch.setattr(repair, "_check_bge", lambda *_: {"state": "healthy"})
    monkeypatch.setattr(
        asset_repair,
        "check_ocr",
        AsyncMock(return_value={"state": "needsDownload", "detail": "ko-KR"}),
    )
    with _studio(search_server, 1000, 800) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings")
        dialog.get_by_role("button", name="Check & Repair", exact=True).click()
        section = dialog.get_by_role("region", name="Check & Repair", exact=True)
        section.get_by_role("button", name="Check & Repair", exact=True).click()
        download = section.get_by_role(
            "button", name=re.compile(r"^Download acceleration \(23 MB\)")
        )
        expect(download).to_be_enabled()
        assert not attempts
        other = section.locator("div[data-state]").filter(has_text="Subtitle recognition")
        expect(other.get_by_text("Download needed", exact=True)).to_be_visible()
        with page.expect_request("**/api/engine/automatic") as post:
            download.click()
        assert (
            post.value.post_data_json["action"] == "download"
            and post.value.post_data_json["operationId"]
        )
        expect(
            section.get_by_role("progressbar", name=re.compile("About 2 min left"))
        ).to_have_attribute("value", "42")
        expect(other.get_by_text("Download needed", exact=True)).to_be_visible()
        release_download.set()
        expect(section.get_by_role("alert")).to_have_text("Acceleration setup could not finish.")
        retry = section.get_by_role("button", name="Retry acceleration download (23 MB)")
        expect(retry).to_be_enabled()
        release_download.clear()
        retry.click()
        expect(section.get_by_role("progressbar")).to_have_attribute("value", "42")
        release_download.set()
        acceleration = section.locator("div[data-state]").filter(
            has_text="Translation acceleration"
        )
        expect(acceleration.get_by_text("Verified", exact=True)).to_be_visible()
        expect(download).to_have_count(0)
        expect(retry).to_have_count(0)
        expect(other.get_by_text("Download needed", exact=True)).to_be_visible()
        assert len(checks) == 2 and all(not p["allowDownload"] for p in checks)
        assert len(attempts) == 2


@pytest.mark.parametrize(("eligible", "cpu_locked"), [(False, False), (True, True)])
def test_repair_hides_optional_acceleration_when_ineligible_or_cpu_locked(
    search_server, monkeypatch, eligible, cpu_locked
):
    monkeypatch.setattr(
        engine, "status", lambda: engine.EngineStatus("ready", "Ready", cpu_locked=cpu_locked)
    )
    report = {
        "components": {
            "translation": {"state": "healthy"},
            "acceleration": {"state": "notInstalled"},
            "ocr": {"state": "healthy"},
            "matching": {"state": "notInstalled"},
        },
        "ocrLanguage": "en-US",
    }
    monkeypatch.setattr(search_server.controller, "check_repair", AsyncMock(return_value=report))
    profile = AsyncMock(
        return_value={
            "componentId": "optional" if eligible else None,
            "downloadBytes": 1_000_000 if eligible else 0,
            "canDownload": eligible,
            "offer": False,
            "canCalibrate": False,
            "selected": "cpu" if cpu_locked else None,
        }
    )
    monkeypatch.setattr(search_server.controller, "automatic_profile", profile)
    with _studio(search_server, 1000, 800) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings")
        dialog.get_by_role("button", name="Check & Repair", exact=True).click()
        section = dialog.get_by_role("region", name="Check & Repair", exact=True)
        with page.expect_response("**/api/engine/automatic") as observed:
            section.get_by_role("button", name="Check & Repair", exact=True).click()
        assert observed.value.json()["canDownload"] == eligible
        expect(section.get_by_text("Check complete.", exact=True)).to_be_visible()
        expect(
            section.get_by_role("button", name=re.compile("Download acceleration"))
        ).to_have_count(0)
        profile.assert_awaited_once_with()


@pytest.mark.parametrize("tab", ["source", "target"])
def test_up_arrow_with_more_subtitles_than_titles(search_server, monkeypatch, tab):
    async def catalog(self, query, languages):
        movie = _match("movie", "Paper Lanterns", "movie")
        return ProviderSearchCatalog(
            matches=[movie],
            results=[
                replace(
                    _result(movie, f"Paper.{n}.{language}.srt", language),
                    id=f"movie-{language}-{n}",
                )
                for language in ("en", "zh")
                for n in range(5)
            ],
        )

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    with _studio(search_server, 1280, 900) as page:
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        search = _search(page, "Paper")
        page.get_by_text("Paper Lanterns", exact=True).click()
        language = "en"
        if tab == "target":
            page.get_by_text("Paper.0.en.srt", exact=True).click()
            language = "zh"
        page.get_by_text(f"Paper.4.{language}.srt", exact=True).wait_for()
        search.focus()
        for _ in range(4):
            search.press("ArrowDown")
        search.press("ArrowUp")
        focused = page.locator('[data-cursor-row="2"]')
        expect(focused).to_have_css("background-color", "rgba(242, 199, 143, 0.12)")
        assert errors == []


@pytest.fixture
def ready_page(search_server, monkeypatch):
    async def catalog(self, query, languages):
        movies = [_match(str(i), f"Lantern {i}", "movie") for i in range(8)]
        return ProviderSearchCatalog(
            matches=movies,
            results=[
                _result(movie, f"{movie.title}.{lang}.srt", lang)
                for movie in movies
                for lang in ("en", "zh")
            ],
        )

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    with _studio(search_server, 1024, 600) as page:
        search = _search(page, "Lantern")
        page.get_by_text("Lantern 1", exact=True).click()
        page.get_by_text("Lantern 1.en.srt").click()
        page.get_by_text("Lantern 1.zh.srt").click()
        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_enabled()
        page.get_by_role("button", name="Titles 8").click()
        search.fill("Lantern ")
        expect(page.locator(".work-row")).to_have_count(8)
        yield page


@pytest.mark.parametrize("key", ["ArrowDown", "Control+k"])
def test_keyboard_brings_the_title_or_search_back_into_view(ready_page, key):
    search = ready_page.locator('input[data-palette="true"]')
    ready_page.get_by_role("button", name="Edit subtitles", exact=True).scroll_into_view_if_needed()
    expect(search).to_be_focused()
    expect(search).not_to_be_in_viewport()
    ready_page.keyboard.press(key)
    target = search if key == "Control+k" else ready_page.locator('.work-row[data-focused="true"]')
    expect(target).to_be_in_viewport(ratio=1)


def test_pending_page_scroll_keeps_the_language_menu_open(ready_page):
    source = ready_page.get_by_role("button", name="Source language: EN", exact=True)
    # Mouseup and click run together, before the browser delivers the scroll event.
    source.evaluate("""button => {
        const page = button.closest(".studio-page");
        button.addEventListener("mouseup", () => {
            page.addEventListener("scroll", () => { window.pageScrolled = true; }, {once: true});
            page.scrollBy(0, 8);
        }, {once: true});
    }""")
    source.click()
    ready_page.wait_for_function("window.pageScrolled")
    expect(ready_page.locator(".language-menu:popover-open")).to_be_visible()


def test_scrolling_the_page_closes_the_language_menu(ready_page):
    source = ready_page.get_by_role("button", name="Source language: EN", exact=True)
    source.click()
    menu = ready_page.locator(".language-menu:popover-open")
    expect(menu).to_be_visible()
    ready_page.mouse.move(20, 300)
    ready_page.mouse.wheel(0, 600)
    expect(source).not_to_be_in_viewport()
    expect(menu).to_be_hidden()


def test_large_start_button_fits_the_narrow_palette(search_server):
    search_server.controller.config.subdl_api_key = ""
    with _studio(search_server, 320, 600, scrollbars=True) as page:
        page.evaluate("localStorage.setItem('meocosub2.fontScale', 'large')")
        page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
        page.get_by_role("button", name="Translate on-screen subtitles").click()
        start = page.get_by_role("button", name="Start OCR and sync")
        expect(start).to_be_enabled()
        start.scroll_into_view_if_needed()
        expect(start).to_be_in_viewport(ratio=1)


def test_a_narrow_window_keeps_the_prepared_session_usable(search_server):
    with _studio(search_server, 390, 844) as page:
        _search(page, "Paper")
        page.get_by_text("Paper Lanterns").click()
        page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt").click()
        page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.zh.srt").click()
        start = page.get_by_role("button", name="Start OCR and sync")
        expect(start).to_be_enabled()
        box = start.bounding_box()
        assert box is not None and box["x"] + box["width"] <= 390
        page.get_by_role("button", name="Edit subtitles", exact=True).click()
        expect(page.get_by_role("dialog", name="Edit subtitles · Optional")).to_be_visible()


def test_a_chinese_display_language_gets_the_chinese_studio(search_server):
    with _studio(search_server, 1280, 900, locale="zh-CN") as page:
        expect(page.get_by_role("heading", name="你在看什么？")).to_be_visible()
        assert page.evaluate("document.documentElement.lang") == "zh-CN"
        _search(page, "nothing")
        expect(page.get_by_text("没有找到“nothing”")).to_be_visible()


def test_the_interface_language_switches_live_and_is_kept(search_server):
    with _studio(search_server, 1280, 900) as page:
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="General", exact=True).click()
        with page.expect_response("**/api/config") as saved:
            dialog.get_by_role("combobox", name="Interface language").select_option("zh-CN")
        assert saved.value.json()["ui"] == {"language": "zh-CN"}
        assert search_server.controller.config.ui_language == "zh-CN"
        expect(page.get_by_role("dialog", name="设置", exact=True)).to_be_visible()
        page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
        expect(page.get_by_role("heading", name="你在看什么？")).to_be_visible()


def test_a_narrow_chinese_window_keeps_the_prepared_session_usable(search_server):
    search_server.controller.config.ui_language = "zh-CN"
    with _studio(search_server, 390, 844) as page:
        _search(page, "Paper")
        page.get_by_text("Paper Lanterns").click()
        page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt").click()
        page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.zh.srt").click()
        start = page.get_by_role("button", name="开始识别并同步")
        expect(start).to_be_enabled()
        box = start.bounding_box()
        assert box is not None and box["x"] + box["width"] <= 390


def test_tab_moves_on_from_the_palette_after_its_last_tab(tmp_path):
    with _studio(_prepared_server(tmp_path), 1280, 900) as page:
        search = page.locator('input[data-palette="true"]')
        search.focus()
        search.press("Tab")
        search.press("Tab")
        assert page.evaluate("document.activeElement.dataset.palette") == "true"
        search.press("Tab")
        # The palette retries its own focus for a moment after it appears; none
        # of those retries may take focus back from where Tab moved it.
        page.wait_for_timeout(1200)
        assert page.evaluate("document.activeElement.dataset.palette") is None


def test_live_controls_show_the_session_warning_and_keep_it_after_stop(tmp_path):
    server = _prepared_server(tmp_path)
    warning = "PP-OCRv6 could not start. Using Windows OCR."
    server.controller._state.status = "running"
    server.controller._state.warning_message = warning
    with _studio(server, 1280, 900) as page:
        expect(page.get_by_text(warning)).to_be_visible()
        expect(page.get_by_role("button", name="Stop sync")).to_have_count(0)

        page.get_by_role("button", name="Hide warning").press("Enter")
        expect(page.get_by_text(warning)).to_have_count(0)
        page.get_by_role("button", name="Show warning").press("Enter")
        expect(page.get_by_text(warning)).to_be_visible()
        page.get_by_role("button", name="Hide warning").press("Enter")
        page.get_by_role("button", name="Stop sync").press("Enter")

        expect(page.get_by_role("button", name="Start OCR and sync")).to_be_visible()
        expect(page.locator(".source-health-text")).to_have_text(warning)


@pytest.mark.parametrize("language", ["en", "zh-CN"])
def test_match_status_fits_the_pill_and_the_live_controls(tmp_path, language):
    server = _prepared_server(tmp_path)
    server.controller.config.ui_language = language
    state = server.controller._state
    state.status = "running"
    state.subtitle_match = "matched"
    state.prepared_session.feature_id = "episode"
    state.search_matches = [
        {
            "matchId": "episode",
            "title": "The One With a Name",
            "parentTitle": "A Series With a Title Longer Than the Live Controls Have Room For",
            "season": 1,
            "episode": 2,
        }
    ]
    with _studio(server, 620, 44) as page:
        page.add_init_script(
            """window.asked = [];
            window.__TAURI__ = {
              core: { invoke: async (command, args) => {
                if (command === "peek_live_controls") window.asked.push(args.statusWidthCss);
                return null;
              } },
              event: { listen: async (name, handler) => {
                if (name === "live-controls-view") window.view = handler;
                return () => {};
              } },
            };"""
        )
        page.goto(urljoin(page.url, f"/?token={TEST_TOKEN}&desktopLaunch=1"))
        pill = page.locator(".live-controls-pill")
        page.wait_for_function("window.asked.length === 1 && !!window.view")
        page.evaluate("window.view({ payload: { view: 'status', leftCss: 40 } })")
        expect(pill).to_be_visible()
        expect(page.locator(".live-controls-stop")).to_be_hidden()
        assert pill.bounding_box()["x"] == 40
        assert page.evaluate("window.asked[0]") == pytest.approx(
            pill.bounding_box()["width"], abs=1
        )

        page.evaluate("window.view({ payload: { view: 'controls', leftCss: 0 } })")
        expect(pill).to_be_hidden()
        episode = page.locator(".live-controls-status .live-controls-episode")
        expect(episode).to_have_text("S01E02")
        status = page.locator(".live-controls-status").bounding_box()
        seen = episode.bounding_box()
        assert seen["x"] + seen["width"] <= status["x"] + status["width"]
        stop = page.locator(".live-controls-stop").bounding_box()
        assert stop["x"] + stop["width"] <= 620 - 8


def test_each_match_is_announced_and_losing_the_place_is_not(tmp_path):
    server = _prepared_server(tmp_path)
    state = server.controller._state
    state.status, state.subtitle_match = "running", "matching"
    with _studio(server, 620, 44) as page:
        page.add_init_script(
            """window.asked = 0;
            window.__TAURI__ = {
              core: { invoke: async (command, args) => {
                if (command === "peek_live_controls" && args.statusWidthCss) window.asked += 1;
                return null;
              } },
              event: { listen: async () => () => {} },
            };"""
        )
        sent = []
        page.route_web_socket("**/ws/app*", sent.append)
        page.goto(urljoin(page.url, f"/?token={TEST_TOKEN}&desktopLaunch=1"))
        page.wait_for_function("window.asked === 1")

        def report(match):
            state.subtitle_match = match
            message = {"type": "state", "state": server.controller.state_snapshot()}
            sent[-1].send(json.dumps(message))

        status = page.locator(".live-controls-status")
        for match, label, asked in (
            ("matched", "Matched", 2),
            ("matching", "Matching subtitles", 2),
            ("matched", "Matched", 3),
        ):
            report(match)
            expect(status).to_contain_text(label)
            page.wait_for_timeout(50)
            assert page.evaluate("window.asked") == asked, match


@pytest.mark.parametrize("language", ["en", "zh-CN"])
def test_every_match_status_fits_beside_the_live_controls(tmp_path, language):
    server = _prepared_server(tmp_path)
    server.controller.config.ui_language = language
    state = server.controller._state
    state.status = "running"
    state.warning_message = "PP-OCRv6 could not start. Using Windows OCR."
    # The most buttons there can be.
    server.controller.config.plate_position = {"x": 0.5, "y": 0.2, "edge": "top"}
    with _studio(server, 620, 44) as page:
        for match in ("matching", "matched", "unmatched", "translating"):
            state.subtitle_match = match
            page.goto(urljoin(page.url, f"/?token={TEST_TOKEN}&desktopLaunch=1"))
            page.locator(".live-controls-warn").click()
            status = page.locator(".live-controls-status")
            expect(status).to_be_visible()
            room = status.evaluate("(el) => [el.scrollWidth, el.clientWidth]")
            assert room[0] <= room[1], (match, room)
            assert status.bounding_box()["height"] <= 44, match
            last = page.locator(".live-controls-warn").bounding_box()
            assert last["x"] + last["width"] <= 620 - 8, match


def test_a_moved_plate_can_be_put_back_from_the_live_controls(tmp_path):
    server = _prepared_server(tmp_path)
    server.controller._state.status = "running"
    server.controller.config.plate_position = {"x": 0.4, "y": 0.25, "edge": "bottom"}
    server.controller.config.overlay_in_screen_capture = True
    with _studio(server, 620, 280) as page:
        page.add_init_script(
            """window.calls = [];
            window.__TAURI__ = {
              core: { invoke: async (command, args) => {
                window.calls.push([command, args]);
                return null;
              } },
              event: { listen: async () => () => {} },
            };"""
        )
        # The page applies its first state only once the languages are there too.
        page.goto(
            urljoin(page.url, f"/?token={TEST_TOKEN}&desktopLaunch=1"), wait_until="networkidle"
        )
        style = page.get_by_role("button", name="Style", exact=True)
        reset = page.get_by_role("button", name="Reset position")
        style.click()
        reset.click()
        # The controls follow the plate only once no panel holds them.
        expect(style).to_have_attribute("aria-expanded", "false")
        calls = dict(page.evaluate("window.calls"))
        assert "reset_plate_position" in calls
        assert calls["enter_live_mode"]["platePosition"] == {"x": 0.4, "y": 0.25, "edge": "bottom"}
        assert calls["enter_live_mode"]["recorded"] is True

        # The shell saves the change, and the button goes with it.
        page.request.put(
            urljoin(page.url, "/api/config"),
            headers={"X-Meowcal-Token": TEST_TOKEN},
            data={"plate": {"position": None}},
        )
        style.click()
        expect(page.get_by_role("button", name="More settings")).to_be_visible()
        expect(reset).to_have_count(0)


def test_plate_restores_the_current_line_and_silence_after_reconnecting(search_server):
    snapshots = iter(["First cue", "", "Next cue"])
    sockets = []

    def connected(ws):
        sockets.append(ws)
        ws.send(
            json.dumps(
                {
                    "type": "state",
                    "state": {
                        "status": "running",
                        "last_subtitle": next(snapshots),
                        "last_subtitle_source": "translated",
                    },
                }
            )
        )

    with _studio(search_server, 900, 500) as page:
        page.route_web_socket("**/ws/app*", connected)
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))
        line = page.locator("#line")
        expect(line).to_have_text("First cue")
        sockets[-1].close()
        expect(page.locator("#plate")).to_have_class(re.compile("is-empty"))
        sockets[-1].close()
        expect(line).to_have_text("Next cue")
        expect(line).to_have_class(re.compile("is-provisional"))


def _row_look(row):
    return row.evaluate(
        """(row) => {
          const style = getComputedStyle(row);
          const text = document.createRange();
          text.selectNodeContents(row);
          return {
            fill: style.backgroundColor,
            ring: style.boxShadow,
            edge: style.borderLeftWidth,
            textLeft: text.getBoundingClientRect().left,
          };
        }"""
    )


def test_result_states_look_different_without_moving_the_text(search_server):
    with _studio(search_server, 1280, 900) as page:
        search = _search(page, "Paper")
        page.get_by_text("Paper Lanterns").click()
        page.get_by_text("Paper.Lanterns.2021.WEB-DL.1080p.en.srt").click()
        expect(search).to_have_attribute("placeholder", "Filter target subtitles…")
        search.press("Shift+Tab")
        rows = page.locator(".palette-result")
        picked = rows.filter(has_text="Paper.Lanterns.2021.WEB-DL.1080p.en.srt")
        expect(picked).to_have_attribute("aria-pressed", "true")

        page.mouse.move(1, 1)
        states = {}
        for focused in ("true", "false"):
            for pressed in ("true", "false"):
                picked.evaluate(
                    "(row, [f, p]) => { row.dataset.focused = f; row.ariaPressed = p; }",
                    [focused, pressed],
                )
                states[focused, pressed] = _row_look(picked)
        picked.hover()
        states["hover"] = _row_look(picked)

        assert {look["edge"] for look in states.values()} == {"0px"}
        assert len({look["textLeft"] for look in states.values()}) == 1
        plain, hover = states["false", "false"], states["hover"]
        chosen, focused = states["false", "true"], states["true", "false"]
        assert plain["ring"] == hover["ring"] == "none"
        assert len({plain["fill"], hover["fill"], chosen["fill"]}) == 3
        assert len({plain["ring"], chosen["ring"], focused["ring"]}) == 3


def test_plate_fits_its_window_to_the_line_and_carries_no_mark(search_server):
    with _studio(search_server, 900, 500) as page:
        page.add_init_script(
            """window.fits = [];
            window.__TAURI__ = { core: { invoke: async (command, size) => {
              if (command === "fit_overlay") window.fits.push(size);
            } } };"""
        )
        sent = []
        page.route_web_socket("**/ws/app*", sent.append)
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))
        lines = (("Short", "target"), ("A much longer line", "translated"))
        for count, (text, source) in enumerate(lines, start=1):
            sent[-1].send(json.dumps({"type": "subtitle", "text": text, "source": source}))
            expect(page.locator("#plate")).to_have_text(text)
            # The page measures on the next frame, so the next line has to wait.
            page.wait_for_function("count => window.fits.length === count", arg=count)
        short, longer = page.evaluate("window.fits")
        assert short["widthCss"] < longer["widthCss"] < 900
        assert short["heightCss"] == longer["heightCss"]


def test_a_line_stays_on_the_plate_until_the_viewer_lets_go_of_it(search_server):
    with _studio(search_server, 900, 500) as page:
        page.add_init_script(
            """window.fits = [];
            window.__TAURI__ = {
              core: { invoke: async (command, size) => { window.fits.push(size ?? null); } },
              event: { listen: async (name, handler) => {
                if (name === "plate-held") window.held = (payload) => handler({ payload });
              } },
            };"""
        )
        sent = []
        page.route_web_socket("**/ws/app*", lambda ws: sent.append(ws))
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))

        def say(text):
            sent[-1].send(json.dumps({"type": "subtitle", "text": text, "source": "matched"}))

        plate = page.locator("#plate")
        say("Short")
        expect(plate).to_have_text("Short")
        page.evaluate("window.held(true)")
        say("The next line")
        expect(plate).to_have_text("The next line")
        say("")
        page.wait_for_timeout(100)
        expect(plate).to_have_text("The next line")
        page.evaluate("window.held(false)")
        expect(plate).to_have_class("plate is-empty")
        # Told there is no line, the shell leaves the plate where it was.
        page.wait_for_function("window.fits.at(-1) === null")


def test_the_strip_goes_at_once_when_its_line_ends(search_server):
    sent = []
    with _studio(search_server, 900, 500) as page:
        page.route_web_socket("**/ws/app*", sent.append)
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))
        # A fade this slow is still near its start when the page is read.
        sent[-1].send(json.dumps({"type": "style", "style": {"animationMs": 20000}}))
        sent[-1].send(json.dumps({"type": "subtitle", "text": "你好", "source": "matched"}))
        plate = page.locator("#plate")
        expect(plate).to_have_text("你好")
        plate.evaluate("el => el.getAnimations().forEach((fade) => fade.finish())")
        expect(plate).to_have_css("opacity", "1")
        sent[-1].send(json.dumps({"type": "subtitle", "text": "", "source": "matched"}))
        expect(plate).to_have_class("plate is-empty")
        assert plate.evaluate("el => getComputedStyle(el).opacity") == "0"


def test_the_strip_shows_only_lines_with_something_to_read(search_server):
    sent = []
    with _studio(search_server, 900, 500) as page:
        page.route_web_socket("**/ws/app*", sent.append)
        page.goto(urljoin(page.url, f"/overlay?token={TEST_TOKEN}"))
        plate = page.locator("#plate")
        for blank in [" ", "\u200b", "\ufeff\n\u200e", "\u3164", "\u2800", "-", "……", "？！"]:
            for text, name in [("好", "plate"), (blank, "plate is-empty")]:
                sent[-1].send(json.dumps({"type": "subtitle", "text": text, "source": "matched"}))
                expect(plate, repr(blank)).to_have_class(name)
        for text in ["7", "♪", "ดี", "- 走吧\n- ……"]:
            sent[-1].send(json.dumps({"type": "subtitle", "text": text, "source": "matched"}))
            expect(page.locator("#line")).to_have_text(text)
            expect(plate).to_have_class("plate")


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ((1180, 600), (1270, 660)),
        ((1180, 4), (1270, 60)),
        ((20, 600), (400, 660)),
        ((1200, 2), (1278, 718)),
    ],
    ids=["right edge", "top right corner", "left", "full height"],
)
def test_selector_buttons_stay_on_screen(search_server, start, end):
    with _studio(search_server, 1280, 720) as page:
        page.add_init_script(
            """window.__TAURI__ = {
              core: { invoke: async () => null },
              event: { listen: async () => () => {} },
            };"""
        )
        page.goto(urljoin(page.url, "/static/selector.html"))
        page.mouse.move(*start)
        page.mouse.down()
        page.mouse.move(*end, steps=3)
        page.mouse.up()
        toolbar = page.locator("#selector-toolbar").bounding_box()
        assert toolbar["x"] >= 0 and toolbar["x"] + toolbar["width"] <= 1280
        assert toolbar["y"] >= 0 and toolbar["y"] + toolbar["height"] <= 720
        assert toolbar["height"] < 80, "the buttons wrapped"
        box = page.locator("#selection-box").bounding_box()
        if box["height"] < 600:
            above = toolbar["y"] + toolbar["height"] <= box["y"]
            assert above or toolbar["y"] >= box["y"] + box["height"]
        page.get_by_role("button", name="Confirm").click(trial=True)


def test_an_update_started_in_settings_keeps_its_progress_and_can_be_retried(search_server):
    update = {
        "enabled": True,
        "currentVersion": "0.4.3",
        "availableVersion": "0.5.0",
        "storeUpdateAvailable": False,
        "portableUpdateVersion": None,
        "reason": None,
    }
    shell = """
      window.__TAURI__ = {
        core: { invoke: (command, args) => {
          if (command === "check_app_update") return Promise.resolve(args.automatic ? null : UPDATE);
          if (command !== "install_app_update") return Promise.resolve(null);
          return new Promise((_, reject) => { window.failInstall = reject; });
        } },
        event: { listen: async (event, handler) => {
          if (event === "update-progress") window.progress = (payload) => handler({ payload });
          return () => {};
        } },
      };
    """.replace("UPDATE", json.dumps(update))
    with _studio(search_server, 1180, 760) as page:
        page.add_init_script(shell)
        page.goto(urljoin(page.url, f"/?token={TEST_TOKEN}"))
        page.get_by_role("button", name="Open settings", exact=True).click()
        settings = page.get_by_role("dialog", name="Settings", exact=True)
        settings.get_by_role("button", name="Updates", exact=True).click()
        settings.get_by_role("button", name="Check for updates", exact=True).click()
        settings.get_by_role("button", name="Install update", exact=True).click()
        page.wait_for_function("!!window.failInstall")
        page.evaluate("window.progress(43)")
        bar = settings.get_by_role("progressbar", name="Downloading", exact=True)
        expect(bar).to_have_attribute("value", "43")
        expect(settings.get_by_role("button", name="Install update", exact=True)).to_have_count(0)

        settings.get_by_role("button", name="Close settings").first.click()
        prompt = page.get_by_role("complementary", name="App update", exact=True)
        expect(prompt.get_by_text("43%", exact=True)).to_be_visible()
        page.evaluate("window.progress(100)")
        expect(prompt.get_by_role("progressbar", name="Installing…", exact=True)).to_be_visible()

        page.evaluate("window.failInstall('Could not download the update.')")
        expect(prompt.get_by_text("Could not download the update.")).to_be_visible()
        prompt.get_by_role("button", name="Install update", exact=True).click()
        expect(prompt.get_by_role("progressbar")).to_be_visible()
        expect(prompt.get_by_text("Could not download the update.")).to_have_count(0)


INTERFACE_SIZES = ["compact", "default", "comfortable", "large"]


@pytest.mark.parametrize("size", INTERFACE_SIZES)
@pytest.mark.parametrize(
    "locale,open_palette,translate,start",
    [
        ("zh-CN", "打开命令面板", "翻译屏幕上的字幕", "开始识别并同步"),
        ("en-US", "Open command palette", "Translate on-screen subtitles", "Start OCR and sync"),
    ],
    ids=["zh-CN", "en-US"],
)
def test_home_buttons_are_reachable_in_a_short_window(
    search_server, size, locale, open_palette, translate, start
):
    def click_visible_button(name):
        button = page.get_by_role("button", name=name)
        button.scroll_into_view_if_needed()
        box = button.bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= page.viewport_size["height"], (
            name,
            box,
        )
        assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
        button.click()

    search_server.controller.config.capture_region = [0, 0, 0, 0]
    search_server.controller.config.subdl_api_key = ""
    with _studio(search_server, 1024, 600, locale) as page:
        page.evaluate("size => localStorage.setItem('meocosub2.fontScale', size)", size)
        page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
        click_visible_button(open_palette)
        click_visible_button(translate)
        expect(page.get_by_role("button", name=start)).to_be_enabled()
        page.set_viewport_size({"width": 1024, "height": 220})
        page.evaluate("window.__TAURI__ = {core: {invoke: cmd => { window.command = cmd }}}")
        click_visible_button(start)
        assert page.evaluate("window.command") == "open_area_selector"


@pytest.mark.parametrize("size", INTERFACE_SIZES)
@pytest.mark.parametrize(
    "width,height", [(1024, 495), (1024, 300), (512, 495), (512, 300)], ids=str
)
def test_settings_are_reachable_in_a_short_window(search_server, size, width, height):
    def reach(locator, over):
        """Click what a mouse wheel can bring into view; clicking alone would scroll by itself."""
        box = dialog.bounding_box()
        page.mouse.move(box["x"] + over, box["y"] + box["height"] / 2)
        page.mouse.wheel(0, -4000)
        for _ in range(80):
            page.wait_for_timeout(30)
            if locator.evaluate(
                """element => {
                    const box = element.getBoundingClientRect();
                    const middle = [box.x + box.width / 2, box.y + box.height / 2];
                    return element.contains(document.elementFromPoint(...middle));
                }"""
            ):
                locator.click()
                return
            page.mouse.wheel(0, 40)
        raise AssertionError(f"{locator} is out of reach")

    with _studio(search_server, width, height) as page:
        page.evaluate("size => localStorage.setItem('meocosub2.fontScale', size)", size)
        page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        page.wait_for_timeout(400)
        pages = dialog.locator(".settings-tab")
        for index in range(pages.count()):
            reach(pages.nth(index), 60)
            expect(pages.nth(index)).to_have_attribute("aria-current", "true")
        reach(dialog.locator("summary"), width / 2)
        reach(dialog.locator("label").last, width / 2)
        save = dialog.get_by_role("button", name="Save changes", exact=True)
        expect(save).to_be_enabled()
        reach(save, width / 2)
        expect(save).to_be_disabled()


@pytest.mark.parametrize("size", INTERFACE_SIZES)
@pytest.mark.parametrize("width", [1024, 1440])
def test_the_studio_fits_its_window_at_every_interface_size(search_server, size, width):
    def inside(locator):
        box = locator.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        assert box["y"] >= 0 and box["y"] + box["height"] <= 768
        return box

    with _studio(search_server, width, 768) as page:
        page.evaluate("size => localStorage.setItem('meocosub2.fontScale', size)", size)
        page.goto(f"{page.url.split('?')[0]}?token={TEST_TOKEN}")
        source = page.get_by_role("button", name="Source language: EN", exact=True)
        source.click()
        menu = inside(page.locator(".language-menu:popover-open"))
        button = source.bounding_box()
        assert abs(menu["x"] + menu["width"] - button["x"] - button["width"]) <= 2
        assert 0 <= menu["y"] - button["y"] - button["height"] <= 10
        page.keyboard.press("Escape")

        inside(page.get_by_role("button", name="Open settings", exact=True))
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="General", exact=True).click()
        page.wait_for_timeout(400)
        inside(dialog)
        inside(dialog.get_by_role("button", name="Large", exact=True))
        dialog.get_by_role("button", name="Default", exact=True).click()
        page.wait_for_timeout(100)
        inside(dialog)
