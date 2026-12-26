import asyncio
import threading
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from meocosub2 import engine, native_ocr
from meocosub2.core_client import CoreError
from meocosub2.engine import idle
from tests import test_core_client
from tests.test_controller import _prepare_pair_with_a_gap
from tests.test_core_client import client_factory as client_factory


class Alarm:
    def __init__(self, clock, delay, callback):
        self.clock = clock
        self.when = clock.now + delay
        self.callback = callback
        self.cancelled = False

    def start(self):
        self.clock.timers.append(self)
        self.clock.armed.set()

    def cancel(self):
        self.cancelled = True


class Clock:
    def __init__(self):
        self.now = 0
        self.timers = []
        self.armed = threading.Event()

    def timer(self, delay, callback):
        return Alarm(self, delay, callback)

    def advance(self, seconds):
        self.now += seconds
        for timer in self.timers.copy():
            if timer.when <= self.now and not timer.cancelled:
                self.timers.remove(timer)
                timer.callback()


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(idle, "monotonic", lambda: clock.now)
    monkeypatch.setattr(idle, "Timer", clock.timer)
    return clock


@pytest.fixture
def transport(monkeypatch, client_factory, tmp_path):
    def install(handler):
        _, processes = client_factory(handler)
        monkeypatch.setattr(engine, "_client", None)
        monkeypatch.setattr(engine, "_idle", idle.TranslationIdle(engine._release_translation))
        monkeypatch.setattr(engine, "_released_ready", False)
        monkeypatch.setattr(engine, "_ready_generation", None)
        monkeypatch.setattr(engine, "_repair_error", "")
        monkeypatch.setattr(engine, "_install_job", None)
        monkeypatch.setattr(engine, "resolve_core_executable", lambda: tmp_path / "fake-core.exe")
        return processes

    return install


def reply(process, frame):
    method = frame["method"]
    if method == "ready":
        process.warm = True
    process.send(frame["id"], result={"installed": True, "ready": getattr(process, "warm", False)})


@pytest.mark.asyncio
async def test_idle_closes_only_translation_and_old_reference_queries_live_disk_status(
    clock, transport, monkeypatch
):
    processes = transport(reply)
    ocr = Mock()
    bge = Mock()
    monkeypatch.setattr(native_ocr, "shutdown", ocr)
    monkeypatch.setattr(engine.embedding_runtime, "shutdown", bge)

    await engine.ensure_ready()
    prior = engine._core()
    clock.advance(299)
    assert engine.status().ready
    clock.advance(1)
    assert not processes[0].alive
    assert ocr.call_count == bge.call_count == 0
    assert engine.translation_was_released()

    assert prior.request_sync("status", {}, timeout_s=1)["ready"] is False
    assert engine.status().phase == "idle"
    clock.advance(301)
    assert [frame["method"] for frame in processes[1].frames] == ["hello", "status", "status"]
    await engine.complete({"messages": []}, 1)
    assert len(processes) == 2
    assert [frame["method"] for frame in processes[1].frames][-2:] == ["ready", "complete"]
    assert not engine.translation_was_released()
    engine.shutdown()
    assert not processes[1].alive
    ocr.assert_called_once_with()
    bge.assert_called_once_with()
    clock.advance(300)
    assert len(processes) == 2


@pytest.mark.asyncio
async def test_cancelled_completion_protects_worker_until_response_drains(clock, transport):
    started = threading.Event()

    def handler(process, frame):
        if frame["method"] == "complete":
            started.set()
        else:
            reply(process, frame)

    processes = transport(handler)
    task = asyncio.create_task(engine.complete({"messages": []}, 4))
    assert await asyncio.to_thread(started.wait, 2)
    clock.armed.clear()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    clock.advance(600)
    assert processes[0].alive
    processes[0].send(processes[0].frames[-1]["id"], result={"choices": []})
    assert await asyncio.to_thread(clock.armed.wait, 2)
    clock.advance(299)
    assert processes[0].alive
    clock.advance(1)
    assert not processes[0].alive


@pytest.mark.asyncio
async def test_prepare_prefill_playback_and_restart_keep_worker_until_final_stop(
    clock, tmp_path, mocker, monkeypatch
):
    closed = Mock()
    monkeypatch.setattr(engine, "_idle", idle.TranslationIdle(closed))
    filling, playing = asyncio.Event(), asyncio.Event()

    async def hold(event, *args, **kwargs):
        event.set()
        await asyncio.Event().wait()

    mocker.patch(
        "meocosub2.overlay.controller.fill_before_the_session", lambda *args: hold(filling, *args)
    )
    mocker.patch(
        "meocosub2.overlay.live_session.run_session_loop",
        lambda *args, **kwargs: hold(playing, *args, **kwargs),
    )
    mocker.patch(
        "meocosub2.overlay.controller.prepare_ocr",
        return_value=SimpleNamespace(
            warning_message="",
            engine="windows",
            available=True,
        ),
    )
    controller = await _prepare_pair_with_a_gap(tmp_path, mocker)
    await asyncio.wait_for(filling.wait(), 1)
    clock.advance(600)
    controller.config = replace(controller.config, capture_region=[0, 0, 100, 100])
    await controller.start_session()
    await asyncio.wait_for(playing.wait(), 1)
    clock.advance(600)
    await controller.stop_session()
    clock.advance(299)
    playing.clear()
    await controller.start_session()
    await asyncio.wait_for(playing.wait(), 1)
    clock.advance(1)
    await controller.stop_session()
    closed.assert_not_called()
    clock.advance(300)
    closed.assert_called_once_with()


def test_passive_reader_finishes_at_deadline_without_renewing(clock):
    closed = Mock()
    lifetime = idle.TranslationIdle(closed)
    with lifetime.request("configureAutomatic", 1):
        clock.advance(800)
        closed.assert_not_called()
    clock.advance(299)
    with lifetime.request("status", 1):
        clock.advance(2)
        closed.assert_not_called()
    clock.advance(0)
    closed.assert_called_once_with()


@pytest.mark.asyncio
async def test_stop_during_committed_close_cancels_start_and_next_start_warms_before_capture(
    clock, transport, tmp_path, mocker
):
    from tests.test_subtitle_editor import editor_server

    closing = threading.Event()

    def handler(process, frame):
        if frame["method"] == "shutdown" and not closing.is_set():
            closing.set()
        else:
            reply(process, frame)

    processes = transport(handler)
    controller = editor_server(tmp_path).controller
    mocker.patch(
        "meocosub2.overlay.controller.prepare_ocr",
        return_value=SimpleNamespace(warning_message="", engine="windows", available=True),
    )
    running = asyncio.Event()

    async def capture(*args, **kwargs):
        assert getattr(processes[-1], "warm", False)
        running.set()
        await asyncio.Event().wait()

    mocker.patch("meocosub2.overlay.live_session.run_session_loop", capture)
    await engine.ensure_ready()
    pending_close = asyncio.create_task(asyncio.to_thread(clock.advance, 300))
    assert await asyncio.to_thread(closing.wait, 2)
    from meocosub2.core_protocol import CoreTimeoutError

    with pytest.raises(CoreTimeoutError, match="idle shutdown"):
        await asyncio.to_thread(engine._core().request_sync, "status", {}, timeout_s=0.01)
    pending_start = asyncio.create_task(controller.start_session("initial"))
    pending_status = asyncio.create_task(asyncio.to_thread(engine.status))
    await asyncio.sleep(0)
    await controller.stop_session()
    processes[0].send(processes[0].frames[-1]["id"], result={})
    await asyncio.wait_for(pending_close, 2)
    with pytest.raises(ValueError, match="Subtitles changed"):
        await asyncio.wait_for(pending_start, 2)
    assert (await asyncio.wait_for(pending_status, 2)).phase == "idle"
    assert [frame["method"] for frame in processes[1].frames] == ["hello", "status"]
    await controller.start_session("initial")
    await asyncio.wait_for(running.wait(), 2)
    await controller.stop_session()


async def test_idle_after_deep_repair_forces_prepared_session_to_restore_translation(
    clock, transport, monkeypatch, tmp_path
):
    def respond(process, frame):
        if frame["method"] == "checkRepair":
            process.warm = True
            process.send(
                frame["id"],
                result={
                    "translation": {"state": "healthy"},
                    "acceleration": {"state": "notInstalled"},
                },
            )
        else:
            reply(process, frame)

    processes = transport(respond)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with engine.setup_progress("Checking") as job:
        result = await engine.check_repair(False, False, job)
    assert result["translation"]["state"] == "healthy"
    await engine.ensure_ready()
    assert [frame["method"] for frame in processes[0].frames] == ["hello", "checkRepair"]
    clock.advance(301)
    assert engine.translation_was_released()
    await engine.ensure_ready()
    assert processes[1].warm
    engine.shutdown()


@pytest.mark.parametrize("failed", [False, True])
async def test_the_next_start_loads_translation_again_after_a_recalibration(
    clock, transport, monkeypatch, failed
):
    advertised = test_core_client.CORE_CAPABILITIES | {"automaticProfile"}
    monkeypatch.setattr(test_core_client, "CORE_CAPABILITIES", advertised)

    def respond(process, frame):
        if frame["method"] != "configureAutomatic":
            reply(process, frame)
        elif failed:
            process.warm = False
            process.send(frame["id"], error={"code": "CALIBRATION", "message": "Trial failed"})
        else:
            process.warm = True
            process.send(frame["id"], result={"selected": "cpu"})

    processes = transport(respond)
    await engine.ensure_ready()
    if failed:
        with pytest.raises(CoreError, match="Trial failed"):
            await engine.automatic_profile("calibrate")
    else:
        await engine.automatic_profile("calibrate")
        clock.advance(301)
        assert not processes[0].alive
    assert engine.translation_was_released()
    engine.shutdown()
