"""Work a session needs starts at the source pick, and the card waits only for its files."""

import asyncio
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from meocosub2.core_client import CoreClientError
from meocosub2.engine import EngineInstallError
from tests.test_bilingual_session import BILINGUAL_SRT
from tests.test_controller import _pair_controller, _srt

PAIR = ("subtitle_pair", "match-1", "result-1", "result-2")


def _controller(tmp_path: Path, mocker, *targets: dict, source_srt: str = _srt("s0", "s1")):
    """A source and target files from SubDL, best match first unless a test says otherwise."""
    controller, warm, download = _pair_controller(tmp_path, mocker, source_srt, _srt("t0"))
    source, target = controller._search_catalog.results
    offered = [
        replace(
            target,
            **{
                "result_id": f"result-{number}",
                "file_name": f"target-{number}.srt",
                "provider": "subdl",
                "match_score": 100.0 - number,
                **fields,
            },
        )
        for number, fields in enumerate(targets or ({},), start=2)
    ]
    controller._search_catalog.results[:] = [source, *offered]
    for entry in offered:
        (tmp_path / entry.file_name).write_text(_srt("t0"), encoding="utf-8")
    download.side_effect = lambda entry: tmp_path / entry.file_name
    return controller, warm, download


def _downloaded(download) -> list[str]:
    return [call.args[0].result_id for call in download.await_args_list]


def _blocked_engine(warm) -> asyncio.Event:
    release = asyncio.Event()

    async def start() -> None:
        await release.wait()

    warm.side_effect = start
    return release


def _allow_start(controller, mocker) -> None:
    mocker.patch(
        "meocosub2.overlay.controller.prepare_ocr",
        return_value=SimpleNamespace(warning_message="", engine="windows", available=True),
    )
    mocker.patch.object(controller, "_run_sync_loop", new=AsyncMock())
    controller.config = replace(controller.config, capture_region=[0, 0, 100, 100])


async def test_a_target_file_is_ready_while_the_engine_is_still_starting(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    release = _blocked_engine(warm)
    await asyncio.wait_for(controller.prepare_session(*PAIR), 2)
    state = controller.state_snapshot()
    assert state["status"] == "idle"
    assert state["progress"]["stage"] == "ready"
    assert state["gap_fill"] == {"filled": 0, "total": 1, "active": True}
    release.set()
    await controller.shutdown()


async def test_local_translation_still_waits_for_the_engine(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    release = _blocked_engine(warm)
    preparing = asyncio.create_task(controller.prepare_session(*PAIR[:3]))
    await asyncio.sleep(0.05)
    assert not preparing.done()
    release.set()
    assert (await asyncio.wait_for(preparing, 2))["used_translation"] is True
    await controller.shutdown()


async def test_the_source_pick_starts_the_engine_once_for_the_session(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    mocker.patch("meocosub2.overlay.controller.fill_before_the_session", AsyncMock())
    release = _blocked_engine(warm)
    await controller.inspect_source("result-1", "match-1")
    await asyncio.sleep(0)
    assert warm.await_count == 1
    await controller.prepare_session(*PAIR)
    release.set()
    await asyncio.gather(controller._engine_check, controller._prefill_task)
    assert warm.await_count == 1
    await controller.shutdown()


@pytest.mark.parametrize(
    "error, warning",
    [
        (EngineInstallError("Local translation is not installed yet."), "not installed"),
        (CoreClientError("The bundled Meowcal Core executable is missing."), "is missing"),
    ],
)
async def test_an_engine_that_cannot_start_says_so_on_the_card(tmp_path, mocker, error, warning):
    controller, warm, _ = _controller(tmp_path, mocker)
    fill = mocker.patch("meocosub2.overlay.controller.fill_before_the_session", AsyncMock())
    warm.side_effect = error
    await controller.prepare_session(*PAIR)
    await asyncio.gather(controller._engine_check, controller._prefill_task)
    state = controller.state_snapshot()
    assert warning in state["warning_message"]
    assert state["gap_fill"] is None
    assert warm.await_count == 1
    fill.assert_not_awaited()


async def test_the_recommended_targets_arrive_while_the_viewer_reads_the_list(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, *[{}] * 5)
    await controller.inspect_source("result-1", "match-1")
    await asyncio.sleep(0)
    assert _downloaded(download) == ["result-1", "result-2", "result-3", "result-4"]
    await controller.prepare_session(*PAIR)
    await controller._stop_prefill()
    assert _downloaded(download).count("result-2") == 1


async def test_early_downloads_leave_a_small_daily_allowance_alone(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, {"provider": "opensubtitles"}, {})
    await controller.inspect_source("result-1", "match-1")
    await asyncio.sleep(0)
    assert _downloaded(download) == ["result-1", "result-3"]


async def test_a_source_with_its_own_translation_fetches_no_targets(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, source_srt=BILINGUAL_SRT)
    assert (await controller.inspect_source("result-1", "match-1"))["carriesTranslation"]
    await asyncio.sleep(0)
    assert _downloaded(download) == ["result-1"]


async def test_the_source_and_target_download_together(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker)
    both = asyncio.Barrier(2)

    async def together(entry) -> Path:
        await both.wait()
        return tmp_path / entry.file_name

    download.side_effect = together
    await asyncio.wait_for(controller.prepare_session(*PAIR), 2)
    await controller._stop_prefill()


async def test_the_comparison_does_not_hold_the_card(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, {}, {})
    (tmp_path / "target-3.srt").write_text(_srt("t0", "t1"), encoding="utf-8")
    release = asyncio.Event()

    async def slow_rival(entry) -> Path:
        if entry.result_id == "result-3":
            await release.wait()
        return tmp_path / entry.file_name

    download.side_effect = slow_rival
    prepared = await asyncio.wait_for(controller.prepare_session(*PAIR), 2)
    assert [entry["result_id"] for entry in prepared["target_alignment"]] == ["result-2"]
    release.set()
    await controller._comparison
    session = controller.state_snapshot()["prepared_session"]
    assert session["session_id"] == prepared["session_id"]
    assert [entry["result_id"] for entry in session["target_alignment"]] == ["result-3", "result-2"]


async def test_a_target_that_answers_every_line_is_not_compared(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, {}, {}, source_srt=_srt("s0"))
    await controller.prepare_session(*PAIR)
    await controller._comparison
    assert _downloaded(download) == ["result-1", "result-2"]


async def test_another_pick_drops_the_comparison_of_the_last_one(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, {}, {})
    release = asyncio.Event()

    async def slow_rival(entry) -> Path:
        if entry.result_id == "result-3":
            await release.wait()
        return tmp_path / entry.file_name

    download.side_effect = slow_rival
    await controller.prepare_session(*PAIR)
    first = controller._comparison
    own = await controller.prepare_session(*PAIR[:3])
    await asyncio.wait({first}, timeout=1)
    assert first.cancelled()
    release.set()
    await controller._comparison
    session = controller.state_snapshot()["prepared_session"]
    assert (session["session_id"], session["target_alignment"]) == (own["session_id"], [])


@pytest.mark.parametrize("interrupted", [False, True])
async def test_start_waits_for_an_engine_that_is_not_up_yet(tmp_path, mocker, interrupted):
    controller, warm, _ = _controller(tmp_path, mocker)
    release = _blocked_engine(warm)
    session = await controller.prepare_session(*PAIR)
    if interrupted:
        async with controller._exclusive_setup("busy"):
            pass
    _allow_start(controller, mocker)
    starting = asyncio.create_task(controller.start_session(session["session_id"]))
    await asyncio.sleep(0.05)
    assert not starting.done()
    release.set()
    assert await asyncio.wait_for(starting, 2) == {"status": "running"}
    await controller.shutdown()


async def test_setup_ends_an_early_engine_start_before_it_changes_the_engine(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    _blocked_engine(warm)
    await controller.inspect_source("result-1", "match-1")
    starting = controller._warmup.start()
    async with controller._exclusive_setup("busy"):
        assert starting.cancelled()
        await controller.inspect_source("result-1", "match-1")
        assert warm.await_count == 1


@pytest.mark.parametrize("finishes", [False, True])
async def test_setup_as_the_session_becomes_ready_leaves_the_engine_alone(
    tmp_path, mocker, finishes
):
    controller, warm, _ = _controller(tmp_path, mocker)
    _blocked_engine(warm)
    done = asyncio.Event()

    async def set_up() -> None:
        async with controller._exclusive_setup("busy"):
            if not finishes:
                await done.wait()

    async def setup_on_ready(event, payload) -> None:
        nonlocal setup
        if event == "progress" and payload["progress"]["stage"] == "ready" and setup is None:
            setup = asyncio.create_task(set_up())
            await asyncio.sleep(0.05)

    setup = None
    controller._emit_app_event = setup_on_ready
    await asyncio.wait_for(controller.prepare_session(*PAIR), 2)
    await asyncio.sleep(0)
    assert warm.await_count == 1
    assert controller.state_snapshot()["gap_fill"] is None
    done.set()
    await setup


@pytest.mark.parametrize("remaining, spends", [(2, False), (3, True), (None, True)])
async def test_the_comparison_checks_the_allowance_before_each_file(
    tmp_path, mocker, remaining, spends
):
    controller, _, download = _controller(tmp_path, mocker, {}, {}, {})
    counts = iter([remaining, 1])
    mocker.patch.object(
        controller._aggregator, "downloads_remaining", side_effect=lambda _: next(counts)
    )
    await controller.prepare_session(*PAIR)
    await controller._comparison
    assert _downloaded(download)[2:] == (["result-3"] if spends else [])


async def test_a_new_search_does_not_wait_for_the_last_comparison(tmp_path, mocker):
    controller, _, download = _controller(tmp_path, mocker, {}, {}, {})
    asked = asyncio.Event()

    async def stuck_rivals(entry) -> Path:
        if entry.result_id not in PAIR:
            asked.set()
            await asyncio.Event().wait()
        return tmp_path / entry.file_name

    download.side_effect = stuck_rivals
    await controller.prepare_session(*PAIR)
    await asyncio.wait_for(asked.wait(), 2)
    comparison = controller._comparison
    controller._clear_search_state()
    await asyncio.wait({comparison}, timeout=1)
    assert comparison.cancelled()
    assert _downloaded(download) == ["result-1", "result-2", "result-3"]


async def test_the_engine_warning_outlasts_a_start_that_was_stopped(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    fail = asyncio.Event()

    async def fail_later() -> None:
        await fail.wait()
        raise EngineInstallError("Local translation is not installed yet.")

    warm.side_effect = fail_later
    _allow_start(controller, mocker)
    session = await controller.prepare_session(*PAIR)
    starting = asyncio.create_task(controller.start_session(session["session_id"]))
    await asyncio.sleep(0.05)
    await controller.stop_session()
    fail.set()
    with pytest.raises(ValueError, match="Subtitles changed"):
        await asyncio.wait_for(starting, 2)
    await controller._engine_check
    assert controller.state_snapshot()["warning_message"].count("not installed") == 1


async def test_setup_ends_the_engine_start_that_start_is_waiting_for(tmp_path, mocker):
    controller, warm, _ = _controller(tmp_path, mocker)
    _blocked_engine(warm)
    _allow_start(controller, mocker)
    session = await controller.prepare_session(*PAIR)
    starting = asyncio.create_task(controller.start_session(session["session_id"]))
    await asyncio.sleep(0.05)
    async with controller._exclusive_setup("busy"):
        with pytest.raises(RuntimeError, match="acceleration setup"):
            await asyncio.wait_for(starting, 2)
        assert warm.await_count == 1
