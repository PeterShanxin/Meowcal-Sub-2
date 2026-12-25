"""Evidence of video motion from the image already captured for subtitle OCR."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from math import ceil, floor
from typing import NamedTuple

from PIL import Image, ImageChops, ImageStat

from meocosub2.audio_observation import AudioObservation
from meocosub2.playing_confidence import PlayingConfidence
from meocosub2.timeline import MAX_PLAYBACK_SAMPLE_GAP_S, PlaybackState

# Work on a small central area above most subtitles and player controls. A
# subtitle-only crop or a black letterbox gives no reliable motion evidence.
SAMPLE_SIZE = (96, 48)
MIN_REGION_SIZE = (320, 180)
MAX_SAMPLE_GAP_S = MAX_PLAYBACK_SAMPLE_GAP_S
MIN_TEXTURE_STDDEV = 8.0
MIN_MIDTONE_FRACTION = 0.4
MIN_PATCH_DIFFERENCE = 6.0
# A patch says nothing with less of it in view than this.
MIN_PATCH_VISIBLE = 0.25
MAX_FRAME_DIFFERENCE = 45.0
MOTION_WINDOW_S = 1.0
STILL_CONFIRM_S = 0.5


class Look(NamedTuple):
    """One thumbnail, and a mask of the part of it that is the video's."""

    picture: Image.Image
    visible: Image.Image


def _area(visible: Image.Image) -> int:
    return visible.histogram()[255]


def _visible(area: tuple[int, ...], covered: Iterable[tuple[int, ...]]) -> Image.Image:
    """Everything in `area` of the desktop that is not under one of our windows."""
    visible = Image.new("L", SAMPLE_SIZE, 255)
    left, top, right, bottom = area
    across, down = SAMPLE_SIZE[0] / (right - left), SAMPLE_SIZE[1] / (bottom - top)
    for x, y, width, height in covered:
        box = (
            max(0, floor((x - left) * across)),
            max(0, floor((y - top) * down)),
            min(SAMPLE_SIZE[0], ceil((x + width - left) * across)),
            min(SAMPLE_SIZE[1], ceil((y + height - top) * down)),
        )
        if box[0] < box[2] and box[1] < box[3]:
            visible.paste(0, box)
    return visible


def _patches(visible: Image.Image) -> list[tuple[int, int, tuple[int, int, int, int]]]:
    """Row, column and box of each part of the thumbnail with enough of it in view."""
    width, height = SAMPLE_SIZE[0] // 4, SAMPLE_SIZE[1] // 2
    found = []
    for row in range(2):
        for column in range(4):
            box = (column * width, row * height, (column + 1) * width, (row + 1) * height)
            if _area(visible.crop(box)) >= width * height * MIN_PATCH_VISIBLE:
                found.append((row, column, box))
    return found


def _distributed(patches: list[tuple[int, int]]) -> bool:
    rows, columns = {row for row, _ in patches}, {column for _, column in patches}
    return len(rows) == 2 and len(columns) >= 3


class PlaybackObserver:
    """Report motion only when changes span the selected video's image area.

    Reliable sustained stillness supports the practical pause heuristic. Black
    frames and subtitle-only crops cannot, unless the player itself reports
    playing or paused. At most eight small grayscale
    thumbnails are retained; no full frames are stored here.
    """

    def __init__(self) -> None:
        self._previous: Look | None = None
        self._region: tuple[int, ...] | None = None
        self._sampled_at: float | None = None
        self._moving_pairs = 0
        self._moving_since: float | None = None
        self._history: deque[tuple[float, Look]] = deque(maxlen=8)
        self._still_since: float | None = None
        self._changing = False
        self._source_id: int | None = None
        self._confidence = PlayingConfidence()
        self.motion = False

    @property
    def confidence(self) -> float:
        return self._confidence.confidence

    @property
    def state_since(self) -> float | None:
        return self._confidence.state_since

    def observe_text(self, text: str, at: float) -> PlaybackState:
        return self._confidence.observe_text(text, at)

    def observe(
        self,
        image: Image.Image,
        region: tuple[int, ...],
        now: float,
        audio: AudioObservation | None = None,
        source_id: int | None = None,
        playing: bool | None = None,
        covered: Iterable[tuple[int, ...]] = (),
    ) -> PlaybackState:
        """`covered` is where windows of ours are in the image, on the desktop."""
        if self._previous is not None and (region != self._region or source_id != self._source_id):
            self.reset()
            return PlaybackState.INVALIDATED
        if self._sampled_at is not None and (
            now <= self._sampled_at or now - self._sampled_at > MAX_SAMPLE_GAP_S
        ):
            stopped = self._confidence.stopped
            self.reset()
            if stopped:
                return PlaybackState.INVALIDATED
        self._source_id = source_id
        if audio is not None and audio.attributed and audio.process_id != source_id:
            audio = None
        if not isinstance(image, Image.Image) or len(region) != 4:
            stopped = self._confidence.stopped
            self.reset()
            return PlaybackState.INVALIDATED if stopped else PlaybackState.UNCERTAIN
        if (
            image.size != (region[2], region[3])
            or image.width < MIN_REGION_SIZE[0]
            or image.height < MIN_REGION_SIZE[1]
        ):
            stopped = self._confidence.stopped
            self.reset()
            return PlaybackState.INVALIDATED if stopped else PlaybackState.UNCERTAIN

        # Exclude rectangle edges, the subtitle rows, controls, and cursor at
        # the bottom. This intentionally declines narrow letterbox-only crops.
        left, top, right, bottom = (
            image.width // 10,
            image.height // 10,
            image.width * 9 // 10,
            image.height * 45 // 100,
        )
        picture = image.crop((left, top, right, bottom)).convert("L")
        x, y = region[:2]
        sample = Look(
            picture.resize(SAMPLE_SIZE, Image.Resampling.BOX),
            _visible((x + left, y + top, x + right, y + bottom), covered),
        )
        prior = self._previous
        adjacent = (
            prior is not None
            and self._region == region
            and self._sampled_at is not None
            and 0 < now - self._sampled_at <= MAX_SAMPLE_GAP_S
        )
        self._previous = sample
        self._region = region
        self._sampled_at = now
        if not adjacent:
            self._history.clear()
        # Keep the sample bracketing the window boundary. Dropping every older
        # sample reduces a one-second baseline to half a second at 2 Hz plus
        # scheduling jitter, losing evidence of slow continuous motion.
        while len(self._history) > 1 and now - self._history[1][0] >= MOTION_WINDOW_S:
            self._history.popleft()
        motion = self._motion(sample, prior, adjacent, now, reported=playing is not None)
        if motion is PlaybackState.INVALIDATED:
            self.reset()
            return motion
        self._history.append((now, sample))
        self.motion = motion is PlaybackState.ADVANCING
        still = self._still_since is not None and now - self._still_since >= STILL_CONFIRM_S
        return self._confidence.observe(
            self.motion,
            still,
            audio,
            now,
            still_since=self._still_since,
            motion_since=self._moving_since,
            playing=playing,
            changing=self._changing,
        )

    def _motion(
        self, sample: Look, prior: Look | None, adjacent: bool, now: float, *, reported: bool
    ) -> PlaybackState:
        self._changing = False
        both = ImageChops.darker(prior.visible, sample.visible) if prior else sample.visible
        hidden = _area(both) < SAMPLE_SIZE[0] * SAMPLE_SIZE[1]
        midtones = sum(sample.picture.histogram(sample.visible)[32:224])
        if (
            not adjacent
            # Motion could not show in what is left, so stillness says nothing.
            or not _distributed([(row, column) for row, column, _ in _patches(both)])
            or ImageStat.Stat(sample.picture, sample.visible).stddev[0] < MIN_TEXTURE_STDDEV
            or midtones < _area(sample.visible) * MIN_MIDTONE_FRACTION
        ):
            self._moving_pairs = 0
            self._moving_since = None
            self._still_since = None
            if self._confidence.stopped and not reported and not hidden:
                return PlaybackState.INVALIDATED
            return PlaybackState.UNCERTAIN

        difference = ImageChops.difference(prior.picture, sample.picture)
        adjacent_difference = ImageStat.Stat(difference, both).mean[0]
        if adjacent_difference < 0.05:
            self._moving_pairs = 0
            self._moving_since = None
            if self._still_since is None:
                self._still_since = now
            return PlaybackState.UNCERTAIN
        self._changing = True
        self._still_since = None
        # Periodic motion can return to its oldest thumbnail while still moving
        # between captures. Other retained samples avoid that coincident baseline.
        if not any(self._distributed_change(baseline, sample) for _, baseline in self._history):
            self._moving_pairs = 0
            self._moving_since = None
            return PlaybackState.UNCERTAIN
        if self._moving_pairs == 0:
            self._moving_since = now
        self._moving_pairs += 1
        return PlaybackState.ADVANCING if self._moving_pairs >= 2 else PlaybackState.UNCERTAIN

    @staticmethod
    def _distributed_change(baseline: Look, sample: Look) -> bool:
        difference = ImageChops.difference(baseline.picture, sample.picture)
        visible = ImageChops.darker(baseline.visible, sample.visible)
        if not _area(visible) or (
            ImageStat.Stat(difference, visible).mean[0] > MAX_FRAME_DIFFERENCE
        ):
            return False
        return _distributed(
            [
                (row, column)
                for row, column, box in _patches(visible)
                if ImageStat.Stat(difference.crop(box), visible.crop(box)).mean[0]
                >= MIN_PATCH_DIFFERENCE
            ]
        )

    def reset(self) -> None:
        """Discard a sample after capture loss or a selected-region change."""
        self._previous = None
        self._region = None
        self._sampled_at = None
        self._moving_pairs = 0
        self._moving_since = None
        self._history.clear()
        self._still_since = None
        self._changing = False
        self._source_id = None
        self._confidence.reset()
        self.motion = False
