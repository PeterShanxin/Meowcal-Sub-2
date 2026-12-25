import asyncio
from pathlib import Path

import pytest

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.core_client import CoreError
from meocosub2.models import PreparedRuntime, PreparedSession
from meocosub2.overlay.server import OverlayServer
from tests.conftest import TEST_TOKEN, studio_client

PROFILE: engine.AutomaticProfile = {
    "componentId": "optional-v1",
    "downloadBytes": 2_000_000,
    "canDownload": True,
    "offer": True,
    "canCalibrate": True,
    "selected": None,
}


@pytest.mark.parametrize("ready", [False, True])
def test_settings_status_keeps_the_owned_cores_cpu_lock(monkeypatch, ready) -> None:
    from unittest.mock import Mock

    core = Mock()
    core.request_sync.return_value = {"installed": True, "ready": ready, "cpuLocked": True}
    monkeypatch.setattr(engine, "_core", lambda: core)
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "_repair_error", "")
    assert engine.status().payload()["cpuLocked"] is True


async def test_older_core_bypasses_optional_profile(monkeypatch) -> None:
    class ReleasedCore:
        hello_result = {"capabilities": ["status", "ready"]}

    monkeypatch.setattr(engine, "_core", ReleasedCore)
    assert await engine.automatic_profile() is None
    assert await engine.automatic_profile("claim") is None


async def test_controls_do_not_queue_behind_translation(monkeypatch) -> None:
    calls = []

    class Core:
        hello_result = {"capabilities": ["automaticProfile"]}

    class Control:
        def __init__(self, _executable):
            pass

        async def request(self, method, params, *, timeout_s):
            calls.append((method, params))
            if params.get("action") == "skip":
                raise CoreError("UNKNOWN_METHOD", "Unavailable")
            return PROFILE

        def abort(self):
            calls.append("closed")

    monkeypatch.setattr(engine, "_core", Core)
    monkeypatch.setattr(engine, "CoreClient", Control)
    monkeypatch.setattr(engine, "resolve_core_executable", lambda: Path("core"))
    assert await engine.automatic_profile("claim") == PROFILE
    assert await engine.automatic_profile("skip") is None
    assert calls == [
        ("configureAutomatic", {"action": "claim"}),
        "closed",
        ("configureAutomatic", {"action": "skip"}),
        "closed",
    ]


@pytest.mark.parametrize(
    ("action", "expected_budget"), [("download", 3800.0), ("calibrate", 330.0)]
)
async def test_optional_profile_uses_the_budget_for_its_action(
    monkeypatch, action, expected_budget
) -> None:
    class Core:
        hello_result = {"capabilities": ["automaticProfile"]}

        async def request(self, method, params, *, timeout_s, progress):
            assert (method, params) == ("configureAutomatic", {"action": action})
            assert timeout_s == expected_budget
            return PROFILE

    monkeypatch.setattr(engine, "_core", Core)
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "_released_ready", False)
    monkeypatch.setattr(engine, "_ready_generation", None)
    assert await engine.automatic_profile(action) == PROFILE


async def test_download_progress_does_not_replace_required_setup_errors(monkeypatch) -> None:
    class Core:
        hello_result = {"capabilities": ["automaticProfile"]}

        async def request(self, method, params, *, timeout_s, progress):
            assert (method, params) == ("configureAutomatic", {"action": "download"})
            progress("Acceleration: 42% (ETA: 168s)")
            progress_status = engine.status()
            assert (progress_status.phase, progress_status.install_percent) == ("installing", 42)
            assert progress_status.message == "Acceleration: 42% (ETA: 168s)"
            raise CoreError("OFFLINE", "Offline")

    monkeypatch.setattr(engine, "_core", Core)
    monkeypatch.setattr(engine, "_released_ready", False)
    monkeypatch.setattr(engine, "_ready_generation", 1)
    monkeypatch.setattr(engine, "_install_job", engine._InstallJob(error="Model failed", done=True))
    with pytest.raises(CoreError, match="Offline"):
        await engine.automatic_profile("download")
    assert engine.status().message == "Model failed"


def test_offer_claim_is_bound_to_current_prepared_session(tmp_path, monkeypatch) -> None:
    async def automatic_profile(action=None):
        assert action == "claim"
        return PROFILE

    monkeypatch.setattr(engine, "automatic_profile", automatic_profile)
    server = OverlayServer(
        AppConfig(capture_region=[0, 0, 640, 100]),
        tmp_path / "config.toml",
        access_token=TEST_TOKEN,
    )
    server.controller._state.prepared_session = PreparedSession(
        session_id="current",
        title="Example",
        source_language="en",
        target_language="zh",
        resolved_source_language="en",
        source_language_mode="exact",
        session_mode="ocr_fallback",
        used_translation=True,
    )
    server.controller._prepared_runtime = PreparedRuntime(session_mode="ocr_fallback")
    with studio_client(server) as client:
        assert (
            client.post(
                "/api/engine/automatic", json={"action": "claim", "sessionId": "old"}
            ).status_code
            == 400
        )
        result = client.post(
            "/api/engine/automatic", json={"action": "claim", "sessionId": "current"}
        )
        assert result.status_code == 200
        assert result.json() == PROFILE

        start = {
            "sessionId": "current",
            "startGeneration": client.get("/api/state").json()["start_generation"],
        }
        assert client.post("/api/session/stop").status_code == 200
        assert client.get("/api/state").json()["prepared_session"]["session_id"] == "current"
        assert (
            client.post("/api/engine/automatic", json={"action": "download", **start}).status_code
            == 409
        )
        cancelled = client.post("/api/session/start", json=start)
        assert cancelled.status_code == 409
        assert "interrupted" in cancelled.json()["detail"]


async def test_settings_setup_never_interrupts_running_sync(tmp_path, monkeypatch) -> None:
    async def accidental_calibration(_action):
        pytest.fail("Core configuration must not be called during live sync")

    monkeypatch.setattr(engine, "automatic_profile", accidental_calibration)
    server = OverlayServer(AppConfig(), tmp_path / "config.toml", access_token=TEST_TOKEN)
    controller = server.controller
    controller._sync_task = asyncio.create_task(asyncio.Event().wait())
    try:
        with pytest.raises(RuntimeError, match="stop sync"):
            await controller.automatic_profile("calibrate")
        assert not controller._sync_task.done()
    finally:
        await controller.shutdown()


@pytest.mark.parametrize("request_origin", ["start", "settings", "cancelled_start"])
async def test_failed_download_warms_translation_for_pending_start_only(
    tmp_path, monkeypatch, request_origin
) -> None:
    server = OverlayServer(
        AppConfig(capture_region=[0, 0, 640, 100]),
        tmp_path / "config.toml",
        access_token=TEST_TOKEN,
    )
    controller = server.controller
    controller._state.prepared_session = PreparedSession(
        session_id="current",
        title="Example",
        source_language="en",
        target_language="zh",
        resolved_source_language="en",
        source_language_mode="exact",
        session_mode="ocr_fallback",
        used_translation=True,
    )
    controller._prepared_runtime = PreparedRuntime(session_mode="ocr_fallback")
    calls = []

    async def download(action, operation_id):
        assert operation_id is None
        assert action == "download"
        calls.append(action)
        if request_origin == "cancelled_start":
            await controller.stop_session()
        raise CoreError("OFFLINE", "Offline")

    async def ensure_ready():
        calls.append("ready")

    monkeypatch.setattr(engine, "automatic_profile", download)
    monkeypatch.setattr(engine, "ensure_ready", ensure_ready)
    session_id = None if request_origin == "settings" else "current"
    with pytest.raises(CoreError, match="Offline"):
        await controller.automatic_profile("download", session_id)
    expected = ["download", "ready"] if request_origin == "start" else ["download"]
    assert calls == expected
    assert not controller._translation_setup
