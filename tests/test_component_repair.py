import asyncio
import hashlib
import io
import zipfile
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from meocosub2 import engine
from meocosub2.config import AppConfig
from meocosub2.core_client import CoreClientError
from meocosub2.engine import download, install, repair
from meocosub2.engine.manifest import Artifact, Executable, load_manifest
from meocosub2.engine.paths import own_paths
from meocosub2.errors import OcrUnavailableError, TranslationError
from meocosub2.overlay import asset_repair, ocr_maintenance
from meocosub2.overlay.server import OverlayServer
from tests.conftest import TEST_TOKEN, studio_client


def artifact(name, data):
    return Artifact(
        name, f"https://example.invalid/{name}", len(data), hashlib.sha256(data).hexdigest()
    )


@pytest.fixture
def bge(tmp_path, monkeypatch):
    model = artifact("model.gguf", b"model")
    server = artifact("server.exe", b"server")
    dll = artifact("server.dll", b"library")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(server.file_name, b"server")
        archive.writestr(dll.file_name, b"library")
    manifest = load_manifest()
    runtime = replace(
        manifest.runtime_for_host(),
        archive=artifact("runtime.zip", buffer.getvalue()),
        executable=Executable(server.file_name, server.size_bytes, server.sha256),
        libraries=(Executable(dll.file_name, dll.size_bytes, dll.sha256),),
    )
    manifest = replace(
        manifest, runtimes=(runtime,), embedding=replace(manifest.embedding, artifact=model)
    )
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(repair, "load_manifest", lambda: manifest)
    monkeypatch.setattr(
        download.httpx, "stream", Mock(side_effect=AssertionError("unexpected download"))
    )
    monkeypatch.setattr(repair.bge_runtime, "shutdown", Mock())
    return own_paths(manifest, runtime), buffer.getvalue()


def test_unused_matcher_stays_optional_even_after_download_consent(bge):
    paths, _ = bge
    assert repair._check_bge(True, lambda _: None) == {"state": "notInstalled"}
    assert not paths.root.exists()
    repair.bge_runtime.shutdown.assert_not_called()


def test_legacy_translation_runtime_alone_does_not_install_a_matching_model(bge):
    paths, archive = bge
    paths.runtime_dir.mkdir(parents=True)
    paths.runtime_archive.write_bytes(archive)
    assert repair._check_bge(True, lambda _: None) == {"state": "notInstalled"}
    assert not paths.embedding_model_dir.exists()


def test_same_size_dll_damage_recovers_from_verified_cache_offline(bge):
    paths, archive = bge
    paths.runtime_dir.mkdir(parents=True)
    paths.runtime_archive.write_bytes(archive)
    paths.executable.write_bytes(b"server")
    dll = paths.runtime_dir / "server.dll"
    dll.write_bytes(b"xxxxxxx")
    paths.embedding_model_dir.mkdir(parents=True)
    paths.embedding_model.write_bytes(b"model")
    assert repair._check_bge(False, lambda _: None) == {"state": "restored"}
    assert dll.read_bytes() == b"library"
    paths.runtime_archive.unlink()
    messages = []
    assert repair._check_bge(True, messages.append) == {"state": "healthy"}
    assert messages == [f"Matching files: {count}/3" for count in range(4)]
    repair.bge_runtime.shutdown.assert_called_once()


@pytest.mark.parametrize("allow_download", [False, True])
def test_a_damaged_runtime_without_a_cache_is_restored_from_core(
    bge, monkeypatch, tmp_path, allow_download
):
    paths, archive = bge
    core = tmp_path / "meowcal-core.exe"
    monkeypatch.setenv("MEOWCAL_CORE_EXE", str(core))
    core.write_bytes(b"MZ another build")
    paths.runtime_dir.mkdir(parents=True)
    paths.executable.write_bytes(b"damage")
    paths.embedding_model_dir.mkdir(parents=True)
    paths.embedding_model.write_bytes(b"model")
    assert repair._check_bge(False, lambda _: None) == {"state": "needsDownload"}
    assert paths.executable.read_bytes() == b"damage"
    core.write_bytes(b"MZ code" + archive + b"more code")
    assert repair._check_bge(allow_download, lambda _: None) == {"state": "restored"}
    assert paths.executable.read_bytes() == b"server"
    assert paths.runtime_archive.read_bytes() == archive
    assert [path.name for path in paths.runtime_archive.parent.glob("*.part")] == []


@pytest.mark.parametrize("has_model", [False, True])
def test_interrupted_runtime_swap_recovers_without_network_or_cache(bge, has_model):
    paths, _ = bge
    previous = paths.runtime_dir.with_name(paths.runtime_dir.name + ".previous")
    previous.mkdir(parents=True)
    (previous / "server.exe").write_bytes(b"server")
    (previous / "server.dll").write_bytes(b"library")
    if has_model:
        paths.embedding_model_dir.mkdir(parents=True)
        paths.embedding_model.write_bytes(b"model")
    assert repair._check_bge(False, lambda _: None)["state"] == (
        "restored" if has_model else "needsDownload"
    )
    assert repair._check_bge(False, lambda _: None)["state"] == (
        "healthy" if has_model else "needsDownload"
    )
    assert paths.executable.read_bytes() == b"server"
    assert not previous.exists()


def test_matching_model_needs_download_then_verifies_before_replacing(bge, monkeypatch):
    paths, archive = bge
    paths.runtime_dir.mkdir(parents=True)
    paths.runtime_archive.write_bytes(archive)
    paths.embedding_model_dir.mkdir(parents=True)
    paths.embedding_model.write_bytes(b"prior")
    assert repair._check_bge(False, lambda _: None) == {"state": "needsDownload"}
    assert paths.executable.read_bytes() == b"server"

    from contextlib import contextmanager

    transfers = []
    payloads = iter((b"wrong", b"wrong", b"model"))

    @contextmanager
    def stream(method, url, **_):
        transfers.append(url)
        yield httpx.Response(200, content=next(payloads), request=httpx.Request(method, url))

    monkeypatch.setattr(download.httpx, "stream", stream)
    with pytest.raises(install.EngineInstallError, match="integrity"):
        repair._check_bge(True, lambda _: None)
    assert paths.embedding_model.read_bytes() == b"prior"
    assert not paths.embedding_model.with_suffix(".gguf.part").exists()
    assert repair._check_bge(True, lambda _: None)["state"] == "restored"
    assert paths.embedding_model.read_bytes() == b"model"
    assert transfers == ["https://example.invalid/model.gguf"] * 3


def test_route_preserves_independent_results_and_honors_translation_intent(tmp_path, monkeypatch):
    core = Mock()
    core.request = AsyncMock(
        side_effect=[
            {"translation": {"state": "notInstalled"}, "acceleration": {"state": "notInstalled"}},
            {"translation": {"state": "needsDownload"}, "acceleration": {"state": "invalid"}},
            CoreClientError("Offline"),
            {"translation": {"state": "restored"}, "acceleration": {"state": "healthy"}},
        ]
    )
    monkeypatch.setattr(engine, "_core", lambda: core)
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "_repair_error", "")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(asset_repair, "check_ocr", AsyncMock(return_value={"state": "healthy"}))
    server = OverlayServer(AppConfig(), tmp_path / "config.toml", access_token=TEST_TOKEN)
    with studio_client(server) as client:
        for params, states in [
            ({}, ("notInstalled", "notInstalled")),
            ({"requireTranslation": True}, ("needsDownload", "failed")),
            ({"requireTranslation": True, "allowDownload": True}, ("failed", "failed")),
            ({"requireTranslation": True, "allowDownload": True}, ("restored", "healthy")),
        ]:
            response = client.post("/api/engine/repair", json=params)
            assert response.status_code == 200, response.text
            items = response.json()["components"]
            assert (items["translation"]["state"], items["acceleration"]["state"]) == states
            assert items["ocr"]["state"] == "healthy"
            assert items["matching"]["state"] == "notInstalled"
            assert core.request.await_args.args == (
                "checkRepair",
                {
                    "requireTranslation": params.get("requireTranslation", False),
                    "allowDownload": params.get("allowDownload", False),
                },
            )


async def test_repair_does_not_interrupt_active_work(tmp_path):
    server = OverlayServer(AppConfig(), tmp_path / "config.toml", access_token=TEST_TOKEN)
    controller = server.controller
    for attr in ("_prepare_owner", "_prefill_task", "_sync_task"):
        setattr(controller, attr, asyncio.current_task())
        with pytest.raises(RuntimeError):
            await controller.check_repair(False, False)
        setattr(controller, attr, None)
    with engine.setup_progress("busy"), pytest.raises(engine.EngineStartError, match="setup"):
        await controller.check_repair(False, False)


async def test_windows_pack_requires_the_current_language_and_verified_recognition(monkeypatch):
    monkeypatch.setattr(engine, "_install_job", None)
    monkeypatch.setattr(engine, "check_repair", AsyncMock(return_value={}))
    config = AppConfig(source_language="ko", ocr_language="ko-KR", ocr_engine="windows")
    probe = AsyncMock(
        side_effect=[
            {"state": "needsDownload", "detail": "ko-KR"},
            {"state": "failed", "detail": "Recognition failed"},
        ]
    )
    install_pack = AsyncMock(
        return_value={"installed": True, "message": "OCR language pack is installed."}
    )
    monkeypatch.setattr(asset_repair, "check_ocr", probe)
    monkeypatch.setattr(asset_repair, "install_ocr_language", install_pack)
    with pytest.raises(ValueError, match="language changed"):
        await asset_repair.repair_assets(config, False, False, "en-US")
    install_pack.assert_not_awaited()
    result = await asset_repair.repair_assets(config, False, False, "ko-KR")
    assert result["components"]["ocr"] == {"state": "failed", "detail": "Recognition failed"}
    install_pack.assert_awaited_once_with("ko-KR")


async def test_missing_korean_pack_and_native_probe_failure(monkeypatch):
    monkeypatch.setattr(ocr_maintenance.native_ocr, "available_languages", lambda **_: ["en-US"])
    monkeypatch.setattr(ocr_maintenance.native_ocr, "installed_packs", lambda **_: frozenset())
    automatic = await ocr_maintenance.check_ocr("ko-KR", "auto")
    assert automatic["state"] == "needsDownload" and automatic["pack"] == "korean"
    assert (await ocr_maintenance.check_ocr("ko-KR", "windows")) == {
        "state": "needsDownload",
        "detail": "ko-KR",
    }
    monkeypatch.setattr(
        ocr_maintenance.native_ocr,
        "recognize",
        AsyncMock(side_effect=CoreClientError("OCR could not start")),
    )
    assert await ocr_maintenance.check_ocr("en-US", "windows") == {
        "state": "failed",
        "detail": "OCR could not start",
    }


def test_session_failure_names_its_repair_action(tmp_path, monkeypatch):
    server = OverlayServer(AppConfig(), tmp_path / "config.toml", access_token=TEST_TOKEN)
    monkeypatch.setattr(
        server.controller,
        "prepare_session",
        AsyncMock(side_effect=TranslationError("Model missing")),
    )
    monkeypatch.setattr(
        server.controller,
        "start_session",
        AsyncMock(side_effect=OcrUnavailableError("Pack missing")),
    )
    with studio_client(server) as client:
        for route, data, component in [
            ("prepare", {"mode": "ocr_fallback"}, "translation"),
            ("start", {}, "ocr"),
        ]:
            response = client.post(f"/api/session/{route}", json=data)
            assert response.is_error and response.headers["X-Meowcal-Repair"] == component
