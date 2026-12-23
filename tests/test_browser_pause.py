"""A browser's still or dark picture, told apart from a pause by sound and its report."""

import pytest
from PIL import Image, ImageChops

from meocosub2.audio_observation import AudioObservation
from meocosub2.playback_observation import PlaybackObserver
from meocosub2.sound_trust import CARRY_S
from meocosub2.timeline import PlaybackState, PlaybackTimeline

REGION = (0, 0, 640, 240)
STEP_S = 0.4
POLL_S = 0.5
PATTERN = Image.frombytes(
    "L",
    (640, 240),
    bytes(64 + ((x // 7 + y // 7) % 2) * 48 for y in range(240) for x in range(640)),
)
BLACK = Image.new("L", (640, 240))


class Viewing:
    """Feeds one observer and clock, and knows where the video really is."""

    def __init__(self, *, reports: bool):
        self.reports = reports
        self.observer, self.timeline = PlaybackObserver(), PlaybackTimeline()
        assert self.timeline.accepts(600_000, 0, 100, now=0)
        self.now, self.true_ms, self.offset = 0.0, 600_000.0, 0
        self.polled = -POLL_S
        self.states = []
        self.mouth = False

    def watch(self, seconds, picture, *, sound, playing=True, report=None):
        self.states = []
        for _ in range(round(seconds / STEP_S)):
            if picture == "moving":
                self.offset += 5
            if picture == "talking":
                self.mouth = not self.mouth
            image = BLACK if picture == "black" else ImageChops.offset(PATTERN, self.offset, 0)
            if self.mouth:
                image = image.copy()
                image.paste(200, (300, 60, 340, 80))
            if self.now - self.polled >= POLL_S:
                self.polled = self.now
                self.audio = AudioObservation(0, True, 0.3, False) if sound else None
                self.report = (playing if report is None else report) if self.reports else None
            state = self.observer.observe(
                image, REGION, self.now, self.audio, 1, playing=self.report
            )
            self.timeline.observe_playback(state, self.now, self.observer.state_since)
            self.states.append(state)
            self.error = self._error()
            self.now += STEP_S
            self.true_ms += STEP_S * 1000 if playing else 0
        return self

    def _error(self):
        position = self.timeline.position_ms(self.now)
        return None if position is None else abs(position - self.true_ms)


@pytest.fixture(params=[True, False], ids=["reported", "unreported"])
def viewing(request):
    return Viewing(reports=request.param).watch(20, "moving", sound=True)


@pytest.mark.parametrize("picture", ["still", "black"])
def test_sound_that_followed_the_video_carries_an_unmoving_picture(viewing, picture):
    viewing.watch(12, picture, sound=True)
    assert set(viewing.states) == {PlaybackState.ADVANCING}
    viewing.watch(4, "moving", sound=True)
    assert viewing.error < 50


def test_picture_and_sound_ending_together_is_a_pause(viewing):
    viewing.watch(30, "still", sound=False, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    assert viewing.error < 50
    viewing.watch(4, "moving", sound=True)
    assert viewing.error < 50


def test_music_elsewhere_is_found_out_and_the_pause_is_dated_from_the_picture(viewing):
    viewing.watch(30, "still", sound=True, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    assert viewing.error < 50
    viewing.watch(20, "moving", sound=True)
    assert viewing.error < 50
    # The second pause does not have to wait for that lesson again.
    viewing.watch(3.2, "still", sound=True, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    assert viewing.error < 50


def test_unowned_sound_carries_an_unmoving_picture_only_for_a_bounded_time():
    viewing = Viewing(reports=False).watch(20, "moving", sound=True)
    viewing.watch(CARRY_S - 1, "still", sound=True)
    assert PlaybackState.STOPPED not in viewing.states
    viewing.watch(3, "still", sound=True)
    assert viewing.states[-1] is PlaybackState.STOPPED


def test_small_movements_with_sound_keep_playing_and_silence_over_them_does_not():
    viewing = Viewing(reports=False).watch(4, "moving", sound=True)
    viewing.watch(40, "talking", sound=True)
    assert set(viewing.states) == {PlaybackState.ADVANCING}
    assert viewing.error < 50
    viewing.watch(12, "talking", sound=False)
    assert PlaybackState.ADVANCING not in viewing.states[-10:]


def test_sound_that_never_ran_with_motion_carries_nothing():
    viewing = Viewing(reports=False).watch(4, "still", sound=True, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED


def test_one_notification_does_not_restart_a_paused_video():
    viewing = Viewing(reports=False).watch(20, "moving", sound=True)
    viewing.watch(10, "still", sound=False, playing=False)
    viewing.watch(1.2, "still", sound=True, playing=False)
    viewing.watch(10, "still", sound=False, playing=False)
    assert set(viewing.states) == {PlaybackState.STOPPED}
    assert viewing.error < 50


def test_returning_sound_restarts_a_still_scene_without_charging_the_pause_twice():
    viewing = Viewing(reports=False).watch(20, "moving", sound=True)
    viewing.watch(10, "still", sound=False, playing=False)
    viewing.watch(6, "still", sound=True)
    assert viewing.states[-1] is PlaybackState.ADVANCING
    viewing.watch(10, "still", sound=False, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    # The sound and the picture are sampled at most one poll apart.
    assert viewing.error < 1000


def test_a_reported_pause_holds_the_clock_on_a_black_picture():
    viewing = Viewing(reports=True).watch(20, "moving", sound=True)
    viewing.watch(8, "black", sound=False)
    assert set(viewing.states) == {PlaybackState.ADVANCING}
    viewing.watch(30, "black", sound=False, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    viewing.watch(4, "black", sound=False)
    viewing.watch(4, "moving", sound=True)
    assert viewing.error <= 1000


def test_a_frozen_silent_picture_stays_a_pause_whatever_the_page_claims():
    # A site that publishes its own position hides that the video ran dry.
    viewing = Viewing(reports=True).watch(20, "moving", sound=True)
    viewing.watch(10, "still", sound=False, playing=False, report=True)
    assert viewing.states[-1] is PlaybackState.STOPPED
    assert viewing.error < 50


def test_a_muted_video_reported_as_playing_keeps_its_still_scenes():
    viewing = Viewing(reports=True).watch(20, "moving", sound=False)
    viewing.watch(10, "still", sound=False)
    assert set(viewing.states) == {PlaybackState.ADVANCING}
    viewing.watch(10, "still", sound=False, playing=False)
    assert viewing.states[-1] is PlaybackState.STOPPED
    # Reports are polled, and a still picture cannot date the pause any closer.
    assert viewing.error <= 1000


def test_moving_picture_outweighs_a_reported_pause():
    viewing = Viewing(reports=True).watch(20, "moving", sound=True, report=False)
    assert viewing.states[-1] is PlaybackState.ADVANCING


def test_losing_the_report_during_a_black_pause_drops_the_clock():
    viewing = Viewing(reports=True).watch(20, "moving", sound=True)
    viewing.watch(4, "black", sound=False, playing=False)
    viewing.reports = False
    viewing.watch(1.2, "black", sound=False, playing=False)
    assert viewing.error is None
