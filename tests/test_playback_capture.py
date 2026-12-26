import asyncio
import threading
from unittest.mock import MagicMock

import pytest
from PIL import Image

import meocosub2.playback_capture as capture
from meocosub2.audio_observation import AudioObservation, AudioSession
from meocosub2.media_observation import PAUSED, MediaSession, WindowIdentity
from meocosub2.player_window import PlayerWindow, VisualContext
from meocosub2.timeline import PlaybackState


@pytest.mark.asyncio
async def test_reselecting_ocr_inside_the_same_player_invalidates_projection(monkeypatch):
    player = PlayerWindow(11, (0, 0, 640, 480))
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: [AudioSession(11, 1, 0.5)])
    probe = capture.PlaybackCapture()

    def grab(_):
        return Image.new("RGB", (640, 480), "blue")

    _, first = await probe.capture(grab, (50, 400, 400, 60), 0)
    assert first is PlaybackState.ADVANCING
    frame, changed = await probe.capture(grab, (100, 400, 400, 60), 0.4)
    assert frame.size == (400, 60)
    assert changed is PlaybackState.INVALIDATED
    _, resumed = await probe.capture(grab, (100, 400, 400, 60), 0.8)
    assert resumed is PlaybackState.ADVANCING


@pytest.mark.asyncio
async def test_one_player_capture_supplies_motion_and_the_unchanged_ocr_rectangle(monkeypatch):
    player = PlayerWindow(11, (-640, 0, 640, 480))
    region = (-600, 400, 400, 60)
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: [AudioSession(11, 1, 0)])
    image = Image.new("RGB", (640, 480), "blue")
    grab = MagicMock(return_value=image)
    observer = MagicMock()
    observer.observe.return_value = PlaybackState.ADVANCING
    frame, state = await capture.PlaybackCapture(observer).capture(grab, region, 0)
    grab.assert_called_once_with(player.region)
    assert frame.size == (400, 60) and frame.getpixel((0, 0)) == (0, 0, 255)
    assert state is PlaybackState.ADVANCING
    assert observer.observe.call_args.args == (
        image,
        player.region,
        0,
        AudioObservation(11, True, 0),
        11,
    )


@pytest.mark.asyncio
async def test_a_strip_that_changes_size_during_the_grab_is_covered_in_both(monkeypatch):
    player = PlayerWindow(11, (0, 0, 640, 480))
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: [])
    small, large = (100, 100, 400, 60), (100, 60, 400, 100)
    places = [frozenset({small}), frozenset({large})]
    monkeypatch.setattr(capture, "captured_windows", lambda: places.pop(0))
    observer = MagicMock()
    observer.observe.return_value = PlaybackState.UNCERTAIN
    image = Image.new("RGB", (640, 480))
    await capture.PlaybackCapture(observer).capture(lambda _: image, (50, 400, 400, 60), 0)
    assert observer.observe.call_args.kwargs["covered"] == {small, large}


@pytest.mark.asyncio
async def test_unattributed_capture_keeps_the_selected_rectangle_and_does_not_read_audio(
    monkeypatch,
):
    monkeypatch.setattr(capture, "find_player_window", lambda _: None)
    monkeypatch.setattr(capture, "find_visual_context", lambda _: None)
    reader = MagicMock(side_effect=AssertionError("must not read system audio"))
    monkeypatch.setattr(capture, "read_audio_sessions", reader)
    image = Image.new("RGB", (400, 60))
    grab, observer = MagicMock(return_value=image), MagicMock()
    region = (0, 0, 400, 60)
    frame, _ = await capture.PlaybackCapture(observer).capture(grab, region, 0)
    assert frame is image
    grab.assert_called_once_with(region)
    assert observer.observe.call_args.args[3:] == (None, None)
    reader.assert_not_called()


@pytest.mark.asyncio
async def test_audio_cache_is_bounded_and_cannot_follow_an_old_player(monkeypatch):
    now = 0.0
    player = PlayerWindow(11, (0, 0, 640, 480))
    monkeypatch.setattr(capture, "monotonic", lambda: now)
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    reader = MagicMock(return_value=[AudioSession(11, 1, 0.5)])
    monkeypatch.setattr(capture, "read_audio_sessions", reader)
    observer = MagicMock()
    probe = capture.PlaybackCapture(observer)

    def grab(_):
        return Image.new("RGB", (640, 480))

    await probe.capture(grab, player.region, now)
    now = 0.1
    await probe.capture(grab, player.region, now)
    assert reader.call_count == 1
    player = PlayerWindow(12, player.region)
    await probe.capture(grab, player.region, now)
    assert reader.call_count == 2
    assert observer.observe.call_args.args[3:] == (None, 12)
    now = 0.6
    reader.return_value = None
    await probe.capture(grab, player.region, now)
    assert observer.observe.call_args.args[3] is None


@pytest.mark.asyncio
async def test_browser_geometry_supplies_nearby_pixels_and_weak_audio_only(monkeypatch):
    context = VisualContext(11, (-600, 100, 640, 360))
    monkeypatch.setattr(capture, "find_player_window", lambda _: None)
    monkeypatch.setattr(capture, "find_visual_context", lambda _: context)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: [AudioSession(12, 1, 0.5)])
    observer = MagicMock()
    image = Image.new("RGB", (640, 360), "blue")
    grab = MagicMock(return_value=image)
    frame, _ = await capture.PlaybackCapture(observer).capture(grab, (-600, 400, 640, 60), 0)
    grab.assert_called_once_with(context.region)
    assert frame.size == (640, 60)
    assert observer.observe.call_args.args[3:] == (AudioObservation(0, True, 0.5, False), 11)


@pytest.mark.asyncio
async def test_audio_deadline_returns_unknown_for_a_reader_that_does_not_complete(monkeypatch):
    async def hung_reader(*_):
        await asyncio.Future()

    monkeypatch.setattr(capture.asyncio, "to_thread", hung_reader)
    monkeypatch.setattr(capture, "AUDIO_TIMEOUT_S", 0.01)
    probe = capture.PlaybackCapture()
    assert await probe._read_audio(PlayerWindow(11, (0, 0, 640, 480)), 0) is None


@pytest.mark.asyncio
async def test_an_outstanding_audio_reader_prevents_more_workers(monkeypatch):
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    count = 0
    now = 0.0

    def read():
        nonlocal count
        count += 1
        started.set()
        release.wait()
        finished.set()
        return []

    player = PlayerWindow(11, (0, 0, 640, 480))
    monkeypatch.setattr(capture, "monotonic", lambda: now)
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    monkeypatch.setattr(capture, "read_audio_sessions", read)
    observer = MagicMock()
    probe = capture.PlaybackCapture(observer)
    worker = threading.Thread(target=probe._sample_audio, args=(player.process_id,))
    worker.start()
    try:
        assert await asyncio.to_thread(started.wait, 2)
        for now in (0.0, 0.6, 1.2):
            await probe.capture(lambda _: Image.new("RGB", (640, 480)), player.region, now)
            assert observer.observe.call_args.args[3] is None
        assert count == 1
    finally:
        release.set()
        await asyncio.to_thread(worker.join, 2)
        assert finished.is_set() and not worker.is_alive()


@pytest.mark.asyncio
async def test_failed_capture_resets_observation_and_reports_capture_failure(monkeypatch):
    monkeypatch.setattr(capture, "find_player_window", lambda _: None)
    observer = MagicMock()
    probe = capture.PlaybackCapture(observer)
    grab = MagicMock(side_effect=OSError("display lost"))
    with pytest.raises(capture.PlaybackCaptureError):
        await probe.capture(grab, (0, 0, 640, 480), 0)
    observer.reset.assert_called_once()


@pytest.mark.asyncio
async def test_the_player_report_of_the_captured_browser_window_reaches_the_observer(monkeypatch):
    now = 0.0
    context = VisualContext(11, (0, 0, 640, 360), 77)
    window = WindowIdentity("Chrome", "Rainfall - Google Chrome")
    monkeypatch.setattr(capture, "monotonic", lambda: now)
    monkeypatch.setattr(capture, "find_player_window", lambda _: None)
    monkeypatch.setattr(capture, "find_visual_context", lambda _: context)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: None)
    reader = MagicMock(return_value=(window, [MediaSession("Chrome", "Rainfall", PAUSED)]))
    monkeypatch.setattr(capture, "read_media", reader)
    observer = MagicMock()
    probe = capture.PlaybackCapture(observer)

    async def report():
        await probe.capture(lambda _: Image.new("RGB", (640, 360)), (0, 300, 640, 60), now)
        return observer.observe.call_args.kwargs["playing"]

    assert await report() is False
    reader.assert_called_once_with(77)
    now = 0.1
    await report()
    assert reader.call_count == 1
    now, reader.return_value = 0.6, None
    assert await report() is None


@pytest.mark.asyncio
async def test_a_desktop_player_is_not_asked_for_its_report(monkeypatch):
    player = PlayerWindow(11, (0, 0, 640, 480))
    monkeypatch.setattr(capture, "find_player_window", lambda _: player)
    monkeypatch.setattr(capture, "read_audio_sessions", lambda: [AudioSession(11, 1, 0.5)])
    reader = MagicMock(side_effect=AssertionError("its own sound is already attributed"))
    monkeypatch.setattr(capture, "read_media", reader)
    probe = capture.PlaybackCapture()
    await probe.capture(lambda _: Image.new("RGB", (640, 480)), player.region, 0)
    reader.assert_not_called()


@pytest.mark.asyncio
async def test_a_hung_player_report_does_not_hold_up_the_frame_or_pile_up_readers(monkeypatch):
    release, calls = threading.Event(), []

    def hung(_window):
        calls.append(1)
        release.wait(5)

    monkeypatch.setattr(capture, "read_media", hung)
    monkeypatch.setattr(capture, "MEDIA_TIMEOUT_S", 0.01)
    probe = capture.PlaybackCapture()
    context = VisualContext(11, (0, 0, 640, 360), 77)
    try:
        assert await probe._read_playing(context) is None
        assert await probe._read_playing(context) is None
        assert len(calls) == 1
    finally:
        release.set()
