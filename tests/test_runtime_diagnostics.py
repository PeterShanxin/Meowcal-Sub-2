"""Exercise the local report with synthetic cues and a temporary event log."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from meocosub2 import capture, engine, event_log, language_catalog
from meocosub2 import runtime_diagnostics as diagnostics
from meocosub2.capture import OcrResolution
from meocosub2.config import AppConfig
from meocosub2.engine.idle import TranslationCoreClient
from meocosub2.ocr_fallback import run_ocr_fallback
from meocosub2.overlay.server import OverlayServer
from tests.conftest import TEST_TOKEN, studio_client

SCHEMA = Path(__file__).parent / "fixtures/runtime-diagnostics.v1.schema.json"


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr(diagnostics, "_windows_build", lambda: 26300)


@pytest.fixture
def session():
    return diagnostics.Session(AppConfig(), OcrResolution("en-US", "en-US"), False)


async def test_copied_report_matches_receiver_schema_and_disk(
    tmp_path, monkeypatch, core_languages
):
    client = Mock(hello_result={"version": "0.3.2"})
    client.request_sync.return_value = {"version": 3, "languages": core_languages}
    monkeypatch.setattr(language_catalog, "_catalog", language_catalog.read_catalog(client))
    config = AppConfig(opensubtitles_username="viewer-name", debug_mode=True)
    resolution = OcrResolution("en-US", "en-US", warning_message="private title")
    published = asyncio.Event()

    async def read(_region):
        return "private dialogue"

    async def translate(_text):
        diagnostics.current.get().translated("hy-mt", "NPU", False)
        return "private answer"

    async def publish(text):
        if text == "private answer":
            published.set()

    async def run():
        diagnostics.failed("OCR_FAILED")
        diagnostics.failed("OCR_FAILED")
        await run_ocr_fallback(lambda: (0, 0, 20, 20), read, translate, publish, 0, 5, None)

    task = event_log.start_session_task(run(), config, resolution, prefer_windows=True)
    try:
        await asyncio.wait_for(published.wait(), 2)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert diagnostics.current.get() is None
    (path,) = event_log._runtime_directory().glob("*.json")
    raw = path.read_text(encoding="utf-8")
    assert "viewer-name" not in raw and "private" not in raw and str(tmp_path) not in raw
    report = json.loads(raw)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    validator.validate(report)
    assert not validator.is_valid({**report, "ocrText": "private dialogue"})
    assert report["sourceTag"] == "en" and report["targetTag"] == "zh-Hans"
    assert report["coreVersion"] == "0.3.2" and report["languageRegistryVersion"] == 3
    assert report["translationBackend"] == "npu" and report["backendReason"] == "accelerated"
    assert report["errorCounts"] == {"OCR_FAILED": 2}
    assert all(value is not None for value in report["latency"].values())
    server = OverlayServer(config, tmp_path / "test.toml", access_token=TEST_TOKEN)
    route = "/api/runtime-diagnostics"
    assert TestClient(server.app).get(route).status_code == 401
    response = studio_client(server).get(route)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == report


async def test_immediate_stop_writes_a_separate_empty_session(monkeypatch):
    monkeypatch.setattr(event_log.time, "time_ns", lambda: 1800000000000000000)
    for language in ("en", "ru"):
        task = event_log.start_session_task(
            asyncio.Event().wait(),
            AppConfig(source_language=language),
            OcrResolution("en-US", "en-US"),
            prefer_windows=False,
        )
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert len(list(event_log._runtime_directory().glob("*.json"))) == 2
    report = event_log.latest_runtime_report()
    assert report["sourceTag"] == "ru"
    assert all(value is None for value in report["latency"].values())
    assert report["translationBackend"] == "unknown"
    assert report["errorCounts"] == {}


def test_reports_expire_after_seven_days_independently_of_event_rotation(session, monkeypatch):
    now = 1800000000000000000
    monkeypatch.setattr(event_log.time, "time_ns", lambda: now)
    event_log._save_runtime_report(session)
    monkeypatch.setattr(event_log, "MAX_EVENT_LOG_BYTES", 1)
    event_log.log_event("first", layer="backend")
    event_log.log_event("second", layer="backend")
    logs = [event_log.event_log_path(), Path(str(event_log.event_log_path()) + ".1")]
    assert all("schemaVersion" not in log.read_text(encoding="utf-8") for log in logs)
    now += 7 * 86400 * 10**9 - 1
    assert event_log.latest_runtime_report() is not None
    now += 1
    assert event_log.latest_runtime_report() is None
    assert not list(event_log._runtime_directory().iterdir())
    assert all(log.exists() for log in logs)


@pytest.mark.parametrize(
    "bad",
    [
        {"ocrText": "private"},
        {"modelId": "private dialogue"},
        {"actualReader": {"kind": "embedded", "id": "private"}},
        {"fallbackReasons": ["packMissing", "packMissing"]},
        {"errorCounts": {"PRIVATE_DIALOGUE": 1}},
        {"latency": {"recognitionMs": 100, "translationMs": 2, "endToEndMs": "private"}},
    ],
)
def test_never_copy_unvalidated_disk_content(session, bad):
    event_log._save_runtime_report(session)
    (path,) = event_log._runtime_directory().glob("*.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**record, **bad}), encoding="utf-8")
    assert event_log.latest_runtime_report() is None


def test_reader_fallback_order_and_last_five_displayed_cues():
    resolution = OcrResolution("ru", "ru", engine="ppOcrV6", recognizer="eslav")
    session = diagnostics.Session(AppConfig(source_language="ru"), resolution, False)
    session.reader(OcrResolution("ru", "ru-RU", reason="pack-not-installed:eslav"))
    session.reader(
        OcrResolution("ru", "ru-RU", reason="pack-not-installed:eslav,reader-start-failed")
    )
    token = diagnostics.current.set(session)
    try:
        for t in (90, 91, 7, 9, 3, 6, 1):
            diagnostics.displayed(diagnostics.CueTiming(diagnostics.monotonic(), t / 1000, 0.02))
    finally:
        diagnostics.current.reset(token)
    record = session.report().model_dump()
    assert record["latency"]["recognitionMs"] == 6
    assert record["latency"]["translationMs"] == 20
    assert record["requestedReader"] == {"kind": "pack", "id": "eslav"}
    assert record["actualReader"] == {"kind": "windows", "id": "ru-RU"}
    assert record["fallbackReasons"] == ["packMissing", "initFailed"]


@pytest.mark.parametrize(
    "backend,locked,reason",
    [
        ("cpu", False, "unknown"),
        ("cpu", True, "cpuLocked"),
        ("gpu", False, "accelerated"),
        ("npu", False, "accelerated"),
    ],
)
def test_do_not_infer_hardware_availability_from_a_cpu_win(session, backend, locked, reason):
    session.translated("hy-mt", backend, locked)
    assert session.report().backendReason == reason


async def test_real_capture_and_completion_hooks_ignore_text_and_count_errors(monkeypatch, session):
    client = Mock(spec=TranslationCoreClient)
    client.hello_result = {"model": "hy-mt"}
    client.backend_status = ("gpu", False)
    client.request = AsyncMock(
        return_value={"choices": [{"message": {"content": "private answer"}}]}
    )
    monkeypatch.setattr(engine, "ensure_ready", AsyncMock())
    monkeypatch.setattr(engine, "_core", lambda: client)
    monkeypatch.setattr(
        capture,
        "prepare_ocr",
        AsyncMock(return_value=OcrResolution("en-US", "en-US", engine="ppOcrV6")),
    )
    monkeypatch.setattr(
        capture.native_ocr,
        "recognize_ppocr_lines",
        AsyncMock(side_effect=RuntimeError("private OCR text")),
    )
    token = diagnostics.current.set(session)
    try:
        assert await capture.ocr_image(Mock(), "en") == ""
        await engine.complete({"messages": [{"content": "private request"}]}, timeout_s=1)
    finally:
        diagnostics.current.reset(token)
    report = session.report()
    assert report.errorCounts == {"OCR_FAILED": 1}
    assert report.actualReader.kind == "embedded"
    assert report.fallbackReasons == ["windowsLanguageMissing"]
    assert report.translationBackend == "gpu"
    assert report.modelId == "hy-mt"
    assert "private" not in report.model_dump_json()
    client.request.assert_awaited_once()


def test_failed_disk_write_never_logs_fields_or_breaks_the_session(session, caplog):
    path = event_log._runtime_directory()
    path.write_text("private", encoding="utf-8")
    event_log._save_runtime_report(session)
    assert path.read_text(encoding="utf-8") == "private"
    assert "private" not in caplog.text


async def test_idle_expiry_needs_no_more_sessions_or_report_reads(session, monkeypatch):
    now = 1800000000000000000
    monkeypatch.setattr(event_log.time, "time_ns", lambda: now)
    event_log._save_runtime_report(session)
    now += 7 * 86400 * 10**9 - 5_000_000_000
    sleeps = []

    async def advance(delay):
        nonlocal now
        sleeps.append(delay)
        if len(sleeps) == 2:
            raise asyncio.CancelledError
        now += int(delay * 10**9)

    monkeypatch.setattr(event_log, "asyncio", Mock(to_thread=asyncio.to_thread, sleep=advance))
    with pytest.raises(asyncio.CancelledError):
        await event_log.expire_runtime_reports()
    assert sleeps == [5.0, 86400.0]
    assert not list(event_log._runtime_directory().iterdir())
