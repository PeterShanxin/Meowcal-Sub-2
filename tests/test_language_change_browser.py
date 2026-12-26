"""Changing a language in the studio keeps the title that is picked."""

import re

import pytest
from playwright.sync_api import expect

from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import ProviderSearchCatalog
from tests.test_studio_browser import (  # noqa: F401
    _match,
    _result,
    _search,
    _studio,
    no_engine,
    search_server,
)

FILES = {
    "en": "Paper.Lanterns.2021.en.srt",
    "zh": "Paper.Lanterns.2021.zh.srt",
    "fr": "Paper.Lanterns.2021.fr.srt",
}


@pytest.fixture
def searches(monkeypatch):
    """A film with one file in each language that is asked for."""
    asked: list[tuple[str, str]] = []

    async def catalog(self, query, languages):
        asked.append((query, languages))
        film = _match("film", "Paper Lanterns", "movie")
        other = _match("other", "Paper Moon", "movie")
        codes = [code for code in FILES if code in languages.split(",")]
        return ProviderSearchCatalog(
            matches=[film, other],
            results=[
                *(_result(film, FILES[code], code) for code in codes),
                *(_result(other, f"Paper.Moon.{code}.srt", code) for code in codes),
            ],
        )

    monkeypatch.setattr(SubdlProvider, "search_catalog", catalog)
    return asked


def _choose(page, side, language):
    page.locator(f"button.language-trigger.{side}").click()
    menu = page.locator(".language-menu:popover-open")
    menu.get_by_role("searchbox").fill(language)
    menu.get_by_role("button", name=re.compile(f"^{language} ")).click()


def _picked(page, step):
    return page.get_by_role("button", name=re.compile(f"✓ ?{step}"))


def _prepare(page):
    _search(page, "Paper")
    page.get_by_text("Paper Lanterns").click()
    page.get_by_text(FILES["en"]).click()
    page.get_by_text(FILES["zh"]).click()
    expect(page.get_by_role("button", name=re.compile("Start OCR and sync"))).to_be_enabled()


def test_another_target_language_keeps_the_title_and_the_source_file(search_server, searches):  # noqa: F811
    with _studio(search_server, 1280, 900) as page:
        _prepare(page)
        searches.clear()
        _choose(page, "target", "French")

        expect(_picked(page, "Target")).to_contain_text(FILES["fr"])
        expect(_picked(page, "Source")).to_contain_text(FILES["en"])
        expect(page.get_by_role("button", name=re.compile("Start OCR and sync"))).to_be_enabled()
        expect(page.locator(".palette-result").filter(has_text=FILES["fr"])).to_be_visible()
        prepared = search_server.controller._state.prepared_session
        assert (prepared.source_file_name, prepared.target_file_name) == (FILES["en"], FILES["fr"])
        assert (prepared.source_language, prepared.target_language) == ("en", "fr")
        # One lookup for this film, not the title search again.
        assert searches == [("Paper Lanterns 2021", "en,fr")]


def test_reversing_the_languages_reverses_the_files_without_a_search(search_server, searches):  # noqa: F811
    with _studio(search_server, 1280, 900) as page:
        _prepare(page)
        searches.clear()
        _choose(page, "source", "Simplified Chinese")

        expect(_picked(page, "Source")).to_contain_text(FILES["zh"])
        expect(_picked(page, "Target")).to_contain_text(FILES["en"])
        expect(page.get_by_role("button", name=re.compile("Start OCR and sync"))).to_be_enabled()
        assert searches == []


def test_the_open_step_lists_the_files_in_the_new_language(search_server, searches):  # noqa: F811
    with _studio(search_server, 1280, 900) as page:
        _search(page, "Paper")
        page.get_by_text("Paper Lanterns").click()
        _choose(page, "source", "French")
        expect(page.get_by_text(FILES["fr"])).to_be_visible()
        expect(page.get_by_text(FILES["en"])).to_have_count(0)

        # Another film from the same list was found with its files in the old languages.
        page.get_by_role("button", name=re.compile("^Titles")).click()
        page.get_by_text("Paper Moon").click()
        expect(page.get_by_text("Paper.Moon.fr.srt")).to_be_visible()


def test_a_language_saved_in_settings_keeps_the_title(search_server, searches):  # noqa: F811
    with _studio(search_server, 1280, 900) as page:
        _prepare(page)
        page.get_by_role("button", name="Open settings", exact=True).click()
        dialog = page.get_by_role("dialog", name="Settings", exact=True)
        dialog.get_by_role("button", name="Translation", exact=True).click()
        dialog.locator(".language-trigger.target").click()
        menu = page.locator(".language-menu:popover-open")
        menu.get_by_role("searchbox").fill("French")
        menu.get_by_role("button", name=re.compile("^French ")).click()
        dialog.get_by_role("button", name="Save changes", exact=True).click()
        expect(dialog.get_by_text("Settings saved.")).to_be_visible()
        dialog.get_by_role("button", name="Close settings", exact=True).click()
        expect(_picked(page, "Source")).to_contain_text(FILES["en"])
        expect(_picked(page, "Target")).to_contain_text(FILES["fr"])


def test_on_screen_translation_without_a_title_follows_the_language(search_server):  # noqa: F811
    with _studio(search_server, 1280, 900) as page:
        _search(page, "nothing")
        page.get_by_role("button", name="Translate on-screen subtitles").click()
        start = page.get_by_role("button", name=re.compile("Start OCR and sync"))
        expect(start).to_be_enabled()
        _choose(page, "target", "French")
        expect(page.get_by_role("button", name="Target language: fr", exact=True)).to_be_visible()
        expect(start).to_be_enabled()
        assert search_server.controller._state.prepared_session.target_language == "fr"
        assert search_server.controller._prepared_runtime is not None
