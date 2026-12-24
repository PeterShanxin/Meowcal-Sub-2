"""Every way a subtitle site can fail a viewer, and the sentence each one gets.

The three providers run unchanged against stand-ins that answer like the sites do.
"""

import asyncio
import io
import json
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from meocosub2 import engine
from meocosub2.config import AppConfig, load_config
from meocosub2.errors import OpenSubtitlesError
from meocosub2.opensubtitles.client import OpenSubtitlesClient
from meocosub2.overlay import source_setup
from meocosub2.overlay.server import OverlayServer
from meocosub2.subtitle_sources import SubtitleSearchAggregator, assrt, subdl
from meocosub2.subtitle_sources.aggregator import provider_availability
from meocosub2.subtitle_sources.failures import (
    DamagedFileError,
    SiteAnswerError,
    SourceFailure,
    SourcesFailedError,
    check_downloaded_file,
    explain,
    recent_failures,
)
from meocosub2.subtitle_sources.site_keys import SITE_LABELS, check_key, saved_key
from tests.conftest import TEST_TOKEN, studio_client
from tests.subtitle_sites import BLOCK_PAGE, FAILURES, HOSTS, KEYS, TITLE, SubtitleSites, _subdl

I18N = Path(__file__).resolve().parents[1] / "src/meocosub2/overlay/ui/src/i18n"

# None is a search or a download that goes on as if nothing had happened.
SEARCH = {
    "offline": "offline",
    "timeout": "timeout",
    "slow": None,
    "401": "key",
    "403": "key",
    "404": "outage",
    "406": "limit",
    "429": "busy",
    "500": "outage",
    "empty": None,
    "html": "blocked",
    "incomplete": "unreadable",
    "damaged": None,
}
DOWNLOAD = SEARCH | {
    "404": "missing",
    "empty": "unreadable",
    "incomplete": "missing",
    "damaged": "damaged",
}
# SubDL's file host never sees a key, and hands out archives rather than an answer to read.
SUBDL_DOWNLOAD = DOWNLOAD | {
    "401": "missing",
    "403": "missing",
    "empty": "damaged",
    "incomplete": "damaged",
}


@pytest.fixture(autouse=True)
def first_run(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    provider_availability.reset()
    recent_failures.clear()
    yield
    provider_availability.reset()
    recent_failures.clear()


@pytest.fixture
def sites(monkeypatch):
    # The client waits before it asks again. Nothing else here may skip its waits.
    impatient = SimpleNamespace(**vars(asyncio) | {"sleep": AsyncMock()})
    monkeypatch.setattr("meocosub2.opensubtitles.client.asyncio", impatient)
    return SubtitleSites(slow_s=0).install(monkeypatch)


def _config(*sites):
    return AppConfig(
        opensubtitles_api_key=KEYS["opensubtitles"] if "opensubtitles" in sites else "",
        subdl_api_key=KEYS["subdl"] if "subdl" in sites else "",
        assrt_token=KEYS["assrt"] if "assrt" in sites else "",
        assrt_enabled=True,
    )


def _answered(payload, status=200):
    request = httpx.Request("GET", "https://site.example")
    return httpx.Response(status, json=payload, request=request)


def _assert_no_key_was_written(tmp_path):
    log = tmp_path / "meowcal-sub-2.events.jsonl"
    written = log.read_text(encoding="utf-8")
    assert not [key for key in KEYS.values() if key in written]


def _assert_plain_sentence(failure):
    """What the viewer reads names the site and a next step, and no code or jargon."""
    text = str(failure)
    assert SITE_LABELS[failure.site] in text
    assert re.search(r"\b(try|pick|copy|check|add|resets)\b", text, re.IGNORECASE)
    assert not re.search(r"HTTP|\d{3}|[{}\[\]<>]|Error|JSON|API|token|https?:", text)
    assert failure.detail


@pytest.mark.parametrize("site", KEYS)
@pytest.mark.parametrize("failure", FAILURES)
async def test_a_failed_search_says_whose_problem_it_is(sites, tmp_path, site, failure):
    sites.search[site] = failure
    aggregator = SubtitleSearchAggregator(_config(site))
    if SEARCH[failure] is None:
        catalog = await aggregator.search_catalog(TITLE, "en,zh")
        assert catalog.warnings == []
        assert bool(catalog.results) == (failure != "empty")
    else:
        with pytest.raises(SourcesFailedError) as raised:
            await aggregator.search_catalog(TITLE, "en,zh")
        (reported,) = raised.value.failures
        assert reported.kind == SEARCH[failure]
        assert recent_failures == {site: reported}
        _assert_plain_sentence(reported)
        assert str(raised.value) == str(reported)
    _assert_no_key_was_written(tmp_path)


@pytest.mark.parametrize("site", KEYS)
@pytest.mark.parametrize("failure", FAILURES)
async def test_a_failed_download_says_whether_to_wait_or_pick_another(
    sites, tmp_path, site, failure
):
    sites.file[site] = failure
    aggregator = SubtitleSearchAggregator(_config(site))
    result = (await aggregator.search_catalog(TITLE, "en,zh")).results[0]
    expected = (SUBDL_DOWNLOAD if site == "subdl" else DOWNLOAD)[failure]
    if expected is None:
        assert "-->" in (await aggregator.download(result)).read_text(encoding="utf-8")
    else:
        with pytest.raises(SourceFailure) as raised:
            await aggregator.download(result)
        assert raised.value.kind == expected
        _assert_plain_sentence(raised.value)
        # What failed must not come back from the cache once the site has recovered.
        sites.file.clear()
        assert "-->" in (await aggregator.download(result)).read_text(encoding="utf-8")
    _assert_no_key_was_written(tmp_path)


@pytest.mark.parametrize("failure", [name for name, kind in SEARCH.items() if kind])
async def test_one_failing_site_does_not_hide_what_the_others_found(sites, failure):
    sites.search["opensubtitles"] = failure
    catalog = await SubtitleSearchAggregator(_config(*KEYS)).search_catalog(TITLE, "en,zh")
    assert {result.provider for result in catalog.results} == {"subdl", "assrt"}
    assert catalog.warnings == [str(recent_failures["opensubtitles"])]


async def test_a_site_without_a_key_is_neither_asked_nor_mentioned(sites):
    catalog = await SubtitleSearchAggregator(_config("subdl")).search_catalog(TITLE, "en,zh")
    assert catalog.warnings == []
    assert {request.url.host for request in sites.requests} == {"api.subdl.com"}


async def test_searching_again_asks_a_site_that_could_not_be_reached(sites):
    sites.search["subdl"] = "offline"
    aggregator = SubtitleSearchAggregator(_config("subdl"))
    for _ in range(3):
        with pytest.raises(SourcesFailedError):
            await aggregator.search_catalog(TITLE, "en,zh")
    sites.search.clear()
    catalog = await aggregator.search_catalog(TITLE, "en,zh", on_provider_update=AsyncMock())
    assert catalog.results
    assert recent_failures == {}


async def test_a_download_that_never_ends_is_given_up(sites, monkeypatch):
    aggregator = SubtitleSearchAggregator(_config("subdl"))
    result = (await aggregator.search_catalog(TITLE, "en,zh")).results[0]
    monkeypatch.setattr("meocosub2.subtitle_sources.aggregator.PROVIDER_DOWNLOAD_DEADLINE_S", 0.01)
    sites.file["subdl"] = "slow"
    sites.slow_s = 5
    with pytest.raises(SourceFailure) as raised:
        await aggregator.download(result)
    assert raised.value.kind == "timeout"


@pytest.mark.parametrize("site", KEYS)
@pytest.mark.parametrize("failure", FAILURES)
async def test_checking_a_key_uses_up_no_download(sites, tmp_path, site, failure):
    assert await check_key(site, KEYS[site]) is None
    sites.search[site] = failure
    result = await check_key(site, KEYS[site])
    # Two sites say outright that the key is fine, which is all a check needs.
    accepted = failure == "incomplete" and site != "opensubtitles"
    assert (result and result.kind) == (None if accepted else SEARCH[failure])
    assert sites.downloads == 0
    _assert_no_key_was_written(tmp_path)


@pytest.mark.parametrize("site", KEYS)
async def test_a_wrong_key_is_told_apart(sites, tmp_path, site):
    failure = await check_key(site, "mistyped-key")
    assert failure.kind == "key"
    assert "mistyped-key" not in str(failure) + failure.detail
    log = tmp_path / "meowcal-sub-2.events.jsonl"
    assert "mistyped-key" not in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("site", KEYS)
async def test_a_filter_that_refuses_with_a_page_is_not_a_wrong_key(sites, monkeypatch, site):
    monkeypatch.setattr(
        "tests.subtitle_sites._failure", lambda *_: httpx.Response(403, html=BLOCK_PAGE)
    )
    sites.search[site] = "403"
    assert (await check_key(site, KEYS[site])).kind == "blocked"
    with pytest.raises(SourcesFailedError) as raised:
        await SubtitleSearchAggregator(_config(site)).search_catalog(TITLE, "en,zh")
    assert raised.value.failures[0].kind == "blocked"


@pytest.mark.parametrize("site", KEYS)
@pytest.mark.parametrize("answer_body", [{"json": {"error": "expired"}}, {"html": BLOCK_PAGE}])
async def test_a_refused_file_link_is_not_a_wrong_key(sites, monkeypatch, site, answer_body):
    aggregator = SubtitleSearchAggregator(_config(site))
    result = (await aggregator.search_catalog(TITLE, "en,zh")).results[0]
    answer = SubtitleSites.answer

    async def refuse_files(self, request):
        if HOSTS[request.url.host][1] == "file":
            return httpx.Response(403, **answer_body)
        return await answer(self, request)

    monkeypatch.setattr(SubtitleSites, "answer", refuse_files)
    with pytest.raises(SourceFailure) as raised:
        await aggregator.download(result)
    assert raised.value.kind == "missing"


async def test_an_archive_without_a_subtitle_is_not_blamed_on_the_link(sites, monkeypatch):
    aggregator = SubtitleSearchAggregator(_config("subdl"))
    result = (await aggregator.search_catalog(TITLE, "en,zh")).results[0]
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("readme.nfo", "nothing here")
    monkeypatch.setattr("tests.subtitle_sites._archive", lambda _: content.getvalue())
    with pytest.raises(SourceFailure) as raised:
        await aggregator.download(result)
    assert raised.value.kind == "damaged"


async def test_a_title_subdl_did_not_look_up_is_mentioned_beside_the_others(sites, monkeypatch):
    def two_titles(request):
        if request.url.params.get("sd_id") == "sd502":
            return httpx.Response(429, json={"status": False, "error": "Too many requests"})
        answer = _subdl(request)
        payload = answer.json()
        if request.url.params.get("film_name"):
            payload["results"].append({"sd_id": "sd502", "type": "movie", "name": "Paper Lantern"})
        return httpx.Response(200, json=payload)

    monkeypatch.setattr("tests.subtitle_sites._subdl", two_titles)
    catalog = await SubtitleSearchAggregator(_config("subdl")).search_catalog(TITLE, "en,zh")
    assert catalog.results
    assert catalog.warnings == [str(recent_failures["subdl"])]
    assert recent_failures["subdl"].kind == "busy"


async def test_a_full_disk_is_not_blamed_on_the_site(sites, monkeypatch):
    aggregator = SubtitleSearchAggregator(_config("assrt"))
    result = (await aggregator.search_catalog(TITLE, "en,zh")).results[0]

    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    with pytest.raises(SourceFailure) as raised:
        await aggregator.download(result)
    assert raised.value.kind == "disk"


@pytest.mark.parametrize("pasted", ["密钥 abc", "abc\u200b", "abc\ndef"])
async def test_text_that_cannot_be_a_key_is_called_a_wrong_key(sites, pasted):
    assert (await check_key("opensubtitles", pasted)).kind == "key"


@pytest.mark.parametrize(
    ("key", "quoted"),
    [
        ("secret-key", "b'secret-key\\n'"),
        ("se\ncret", "b'se\\ncret'"),
        ("se/cret+", "se%2Fcret%2B"),
    ],
)
def test_an_error_that_quotes_the_key_is_shown_without_it(key, quoted):
    error = httpx.LocalProtocolError(f"Illegal header value {quoted}")
    failure = explain("opensubtitles", "OpenSubtitles", error, key)
    assert failure.kind == "key"
    assert "[redacted]" in failure.detail
    assert "cret" not in failure.detail


def test_a_malformed_request_is_refused_without_repeating_the_key(tmp_path):
    server = OverlayServer(_config(), tmp_path / "config.toml", access_token=TEST_TOKEN)
    with studio_client(server) as client:
        for body in ({"site": "subdl", "key": "secret" * 100}, {"key": "secret"}):
            refused = client.post("/api/sources/check", json=body)
            assert refused.status_code == 422
            assert "secret" not in refused.text


def test_a_key_is_read_without_the_space_around_it(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[subtitle_sources.opensubtitles]\napi_key = " a "\n[subtitle_sources.subdl]\napi_key = " b "\n[subtitle_sources.assrt]\ntoken = " c "\n',
        encoding="utf-8",
    )
    config = load_config(path)
    assert [saved_key(config, site) for site in KEYS] == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("status", "error", "kind"),
    [
        (200, "Daily limit reached", "limit"),
        (403, "Daily download limit reached", "limit"),
        (429, "Daily limit reached", "limit"),
        (200, "Rate limit exceeded, try again in a minute", "busy"),
        (200, "api_key is required", "key"),
        (200, "Something else", "outage"),
        (401, "Something else", "key"),
        (500, "The key server is down", "outage"),
    ],
)
def test_subdl_refusals_are_told_apart_by_their_wording(status, error, kind):
    with pytest.raises((SiteAnswerError, httpx.HTTPStatusError)) as raised:
        subdl.read_answer(_answered({"status": False, "error": error}, status))
    assert explain("subdl", "SubDL", raised.value, "").kind == kind


@pytest.mark.parametrize(
    ("status", "kind"),
    [(101, "short"), (20000, "key"), (20001, "key"), (20900, "missing"), (30900, "busy")],
)
def test_assrt_refusals_are_told_apart_by_their_code(status, kind):
    for http_status in (200, 509):
        with pytest.raises(SiteAnswerError) as raised:
            assrt.read_answer(_answered({"status": status, "errmsg": "no"}, http_status))
        assert raised.value.kind == kind


async def test_a_long_wait_is_reported_instead_of_waited_out(monkeypatch):
    waits = AsyncMock()
    monkeypatch.setattr("meocosub2.opensubtitles.client.asyncio.sleep", waits)
    answer = httpx.Response(429, headers={"Retry-After": "3600"}, json={})
    async with OpenSubtitlesClient("key") as client:
        client._client = httpx.AsyncClient(
            base_url="https://api.opensubtitles.com",
            transport=httpx.MockTransport(lambda _: answer),
        )
        with pytest.raises(OpenSubtitlesError):
            await client._request("GET", "/features")
    waits.assert_not_awaited()


async def test_one_refused_search_does_not_wait_again_for_every_title(monkeypatch):
    waits = AsyncMock()
    monkeypatch.setattr("meocosub2.opensubtitles.client.asyncio.sleep", waits)
    async with OpenSubtitlesClient("key") as client:
        client._client = httpx.AsyncClient(
            base_url="https://api.opensubtitles.com",
            transport=httpx.MockTransport(lambda _: httpx.Response(429, json={})),
        )
        for _ in range(4):
            with pytest.raises(OpenSubtitlesError):
                await client._request("GET", "/subtitles")
    assert waits.await_count == 3


async def test_a_check_waits_no_longer_than_its_deadline(sites, monkeypatch):
    monkeypatch.setattr("meocosub2.subtitle_sources.site_keys.KEY_CHECK_DEADLINE_S", 0.01)
    sites.search["subdl"] = "slow"
    sites.slow_s = 5
    assert (await check_key("subdl", KEYS["subdl"])).kind == "timeout"


def test_the_studio_checks_a_key_and_reads_what_failed(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "meocosub2.overlay.controller.engine.status",
        lambda: engine.EngineStatus("needsSetup", "Local translation needs setup."),
    )
    server = OverlayServer(_config("subdl"), tmp_path / "config.toml", access_token=TEST_TOKEN)
    with studio_client(server) as client:

        def search():
            body = {"title": TITLE, "sourceLanguage": "en", "targetLanguage": "zh"}
            return client.post("/api/search", json=body)

        sites.search["subdl"] = "403"
        refused = search()
        (failure,) = client.get("/api/sources/failures").json()
        assert refused.status_code == 502
        assert refused.json()["detail"] == failure["message"]
        assert failure["kind"] == "key"
        assert KEYS["subdl"] not in failure["detail"]

        check = {"site": "subdl", "key": KEYS["subdl"]}
        checked = client.post("/api/sources/check", json=check).json()["failure"]
        assert checked | {"detail": ""} == failure | {"detail": ""}
        sites.search.clear()
        assert client.post("/api/sources/check", json=check).json() == {"failure": None}
        assert client.get("/api/sources/failures").json() == []
        assert search().status_code == 200
        assert client.post("/api/sources/check", json=check | {"site": "x"}).status_code == 422
        assert client.get("/api/state").json()["warning_message"] == ""


def test_the_answer_for_a_replaced_key_changes_nothing(monkeypatch):
    refusal = explain("subdl", "SubDL", SiteAnswerError("refused", "key"), "old")
    answers = {"old": asyncio.Event(), "new": asyncio.Event()}

    async def answer(_site, key):
        await answers[key].wait()
        return refusal if key == "old" else None

    monkeypatch.setattr(source_setup, "check_key", answer)

    async def check_both():
        checks = []
        for key in answers:
            body = source_setup.CheckKeyBody(site="subdl", key=key)
            checks.append(asyncio.create_task(source_setup.check_source_key(body)))
            await asyncio.sleep(0)
        for key, check in zip(("new", "old"), reversed(checks), strict=True):
            answers[key].set()
            await check
        return [check.result()["failure"] for check in checks]

    old, new = asyncio.run(check_both())
    assert old == refusal.payload()
    assert new is None
    assert recent_failures == {}


@pytest.mark.parametrize(
    "content",
    [
        b"1\n00:00:01,000 --> 00:00:02,000\nHi\n",
        "WEBVTT\n\n00:01.000 --> 00:02.000\nHi\n".encode("utf-16"),
        b"[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi\n",
        b"{24}{48}Hi\n",
        b"0:00:01:Hi\n",
        b"[24][48]Hi\n",
        b"1\n00:00:01,000 --> 00:00:02,000\n<html> is a tag\n",
        b"[Events]\rDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi\r",
        b"<SAMI><BODY><SYNC Start=1000><P>Hi</BODY></SAMI>",
        b'<?xml version="1.0"?><tt:tt xmlns:tt="http://www.w3.org/ns/ttml"></tt:tt>',
    ],
)
def test_the_download_check_leaves_every_subtitle_format_to_the_loader(tmp_path, content):
    path = tmp_path / "subtitle"
    path.write_bytes(content)
    check_downloaded_file(path)
    assert path.exists()


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"", DamagedFileError),
        (b"PK\x03\x04 00:00:01,000 --> 00:00:02,000", DamagedFileError),
        (b'{"status": 0, "message": "error"}', DamagedFileError),
        (b'{\n  "error": "gone",\n  "time": "2026-12-24T10:30:00Z"\n}', DamagedFileError),
        (b"\xef\xbb\xbf<!DOCTYPE html><!-- 10:30 --><p>Sign in</p>", SiteAnswerError),
        ("<html><!-- 登录 00:00 --></html>".encode("gbk"), SiteAnswerError),
        (b"<!-- portal -->\n<!-- v2 -->\n<!DOCTYPE html><p>Sign in</p>", SiteAnswerError),
        (b'<?xml version="1.0"?><!DOCTYPE html><!-- 00:00 -->', SiteAnswerError),
    ],
)
def test_a_download_without_subtitles_is_refused_and_forgotten(tmp_path, content, error):
    path = tmp_path / "subtitle"
    path.write_bytes(content)
    with pytest.raises(error):
        check_downloaded_file(path)
    assert not path.exists()


def test_every_failure_reads_as_plain_chinese():
    chinese = json.loads((I18N / "messages-zh.json").read_text(encoding="utf-8"))
    kinds = {kind for kind in {**SEARCH, **DOWNLOAD}.values() if kind} | {"short", "disk"}
    for kind in kinds:
        template = str(SourceFailure("subdl", "{site}", kind, "detail"))
        assert "{site}" in chinese[template]
        assert not re.search(r"HTTP|API|令牌|身份验证|响应", chinese[template])


def test_cancelling_a_check_leaves_nothing_running(sites):
    async def scenario():
        sites.search["assrt"] = "slow"
        sites.slow_s = 5
        task = asyncio.create_task(check_key("assrt", KEYS["assrt"]))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return [item for item in asyncio.all_tasks() if item is not asyncio.current_task()]

    assert asyncio.run(scenario()) == []
