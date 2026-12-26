"""A question that a subtitle source just answered is not asked again."""

from dataclasses import replace

import pytest

from meocosub2.config import AppConfig
from meocosub2.models import SearchRequest
from meocosub2.overlay.controller import GuiController
from meocosub2.subtitle_sources import ProviderSearchCatalog, recent_searches
from tests.test_subtitle_sources import _catalog_with_one_result


class CountingProvider:
    provider_code, provider_label = "subdl", "SubDL"

    def __init__(self) -> None:
        self.answer = _catalog_with_one_result("subdl", "SubDL")
        self.asked: list[tuple[str, str]] = []

    async def search_catalog(self, query: str, languages: str) -> ProviderSearchCatalog:
        self.asked.append((query, languages))
        return self.answer


@pytest.fixture
def studio(tmp_path):
    async def emit(*_args) -> None:
        return None

    config = AppConfig(source_language="en", target_language="zh")
    controller = GuiController(config, emit, config_path=tmp_path / "config.toml")
    source = CountingProvider()
    controller._aggregator.providers = (source,)
    return controller, source


async def search(controller) -> list[str]:
    config = controller.config
    found = await controller.search(
        SearchRequest("Rick and Morty", config.source_language, config.target_language)
    )
    return [item["resultId"] for item in found["results"]]


async def open_episode(controller, episode: int = 8) -> bool:
    work = controller._state.search_works[0]
    found = await controller.hydrate_episode(
        work_id=work["id"], title=work["title"], season=4, episode=episode
    )
    return found["hydrated"]


async def test_the_same_episode_opens_again_without_asking_the_sources(studio):
    controller, source = studio
    first = await search(controller)
    assert await open_episode(controller)
    asked = list(source.asked)
    assert [query for query, _ in asked] == ["Rick and Morty", "Rick and Morty S04E08"]

    # Both Chinese scripts are always searched together.
    await controller.save_config_payload({"languages": {"source": "en", "target": "zht"}})
    assert await search(controller) == first
    assert await open_episode(controller)
    assert source.asked == asked

    await controller.save_config_payload({"languages": {"source": "en", "target": "ja"}})
    await search(controller)
    assert source.asked[len(asked) :] == [("Rick and Morty", "en,ja")]


async def test_an_episode_without_files_is_looked_up_again(studio):
    controller, source = studio
    await search(controller)
    for _ in range(2):
        assert not await open_episode(controller, episode=9)
    assert [query for query, _ in source.asked[1:]] == ["Rick and Morty S04E09"] * 2


@pytest.mark.parametrize("change", [{"results": []}, {"warnings": ["One page failed."]}])
async def test_an_incomplete_answer_is_not_kept(studio, change):
    controller, source = studio
    source.answer = replace(source.answer, **change)
    await search(controller)
    await search(controller)
    assert len(source.asked) == 2


async def test_an_old_answer_is_not_used(studio, monkeypatch):
    controller, source = studio
    await search(controller)
    monkeypatch.setattr(recent_searches, "KEEP_S", 0)
    await search(controller)
    assert len(source.asked) == 2


async def test_only_other_source_settings_start_over(studio):
    controller, _ = studio
    before = controller._aggregator
    await controller.save_config_payload({"overlay": {"fontSize": 44}})
    assert controller._aggregator is before
    await controller.save_config_payload({"subtitleSources": {"subdl": {"apiKey": "other"}}})
    assert controller._aggregator is not before
