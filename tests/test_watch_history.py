"""What the studio remembers of the titles a viewer started."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from meocosub2 import engine
from meocosub2.capture import OcrResolution
from meocosub2.config import AppConfig
from meocosub2.overlay.server import OverlayServer
from meocosub2.overlay.watch_history import KEPT_TITLES, WatchHistory, next_episode
from meocosub2.subtitle_sources.subdl import SubdlProvider
from meocosub2.subtitle_sources.types import (
    ProviderSearchCatalog,
    ProviderSubtitleMatch,
    ProviderSubtitleResult,
)
from tests.conftest import TEST_TOKEN, studio_client


def _work(title="Harbor", seasons=None, **changes):
    listing = [
        {
            "seasonNumber": number,
            "episodes": [{"episode": ep, "matchId": f"{title}:{number}:{ep}"} for ep in episodes],
        }
        for number, episodes in (seasons or {}).items()
    ]
    return {
        "id": f"work:{title}",
        "title": title,
        "mediaType": "series" if seasons else "movie",
        "year": 2021,
        "imdbId": None,
        "tmdbId": None,
        "posterUrl": None,
        "primaryMatchId": None if seasons else f"film:{title}",
        "seasons": listing,
        **changes,
    }


def _state(work, match_id, query="harbor", source="source", target=None):
    return {
        "title": query,
        "search_works": [work],
        "prepared_session": {
            "feature_id": match_id,
            "source_file_id": source,
            "target_file_id": target,
        },
    }


@pytest.mark.parametrize(
    "seasons, watched, following",
    [
        ({1: [1, 2, 3]}, (1, 1), (1, 2)),
        # Without TMDb, episode 2 is missing because it has no subtitles.
        ({1: [1, 3]}, (1, 1), (1, 2)),
        ({1: [1, 2], 2: [1, 2]}, (1, 2), (2, 1)),
        ({1: [1, 2], 3: [1]}, (1, 2), (3, 1)),
        # Numbering that runs on across seasons.
        ({1: [1, 2], 2: [3, 4]}, (1, 2), (2, 3)),
        ({1: [1, 2]}, (1, 2), None),
        # Episode 2 is missing from this list, so episode 3 may not be the finale.
        ({1: [1, 3], 2: [1]}, (1, 3), None),
        # The first episodes are missing, so later ones can be missing too.
        ({1: [5], 2: [1]}, (1, 5), None),
        ({1: [4, 5], 2: [1]}, (1, 5), None),
        ({1: [1, 2], 2: [4, 5], 3: [6]}, (2, 5), None),
        # Specials and season packs say nothing about where a season starts.
        ({0: [1, 2, 3], 1: [4], 2: [1]}, (1, 4), None),
        ({1: [None], 2: [1, 2], 3: [1]}, (2, 2), (3, 1)),
        ({1: [1, 2], 2: [3, 4], 3: [5]}, (2, 4), (3, 5)),
        # A season in two halves after a longer one.
        ({1: [1, 2, 3], 2: [1], 3: [2], 4: [1]}, (3, 2), (4, 1)),
        ({0: [1, 2], 1: [1]}, (0, 2), None),
        ({1: [None], 2: [1]}, (1, None), None),
        ({}, (None, None), None),
    ],
)
def test_next_episode_follows_the_listing(seasons, watched, following):
    result = next_episode(_work(seasons=seasons), *watched)
    assert (result and (result.season, result.episode)) == following


def test_a_title_moves_to_the_front_and_keeps_only_its_last_episode(tmp_path):
    history = WatchHistory(tmp_path / "config.toml")
    harbor = _work(seasons={1: [1, 2, 3]})
    history.record(_state(harbor, "Harbor:1:1"))
    history.record(_state(_work("Lanterns"), "film:Lanterns"))
    history.record(_state(harbor, "Harbor:1:2", target="__source__"))

    first, second = WatchHistory(tmp_path / "config.toml").titles([])
    assert (first.title, first.season, first.episode, first.next.episode) == ("Harbor", 1, 2, 3)
    assert (first.sourceResultId, first.targetResultId) == ("source", "__source__")
    assert (second.title, second.season, second.next) == ("Lanterns", None, None)


def test_titles_with_one_name_stay_apart(tmp_path):
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work("Kingdom", {1: [1]}, tmdbId="1"), "Kingdom:1:1"))
    history.record(_state(_work("Kingdom", {1: [1]}, tmdbId="2"), "Kingdom:1:1"))
    history.record(_state(_work("Dune", year=1984), "film:Dune"))
    history.record(_state(_work("Dune", year=2021), "film:Dune"))
    assert [(t.title, t.year, t.tmdbId) for t in history.titles([])] == [
        ("Dune", 2021, None),
        ("Dune", 1984, None),
        ("Kingdom", 2021, "2"),
        ("Kingdom", 2021, "1"),
    ]


def test_open_results_place_a_title_and_know_newer_episodes(tmp_path):
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work(seasons={1: [1, 2]}), "Harbor:1:2"))
    assert history.titles([_work("Lanterns")])[0].workId is None

    placed = history.titles([_work(seasons={1: [1, 2, 3]})])[0]
    assert placed.workId == "work:Harbor"
    assert (placed.next.season, placed.next.episode) == (1, 3)


@pytest.mark.parametrize("theirs", ["tt0133093", "0133093", "133093"])
def test_an_imdb_id_is_the_same_however_a_source_writes_it(tmp_path, theirs):
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work("Lanterns", imdbId="133093"), "film:Lanterns"))
    film = _work("Lanterns", imdbId=theirs)
    assert history.titles([film])[0].workId == "work:Lanterns"
    assert history.titles([_work("Lanterns", imdbId="tt1330930")])[0].workId is None

    history.record(_state(film, "film:Lanterns"))
    assert len(history.titles([])) == 1


def test_only_a_chosen_title_is_remembered(tmp_path):
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work(seasons={1: [1]}), None))
    assert history.titles([]) == []


def test_a_film_that_got_another_match_id_is_remembered(tmp_path):
    """A film is prepared, then a slower source supplies its IMDb id."""
    film = _work("Lanterns", imdbId="tt0133093")
    state = _state(film, "film before its IMDb id", target="target")
    state["search_results"] = [
        {"resultId": "other", "matchId": "film:Harbor"},
        {"resultId": "source", "matchId": "film:Lanterns"},
    ]
    history = WatchHistory(tmp_path / "config.toml")
    history.record(state)
    [watched] = history.titles([film])
    assert (watched.title, watched.matchId) == ("Lanterns", "film:Lanterns")
    assert (watched.sourceResultId, watched.targetResultId) == ("source", "target")


def test_the_oldest_title_makes_room(tmp_path):
    history = WatchHistory(tmp_path / "config.toml")
    for number in range(KEPT_TITLES + 1):
        history.record(_state(_work(f"Film {number}"), f"film:Film {number}"))
    titles = [title.title for title in history.titles([])]
    assert len(titles) == KEPT_TITLES
    assert titles[0] == f"Film {KEPT_TITLES}"
    assert "Film 0" not in titles


@pytest.mark.parametrize("content", ["", "not json", '[{"title": "Harbor"}]'])
def test_a_damaged_file_starts_an_empty_history(tmp_path, content):
    (tmp_path / "watch-history.json").write_text(content, encoding="utf-8")
    history = WatchHistory(tmp_path / "config.toml")
    assert history.titles([]) == []
    history.record(_state(_work("Lanterns"), "film:Lanterns"))
    stored = json.loads((tmp_path / "watch-history.json").read_text(encoding="utf-8"))
    assert [title["title"] for title in stored] == ["Lanterns"]


def test_a_history_that_is_locked_for_a_moment_is_kept(tmp_path, monkeypatch):
    WatchHistory(tmp_path / "config.toml").record(_state(_work("Lanterns"), "film:Lanterns"))
    read, refusals = Path.read_bytes, [PermissionError()]

    def locked_once(path):
        if path.name == "watch-history.json" and refusals:
            raise refusals.pop()
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", locked_once)
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work("Harbor"), "film:Harbor"))
    assert not refusals
    stored = WatchHistory(tmp_path / "config.toml").titles([])
    assert [title.title for title in stored] == ["Harbor", "Lanterns"]


def test_history_survives_a_lock_longer_than_startup_retries(tmp_path):
    config = tmp_path / "config.toml"
    WatchHistory(config).record(_state(_work("Lanterns"), "film:Lanterns"))
    with patch.object(Path, "read_bytes", side_effect=PermissionError):
        history = WatchHistory(config)

    history.record(_state(_work("Harbor"), "film:Harbor"))
    reopened = WatchHistory(config)
    assert [t.title for t in reopened.titles([])] == ["Harbor", "Lanterns"]


def test_a_locked_history_keeps_new_titles_in_memory_until_it_can_merge_them(tmp_path):
    config = tmp_path / "config.toml"
    saved = WatchHistory(config)
    saved.record(_state(_work("Lanterns"), "film:Lanterns"))
    harbor = _work(seasons={1: [1, 2]})
    saved.record(_state(harbor, "Harbor:1:1"))
    path = tmp_path / "watch-history.json"
    original = path.read_bytes()

    with patch.object(Path, "read_bytes", side_effect=PermissionError):
        history = WatchHistory(config)
        history.record(_state(harbor, "Harbor:1:2"))
        assert [t.title for t in history.titles([])] == ["Harbor"]
    assert path.read_bytes() == original

    history.record(_state(_work("Dawn"), "film:Dawn"))
    assert [(t.title, t.episode) for t in WatchHistory(config).titles([])] == [
        ("Dawn", None),
        ("Harbor", 2),
        ("Lanterns", None),
    ]


def test_a_history_that_cannot_be_saved_does_not_stop_the_session(tmp_path, monkeypatch, caplog):
    def refuse(*_args):
        raise PermissionError

    monkeypatch.setattr("meocosub2.overlay.watch_history.replace_file", refuse)
    history = WatchHistory(tmp_path / "config.toml")
    history.record(_state(_work("Lanterns"), "film:Lanterns"))
    assert len(history.titles([])) == 1
    assert "Could not save the watch history (PermissionError)" in caplog.text
    assert "Lanterns" not in caplog.text


@pytest.fixture
def studio(tmp_path, monkeypatch):
    async def search(self, query, languages):
        """Two episodes are known from the search. Episode 2 has no subtitles anywhere."""
        episodes = [
            ProviderSubtitleMatch(
                f"ep-{n}",
                "subdl",
                "SubDL",
                f"Episode {n}",
                2021,
                None,
                None,
                "episode",
                season=1,
                episode=n,
                parent_title="Harbor",
            )
            for n in (1, 3)
        ]
        results = [
            ProviderSubtitleResult(
                f"{match.id}-en",
                match.id,
                "subdl",
                "SubDL",
                match.title,
                2021,
                None,
                "episode",
                "en",
                1,
                f"Harbor.S01E0{match.episode}.srt",
                season=1,
                episode=match.episode,
                parent_title="Harbor",
            )
            for match in episodes
        ]
        return ProviderSearchCatalog(matches=episodes, results=results)

    async def run_nothing(self, runtime, config):
        return None

    monkeypatch.setattr(SubdlProvider, "search_catalog", search)
    controller = "meocosub2.overlay.controller"
    monkeypatch.setattr(f"{controller}.engine.ensure_ready", AsyncMock())
    monkeypatch.setattr(f"{controller}.engine.status", lambda: engine.EngineStatus("ready", ""))
    monkeypatch.setattr(f"{controller}.prepare_session_translation", AsyncMock(return_value=""))
    monkeypatch.setattr(f"{controller}.restore_session_translation", AsyncMock(return_value=""))
    monkeypatch.setattr(
        f"{controller}.prepare_ocr", AsyncMock(return_value=OcrResolution("en-US", "en-US"))
    )
    monkeypatch.setattr(f"{controller}.GuiController._run_sync_loop", run_nothing)
    config = AppConfig(
        subdl_api_key="key", opensubtitles_enabled=False, capture_region=[0, 0, 9, 9]
    )
    server = OverlayServer(config, tmp_path / "config.toml", access_token=TEST_TOKEN)
    with studio_client(server) as client:
        yield client


def test_an_episode_without_subtitles_can_be_watched_and_remembered(studio):
    work = studio.post("/api/search", json={"title": "harbour"}).json()["works"][0]
    found = studio.post(
        "/api/search/episode",
        json={"workId": work["id"], "title": work["title"], "season": 1, "episode": 2},
    ).json()
    assert found["hydrated"] is False
    listed = found["works"][0]["seasons"][0]["episodes"]
    assert [(ep["episode"], ep["subtitlesCount"]) for ep in listed] == [(1, 1), (2, 0), (3, 1)]
    assert listed[1]["matchId"] == found["matchId"]

    prepared = studio.post(
        "/api/session/prepare", json={"mode": "ocr_fallback", "matchId": found["matchId"]}
    )
    assert prepared.json()["session"]["title"] == "Harbor S01E02 (2021)"
    assert studio.get("/api/watch-history").json() == []
    assert studio.post("/api/session/start", json={}).status_code == 200

    [watched] = studio.get("/api/watch-history").json()
    assert (watched["query"], watched["season"], watched["episode"]) == ("harbour", 1, 2)
    assert watched["next"] == {"season": 1, "episode": 3}
    assert watched["workId"] == work["id"]
    assert watched["matchId"] == found["matchId"]

    assert studio.delete(f"/api/watch-history/{watched['id']}").json() == []
    assert studio.get("/api/watch-history").json() == []
