"""Recognizer packs in OCR reader selection (Core 0.3.3, `ocrRecognizerPacks`)."""

import logging
from itertools import product
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from meocosub2 import capture, engine, language_catalog, native_ocr, runtime_diagnostics
from meocosub2.config import AppConfig
from meocosub2.core_protocol import CoreProtocolError, validate_payload
from meocosub2.overlay import asset_repair, ocr_maintenance

LANGUAGES_REPLY = {
    "packs": [
        {"id": "eslav", "size": 1, "tags": ["ru", "uk"], "installed": True},
        {"id": "th", "size": 1, "tags": ["th"], "installed": False},
        {"id": "ta", "size": 1, "tags": ["ta"]},
    ]
}


@pytest.fixture
def core(mocker):
    mocker.patch.object(native_ocr, "_packs", None)
    mocker.patch.object(native_ocr, "_initialized", None)
    client = Mock()
    client.hello_result = {"capabilities": ["ocrPpOcrV6", "ocrRecognizerPacks"]}
    client.process_generation = 1
    client.request_sync.return_value = LANGUAGES_REPLY
    client.request = AsyncMock(return_value={"engine": "ppOcrV6", "resolvedLanguage": None})
    mocker.patch.object(native_ocr, "_client", client)
    return client


def with_readers(monkeypatch, tag, readers):
    """The fixture catalog with one language's readers replaced."""
    languages = tuple(
        entry.model_copy(update={"readers": readers}) if entry.tag == tag else entry
        for entry in language_catalog.language_catalog().languages
    )
    monkeypatch.setattr(language_catalog, "_catalog", language_catalog.LanguageCatalog(languages))


def reader(kind, evidence="admitted", **fields):
    return language_catalog.Reader(kind=kind, evidence=evidence, **fields)


def test_installed_packs_lists_only_installed_ids_and_caches(core):
    assert native_ocr.installed_packs() == {"eslav"}
    assert native_ocr.installed_packs() == {"eslav"}
    core.request_sync.assert_called_once_with("languages", {}, timeout_s=5.0)
    core.request_sync.return_value = {"packs": [{"id": "th", "installed": True}]}
    assert native_ocr.installed_packs() == {"eslav"}
    assert native_ocr.installed_packs(refresh=True) == {"th"}


def test_a_core_without_recognizer_packs_has_none_and_is_not_asked(core):
    core.hello_result = {"capabilities": ["ocrPpOcrV6"]}
    assert native_ocr.installed_packs() == frozenset()
    core.request_sync.assert_not_called()


def test_a_malformed_pack_list_is_an_error_not_an_empty_list(core):
    core.request_sync.return_value = {"packs": "none"}
    with pytest.raises(RuntimeError, match="invalid recognizer packs"):
        native_ocr.installed_packs()


async def real_frame_request(core, recognizer):
    """Send a captured frame and hand back the request Core would receive."""
    seen = {}

    async def request(method, params, *, timeout_s, payload=b""):
        validate_payload(method, params, payload)
        seen[method] = params
        return {"lines": ["Привет"], "boxes": [{"x": 0, "y": 0, "width": 9, "height": 9}]}

    core.request = AsyncMock(side_effect=request)
    image = Image.new("RGB", (8, 3), "white")
    lines = await native_ocr.recognize_ppocr_lines(image, 1.0, recognizer=recognizer)
    return seen, lines


@pytest.mark.asyncio
async def test_a_frame_carrying_a_recognizer_passes_the_request_validator(core):
    seen, lines = await real_frame_request(core, "eslav")
    assert seen["ocrRecognizeBgra"]["recognizer"] == "eslav"
    assert seen["ocrRecognizeBgra"]["engine"] == "ppOcrV6"
    assert "language" not in seen["ocrRecognizeBgra"]
    assert [line.text for line in lines] == ["Привет"]


@pytest.mark.asyncio
async def test_a_frame_without_a_recognizer_keeps_the_embedded_request(core):
    seen, _ = await real_frame_request(core, None)
    assert "recognizer" not in seen["ocrRecognizeBgra"]


def frame(**options):
    return {"width": 1, "height": 1, "stride": 4, "timeoutMs": 1000, **options}


@pytest.mark.parametrize(
    "options",
    [
        {"engine": "windows", "language": "ko-KR", "recognizer": "korean"},
        {"engine": "ppOcrV6", "recognizer": ""},
        {"engine": "ppOcrV6", "recognizer": None},
        {"engine": "ppOcrV6", "recognizer": 3},
        {"engine": "ppOcrV6", "recognizer": "eslav", "language": "ru"},
    ],
)
def test_recognizer_is_rejected_where_core_would_reject_it(options):
    with pytest.raises(CoreProtocolError):
        validate_payload("ocrRecognizeBgra", frame(**options), b"1234")


@pytest.mark.asyncio
async def test_initialization_names_the_pack_and_repeats_per_pack(core):
    await native_ocr.initialize_ppocr(recognizer="eslav")
    await native_ocr.initialize_ppocr(recognizer="eslav")
    await native_ocr.initialize_ppocr()
    sent = [call.args[1] for call in core.request.call_args_list if call.args[0] == "ocrInitialize"]
    assert sent == [
        {"engine": "ppOcrV6", "maxThreads": 2, "recognizer": "eslav"},
        {"engine": "ppOcrV6", "maxThreads": 2},
    ]


def test_pack_languages_are_subtitle_sources_but_unknown_kinds_are_not():
    catalog = language_catalog.language_catalog()
    assert catalog.find("ru").source and catalog.find("ru").pack_ids == ("eslav",)
    unknown = language_catalog.Language.model_validate(
        {
            **catalog.find("ru").model_dump(by_alias=True),
            "readers": [{"kind": "cloud", "id": "x", "evidence": "admitted"}],
        }
    )
    assert not unknown.source


def test_auto_reads_russian_with_the_installed_east_slavic_pack(core):
    choice = capture.resolve_ocr_language("ru", "auto")
    assert (choice.engine, choice.recognizer, choice.available) == ("ppOcrV6", "eslav", True)
    assert choice.warning_message == "" and choice.reason == ""
    assert capture.resolve_ocr_language("ru", "ppOcrV6").recognizer == "eslav"


def test_auto_without_the_pack_stops_with_a_reason_and_no_windows_reader(core):
    core.request_sync.return_value = {"packs": [{"id": "eslav", "installed": False}]}
    choice = capture.resolve_ocr_language("ru", "auto")
    assert not choice.available and choice.recognizer is None
    assert "recognizer pack for ru is not installed" in choice.warning_message
    assert choice.reason == "pack-not-installed:eslav"
    assert "No Windows OCR reader" in capture.resolve_ocr_language("ru", "windows").warning_message


def test_pack_listing_failure_is_the_same_as_no_pack(core):
    core.request_sync.side_effect = RuntimeError("Core is gone")
    assert not capture.resolve_ocr_language("ru", "auto").available


def test_ppocr_missing_from_core_leaves_an_installed_pack_unused(core):
    core.hello_result = {"capabilities": ["ocrRecognizerPacks"]}
    assert not capture.resolve_ocr_language("ru", "auto").available


def test_registry_order_prefers_a_korean_pack_over_windows_when_installed(core, monkeypatch):
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    core.request_sync.return_value = {"packs": [{"id": "korean", "installed": True}]}
    choice = capture.resolve_ocr_language("ko", "auto")
    assert (choice.engine, choice.recognizer) == ("ppOcrV6", "korean")


def test_korean_falls_back_to_windows_with_the_reason_when_the_pack_is_absent(core, monkeypatch):
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    choice = capture.resolve_ocr_language("ko", "auto")
    assert (choice.engine, choice.resolved_language, choice.available) == ("windows", "ko-KR", True)
    assert choice.reason == "pack-not-installed:korean"
    assert "recognizer pack for ko is not installed. Using Windows OCR." in choice.warning_message


def test_korean_with_the_catalog_of_core_0_3_2_reads_with_windows_ocr(core, monkeypatch):
    with_readers(monkeypatch, "ko", [reader("windows", "shipping", tag="ko-KR")])
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    choice = capture.resolve_ocr_language("ko", "auto")
    assert (choice.engine, choice.recognizer, choice.reason) == ("windows", None, "")
    core.request_sync.assert_not_called()


def test_unknown_reader_kinds_are_skipped_without_failing(core, monkeypatch):
    future = [reader("cloud", id="x"), reader("windows", "shipping", tag="ko-KR")]
    with_readers(monkeypatch, "ko", future)
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    assert capture.resolve_ocr_language("ko", "auto").resolved_language == "ko-KR"


def legacy_default(language, windows_installed, ppocr):
    """What Automatic chose before registry order: an installed exact Windows reader first."""
    if windows_installed:
        return "windows"
    return "ppOcrV6" if ppocr else "windows"


@pytest.mark.parametrize(
    ("language", "windows_tag"), [("en", "en-US"), ("zh", "zh-CN"), ("ja", "ja-JP")]
)
@pytest.mark.parametrize(("windows_installed", "ppocr"), list(product([True, False], repeat=2)))
def test_english_chinese_and_japanese_defaults_match_the_previous_release(
    core, monkeypatch, language, windows_tag, windows_installed, ppocr
):
    monkeypatch.setattr(
        capture, "available_ocr_languages", lambda **_: [windows_tag] * windows_installed
    )
    core.hello_result = {"capabilities": ["ocrPpOcrV6"] * ppocr}
    choice = capture.resolve_ocr_language(language, "auto")
    assert choice.engine == legacy_default(language, windows_installed, ppocr)
    assert choice.recognizer is None


@pytest.mark.parametrize("language", ["en", "zh", "ja"])
def test_registry_order_would_change_those_defaults_so_they_stay_gated(language):
    entry = language_catalog.language_catalog().find(language)
    registry = [r.kind for r in entry.readers]
    chosen = [r.kind for r in capture._readers(entry, "auto")]
    assert registry == ["embedded", "windows"] and chosen == ["windows", "embedded"]


@pytest.mark.asyncio
async def test_prepare_starts_the_pack_and_logs_nothing_when_nothing_was_skipped(core, caplog):
    with caplog.at_level(logging.INFO, logger="meocosub2.capture"):
        choice = await capture.prepare_ocr("ru", "auto", refresh_packs=True)
    assert choice.recognizer == "eslav"
    init = next(c.args[1] for c in core.request.call_args_list if c.args[0] == "ocrInitialize")
    assert init["recognizer"] == "eslav"
    assert "fallback" not in caplog.text


@pytest.mark.asyncio
async def test_session_start_sees_a_pack_installed_since_the_last_one(core):
    core.request_sync.return_value = {"packs": []}
    assert not (await capture.prepare_ocr("ru", "auto")).available
    core.request_sync.return_value = LANGUAGES_REPLY
    assert not (await capture.prepare_ocr("ru", "auto")).available
    assert (await capture.prepare_ocr("ru", "auto", refresh_packs=True)).recognizer == "eslav"


@pytest.mark.asyncio
async def test_session_start_logs_why_the_preferred_reader_was_skipped(core, monkeypatch, caplog):
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    with caplog.at_level(logging.INFO, logger="meocosub2.capture"):
        choice = await capture.prepare_ocr("ko", "auto", refresh_packs=True)
    assert choice.engine == "windows"
    assert "reason=pack-not-installed:korean reader=windows" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="meocosub2.capture"):
        await capture.prepare_ocr("ko", "auto")
    assert caplog.text == ""


@pytest.mark.asyncio
async def test_pack_initialization_failure_without_a_windows_reader_stops(core, caplog):
    core.request.side_effect = RuntimeError("model missing")
    with caplog.at_level(logging.WARNING, logger="meocosub2.capture"):
        choice = await capture.prepare_ocr("ru", "auto")
    assert not choice.available and choice.engine == "windows"
    assert choice.reason == "reader-start-failed"
    assert choice.warning_message.startswith(
        "The recognizer pack for ru could not start. No Windows"
    )
    assert "reader=pack:eslav error=RuntimeError" in caplog.text


@pytest.mark.asyncio
async def test_pack_initialization_failure_falls_to_windows_when_it_can_read(core, monkeypatch):
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    core.request_sync.return_value = {"packs": [{"id": "korean", "installed": True}]}
    core.request.side_effect = RuntimeError("model missing")
    choice = await capture.prepare_ocr("ko", "auto")
    assert (choice.engine, choice.resolved_language, choice.available) == ("windows", "ko-KR", True)
    assert (
        choice.warning_message == "The recognizer pack for ko could not start. Using Windows OCR."
    )


@pytest.mark.asyncio
async def test_frames_are_read_with_the_resolved_pack(core, mocker):
    read = mocker.patch.object(native_ocr, "recognize_ppocr_lines", new_callable=AsyncMock)
    read.return_value = [native_ocr.OcrLine("Привет", 0, 0, 100, 20)]
    image = Image.new("RGB", (100, 20))
    assert await capture.ocr_image(image, "ru", engine="ppOcrV6") == "Привет"
    read.assert_awaited_once_with(image, 1.0, recognizer="eslav")


@pytest.mark.asyncio
async def test_check_and_repair_exercises_the_pack(core, mocker):
    mocker.patch.object(native_ocr, "available_languages", return_value=[])
    core.request.return_value = {"engine": "ppOcrV6", "resolvedLanguage": None, "text": ""}
    result = await ocr_maintenance.check_ocr("ru", "auto")
    assert result == {"state": "healthy", "detail": "PP-OCRv6 · ru"}
    sent = {c.args[0]: c.args[1] for c in core.request.call_args_list}
    assert sent["ocrInitialize"]["recognizer"] == "eslav"
    assert sent["ocrRecognizeBgra"]["recognizer"] == "eslav"


@pytest.mark.asyncio
async def test_check_offers_a_missing_pack_for_install(core, mocker):
    mocker.patch.object(native_ocr, "available_languages", return_value=[])
    core.request_sync.return_value = {"packs": [{"id": "eslav", "installed": False}]}
    result = await ocr_maintenance.check_ocr("ru", "auto")
    assert result == {
        "state": "needsDownload",
        "detail": "The recognizer pack for ru is not installed. Install it in Check & Repair.",
        "pack": "eslav",
    }
    assert not core.request.await_args_list


@pytest.mark.asyncio
async def test_install_asks_core_for_the_pack_and_lists_packs_again(core):
    progress = Mock()
    await native_ocr.install_pack("eslav", progress)
    core.request.assert_awaited_once_with(
        "ocrPackInstall", {"id": "eslav"}, timeout_s=600.0, progress=progress
    )
    assert native_ocr.installed_packs() == frozenset({"eslav"})
    assert core.request_sync.call_count == 1


@pytest.mark.asyncio
async def test_a_core_without_recognizer_packs_cannot_install_one(core):
    core.hello_result = {"capabilities": ["ocrPpOcrV6"]}
    with pytest.raises(RuntimeError, match="cannot install recognizer packs"):
        await native_ocr.install_pack("eslav")
    core.request.assert_not_awaited()


@pytest.mark.asyncio
async def test_repair_installs_the_missing_pack_only_when_the_user_asks(core, mocker, monkeypatch):
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "check_repair", AsyncMock(return_value={}))
    config = AppConfig(source_language="ru", ocr_language="ru", ocr_engine="auto")
    missing = {"state": "needsDownload", "detail": "missing", "pack": "eslav"}
    probe = AsyncMock(
        side_effect=[missing, missing, {"state": "healthy", "detail": "PP-OCRv6 · ru"}]
    )
    install = mocker.patch.object(native_ocr, "install_pack", new_callable=AsyncMock)
    windows = AsyncMock()
    monkeypatch.setattr(asset_repair, "check_ocr", probe)
    monkeypatch.setattr(asset_repair, "install_ocr_language", windows)

    checked = await asset_repair.repair_assets(config, False, False, None)
    assert checked["components"]["ocr"] == missing
    install.assert_not_awaited()

    repaired = await asset_repair.repair_assets(config, False, False, "ru")
    assert repaired["components"]["ocr"] == {"state": "restored", "detail": "PP-OCRv6 · ru"}
    assert install.await_args.args[0] == "eslav"
    windows.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_pack_install_is_reported_on_the_row(core, mocker, monkeypatch):
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "check_repair", AsyncMock(return_value={}))
    config = AppConfig(source_language="ru", ocr_language="ru", ocr_engine="auto")
    monkeypatch.setattr(
        asset_repair,
        "check_ocr",
        AsyncMock(return_value={"state": "needsDownload", "detail": "missing", "pack": "eslav"}),
    )
    mocker.patch.object(
        native_ocr,
        "install_pack",
        AsyncMock(side_effect=RuntimeError("OCR_PACK_DOWNLOAD: offline")),
    )
    result = await asset_repair.repair_assets(config, False, False, "ru")
    assert result["components"]["ocr"] == {
        "state": "failed",
        "detail": "OCR_PACK_DOWNLOAD: offline",
    }


@pytest.mark.parametrize(
    ("setting", "no_source_file", "windows", "expected"),
    [
        ("auto", False, True, "korean"),
        ("auto", True, True, "windows"),
        ("auto", True, False, "korean"),
        ("windows", False, True, "windows"),
        ("ppOcrV6", True, True, "korean"),
    ],
)
async def test_korean_session_uses_the_reader_for_its_mode(
    core, monkeypatch, setting, no_source_file, windows, expected
):
    monkeypatch.setattr(
        capture, "available_ocr_languages", lambda **_: ["ko-KR"] if windows else []
    )
    core.request_sync.return_value = {"packs": [{"id": "korean", "installed": True}]}
    selected = await capture.prepare_ocr("ko-KR", setting, prefer_windows=no_source_file)
    assert selected.available
    if expected == "windows":
        assert selected.engine == "windows" and selected.resolved_language == "ko-KR"
        core.request.assert_not_awaited()
    else:
        assert (selected.engine, selected.recognizer) == ("ppOcrV6", "korean")
        assert core.request.await_args.args[1]["recognizer"] == "korean"


@pytest.mark.parametrize(("installed", "fallback"), [(False, "packMissing"), (True, "initFailed")])
async def test_korean_fallback_records_the_requested_pack_and_actual_windows_reader(
    core, monkeypatch, installed, fallback
):
    monkeypatch.setattr(capture, "available_ocr_languages", lambda **_: ["ko-KR"])
    core.request_sync.return_value = {"packs": [{"id": "korean", "installed": installed}]}
    core.request.side_effect = RuntimeError("could not load")
    selected = await capture.prepare_ocr("ko", "auto")
    config = AppConfig(source_language="ko", ocr_language="ko-KR")
    monkeypatch.setattr(runtime_diagnostics, "_windows_build", lambda: 26300)
    report = runtime_diagnostics.Session(config, selected, prefer_windows=False).report()
    assert report.requestedReader.model_dump() == {"kind": "pack", "id": "korean"}
    assert report.actualReader.model_dump() == {"kind": "windows", "id": "ko-KR"}
    assert report.fallbackReasons == [fallback]


async def test_korean_repair_refreshes_the_catalog_after_explicit_install(core, monkeypatch):
    config = AppConfig(source_language="ko", ocr_language="ko-KR")
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "check_repair", AsyncMock(return_value={}))
    monkeypatch.setattr(native_ocr, "available_languages", lambda **_: ["ko-KR"])
    windows = AsyncMock()
    monkeypatch.setattr(asset_repair, "install_ocr_language", windows)

    async def respond(method, params, **options):
        if method == "ocrPackInstall":
            assert params == {"id": "korean"}
            core.request_sync.return_value = {"packs": [{"id": "korean", "installed": True}]}
            return {}
        assert params["recognizer"] == "korean"
        return {"engine": "ppOcrV6", "text": ""}

    core.request.side_effect = respond
    before = await asset_repair.repair_assets(config, False, False, None)
    assert before["components"]["ocr"]["pack"] == "korean"
    assert before["ocrLanguage"] == "ko-KR"
    core.request.assert_not_awaited()
    after = await asset_repair.repair_assets(config, False, False, before["ocrLanguage"])
    assert after["components"]["ocr"]["state"] == "restored"
    assert [call.args[0] for call in core.request.await_args_list] == [
        "ocrPackInstall",
        "ocrInitialize",
        "ocrRecognizeBgra",
    ]
    windows.assert_not_awaited()


async def test_korean_pack_keeps_word_spaces(core, mocker):
    core.request_sync.return_value = {"packs": [{"id": "korean", "installed": True}]}
    read = mocker.patch.object(native_ocr, "recognize_ppocr_lines", new_callable=AsyncMock)
    read.return_value = [native_ocr.OcrLine("오늘 날씨가 좋아요", 0, 0, 160, 20)]
    image = Image.new("RGB", (160, 20))
    assert await capture.ocr_image(image, "ko", engine="ppOcrV6") == "오늘 날씨가 좋아요"
    read.assert_awaited_once_with(image, 1.0, recognizer="korean")
