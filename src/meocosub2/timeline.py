"""Where the video is, judged from the subtitle lines that have matched.

Most reads never match: the burned-in subtitles are usually a different
translation from the downloaded file, so the words differ where the dialogue
does not. What every read does carry is a position, and one match fixes it for
the rest of the episode - so this clock is what the overlay plays from, and
matching is what keeps it honest.

It also settles a question text alone cannot. A subtitle file repeats short
lines - "yes", "what?", a name - dozens of times across an episode, and only
position says which of them is the one on screen.
"""

from __future__ import annotations

import logging
from collections import deque
from statistics import median
from time import monotonic

from meocosub2.playback_state import PlaybackState, TimelineStatus

logger = logging.getLogger(__name__)

# Search eligibility is deliberately wider than evidence for moving the clock.
WINDOW_BACK_MS = 8_000
WINDOW_FORWARD_MS = 25_000
# A line the clock did not expect has to be this convincing before it is even
# considered, and then has to agree with a second read before the clock moves.
# Both signals arrive on this scale: a near-exact text score, or a cosine put on
# it by the matcher, where 0.88 sits at the top of the 0.62-0.93 band genuine
# semantic matches occupied and far above the 0.55 junk ceiling.
SEEK_SCORE = 88.0
# How far apart two matches may put the video and still be describing the same
# playback. A viewer watches forward, so the distance between the subtitle file
# and the wall clock barely moves: measured over a real session it held to
# 28.9s +/- 0.8s across six minutes and 150 lines, with no rate drift.
AGREEING_OFFSET_MS = 2_000
# Corroboration must come from nearby dialogue, not an unrelated later scene.
CONFIRMATION_MAX_AGE_S = 15.0
# Consecutive rejected matches before the anchor is treated as wrong rather than
# the reads as unlucky. Without this a bad anchor can never be escaped.
ANCHOR_ABANDON_MISSES = 8
# Without recent matching or playback evidence, the clock is no longer usable.
ANCHOR_MAX_AGE_S = 90.0
# Activity establishes progression, not subtitle identity. Even uninterrupted
# activity must eventually corroborate the selected file with new dialogue.
ACTIVITY_IDENTITY_MAX_S = 300.0
# A brief ambiguous frame can be a cut. Reliable frozen images use STOPPED;
# unsupported observations beyond this grace period must reacquire a clock.
UNCERTAIN_GRACE_S = 3.0
# Reliable freeze candidates may await the next supported capture cadence.
# Beyond this sampling gap, image evidence must be discarded rather than held.
MAX_PLAYBACK_SAMPLE_GAP_S = 5.0
# Window discovery/screenshot/audio delivery may cross the next capture boundary.
# Only an explicitly in-flight capture receives this bounded processing margin.
CAPTURE_DELIVERY_GRACE_S = 1.0
# The longest a single subtitle is assumed to genuinely stay on screen. Past
# this the viewer has paused, and the clock should not run on without them.
CUE_HOLD_S = 6.0
# A capture this many usual intervals after the previous one was held up by
# slow recognition, so the cue it reads may have appeared long before it.
LATE_CAPTURE_INTERVALS = 1.5


class PlaybackTimeline:
    """The playback position implied by the subtitle lines that have matched.

    Anchored by every accepted match and advanced by the wall clock. A long OCR
    cue can hold the clock unless observed video motion refreshes its hold time.
    """

    def __init__(self, *, require_confirmation: bool = False) -> None:
        self._require_confirmation = require_confirmation
        # Capture spacing describes the capture, not the anchor, so it is kept
        # across invalidation.
        self._last_capture_at: float | None = None
        self._capture_gaps: deque[float] = deque(maxlen=9)
        self._cue_capture_gap_s: float | None = None
        self.reset()

    @property
    def anchored(self) -> bool:
        return self._anchor_ms is not None

    @property
    def anchor_ms(self) -> int | None:
        """The file position the last accepted match fixed the clock to."""
        return self._anchor_ms

    @property
    def cue_position_ms(self) -> int | None:
        """Where the current OCR cue was first seen, before recognition latency."""
        return self._cue_started_ms if self._cue_started_ms is not None else self.predicted_ms()

    def status(self, now: float | None = None) -> TimelineStatus:
        return TimelineStatus(
            predicted_ms=self.predicted_ms(now),
            drift_ms=self._drift_ms,
            anchored=self.anchored,
            misses=self._misses,
        )

    def _running_ms(self, now: float) -> int | None:
        """Where the wall clock alone says the video is."""
        if self._anchor_ms is None:
            return None
        stopped_s = 0.0 if self._stopped_since is None else max(0.0, now - self._stopped_since)
        return int(self._anchor_ms + (now - self._anchor_at - self._paused_s - stopped_s) * 1000)

    def _held_ms(self, now: float) -> int | None:
        """Where the clock stood when this cue, or its last motion, appeared.

        A cue held without observed motion may be a paused frame. The line the
        viewer is looking at is the one on screen at the latest observed motion,
        not the two or three the clock ran on through before it stopped.
        `saw_same_cue` freezes the clock; this walks it back to that position.

        Provisional on purpose: the moment a different cue is read the video is
        moving again, and the clock carries on from where it actually was.
        """
        if (
            self._stopped_since is not None
            or self._hold_since is None
            or self._hold_started_ms is None
        ):
            return None
        if now - self._hold_since <= CUE_HOLD_S:
            return None
        return self._hold_started_ms

    def predicted_ms(self, now: float | None = None) -> int | None:
        now = monotonic() if now is None else now
        running = self._running_ms(now)
        if (
            running is not None
            and self._uncertain_since is not None
            and self._visible_cue_end_ms is not None
        ):
            return min(running, self._visible_cue_end_ms - 1)
        held = self._held_ms(now)
        if running is None or held is None:
            return running
        return min(running, held)

    def position_ms(self, now: float | None = None) -> int | None:
        """Where the video is, for a caller about to draw a line from the clock.

        Unlike `predicted_ms` this first drops an anchor nothing has agreed with
        for too long. A caller that only reads the clock would otherwise keep a
        wrong anchor alive forever, because nothing else would be checking it.
        """
        now = monotonic() if now is None else now
        self._expire_stale_anchor(now)
        return self.predicted_ms(now)

    def window_ms(self, now: float | None = None) -> tuple[int, int] | None:
        predicted = self.position_ms(now)
        if predicted is None:
            return None
        return predicted - WINDOW_BACK_MS, predicted + WINDOW_FORWARD_MS

    def begin_capture(self, now: float) -> None:
        """Bound an in-flight frame without reviving expired playback evidence."""
        if self._last_capture_at is not None:
            self._capture_gaps.append(now - self._last_capture_at)
        self._last_capture_at = now
        self._expire_stale_anchor(now)
        if self.anchored:
            self._capture_pending_until = now + CAPTURE_DELIVERY_GRACE_S

    def observe_playback(
        self,
        state: PlaybackState,
        now: float | None = None,
        state_since: float | None = None,
        received_at: float | None = None,
    ) -> None:
        """Apply playback evidence without treating image activity as a subtitle match."""
        now = monotonic() if now is None else now
        received_at = now if received_at is None else received_at
        # Check before refreshing: a late sample cannot revive an expired or
        # ambiguous position. Only progressing subtitle evidence can replace it.
        self._expire_stale_anchor(received_at)
        self._capture_pending_until = None
        if state is PlaybackState.INVALIDATED:
            self.invalidate()
            return
        self._playback_received_at = received_at
        if state is PlaybackState.UNCERTAIN:
            if self._uncertain_since is None:
                self._uncertain_since = now
            self._pending_freeze_until = (
                received_at + MAX_PLAYBACK_SAMPLE_GAP_S if state_since is not None else None
            )
            return
        # Settle an unsupported hold at the observed transition before exposing
        # the running clock again; confirmation may arrive after motion resumed.
        transition = now if state_since is None else min(now, max(self._anchor_at, state_since))
        self._release_visible_cue(transition)
        self._supported_at = now
        self._has_activity_evidence = True
        self._uncertain_since = None
        self._pending_freeze_until = None
        if state is PlaybackState.STOPPED:
            if self._stopped_since is None:
                # A pause dated before the last resume would be charged twice.
                resumed = self._last_completed_stop[1] if self._last_completed_stop else transition
                self._stopped_since = max(transition, resumed)
            return
        if self._stopped_since is not None:
            self._last_completed_stop = self._stopped_since, transition
            self._paused_s += max(0.0, transition - self._stopped_since)
            self._stopped_since = None
        # Keep the OCR cue's first-seen time for matching. Only its pause hold
        # moves forward, so a later stop does not walk back through motion.
        if self._hold_since is not None:
            self._hold_since = now
            self._hold_started_ms = self._running_ms(now)
            self._cue_credited_s = 0.0

    def saw_new_cue(self, now: float | None = None) -> None:
        """A different subtitle is on screen, so the clock is running normally."""
        now = monotonic() if now is None else now
        stalled = self._capture_gaps and self._last_capture_at == now
        self._cue_capture_gap_s = self._capture_gaps[-1] if stalled else None
        self._release_visible_cue(now)
        self._cue_since = now
        self._pause_before_cue = self._paused_s
        if self._last_completed_stop:
            start, end = self._last_completed_stop
            # A stable OCR cue can be confirmed one frame after this resume.
            self._pause_before_cue -= max(0.0, end - max(start, now))
        # Taken from the running clock rather than the reported one, so that
        # walking back to a pause does not leave the clock walked back forever.
        self._cue_started_ms = self._running_ms(now)
        self._hold_since = now
        self._hold_started_ms = self._cue_started_ms
        self._cue_credited_s = 0.0

    def clear_cue(self) -> None:
        """A blank region ends the cue hold without discarding playback timing."""
        self._clock_line_unbroken = False
        self._release_visible_cue(monotonic())
        self._cue_since = None
        self._cue_started_ms = None
        self._hold_since = None
        self._hold_started_ms = None
        self._cue_credited_s = 0.0

    def saw_same_cue(self, now: float | None = None) -> None:
        """The same subtitle is still on screen.

        Past the length a subtitle plausibly runs without observed motion, the
        extra seconds may be a pause, so they are taken back out of the clock.
        """
        if (
            self._hold_since is None
            or self._stopped_since is not None
            or self._visible_cue_end_ms is not None
        ):
            return
        now = monotonic() if now is None else now
        overrun = (now - self._hold_since) - CUE_HOLD_S
        if overrun > self._cue_credited_s:
            self._paused_s += overrun - self._cue_credited_s
            self._cue_credited_s = overrun

    def confirm_visible_cue(self, end_ms: int, seen_at: float | None = None) -> None:
        """A repeated first caption fixes position; motion permits advancing within it."""
        now = monotonic()
        self._expire_stale_anchor(now)
        at = now if seen_at is None else min(now, seen_at)
        if self._anchor_ms is None or end_ms <= self._confirmed_ms or now - at > UNCERTAIN_GRACE_S:
            return
        # Without motion the clock holds where it was last placed or confirmed,
        # which a late read can put past the anchored line's start.
        self._visible_cue_end_ms = end_ms if self._has_activity_evidence else self._confirmed_ms + 1
        self._supported_at = at
        if self._uncertain_since is not None:
            self._uncertain_since = at

    def _release_visible_cue(self, now: float) -> None:
        running = self._running_ms(now)
        if (
            running is not None
            and self._uncertain_since is not None
            and self._visible_cue_end_ms is not None
        ):
            self._paused_s += max(0, running - (self._visible_cue_end_ms - 1)) / 1000
        self._visible_cue_end_ms = None

    def accepts(
        self,
        line_start_ms: int,
        line_index: int,
        score: float,
        now: float | None = None,
        seen_at: float | None = None,
        confident: bool = False,
        line_end_ms: int | None = None,
    ) -> bool:
        """Whether a matched line is where the video actually is.

        Small corrections and strong in-window evidence follow the clock.
        Larger weak moves require different cues whose observation times imply
        the same playback offset.
        A whole-file seek additionally needs strong text or agreement between
        text and meaning. Repeated OCR of one cue cannot confirm itself.
        """
        now = monotonic() if now is None else now
        # The line was on screen before the frame that read it: a capture every
        # `interval` plus the OCR itself puts every read a beat behind the
        # picture. Anchoring at the moment this cue was first seen, rather than
        # at the moment it was recognised, keeps that beat out of the clock -
        # otherwise every line the clock places is late by the same amount.
        at = self._cue_since if seen_at is None else seen_at
        at = now if at is None else min(at, now)
        self._expire_stale_anchor(now)

        # Where this match puts the video, relative to the wall clock. Two
        # matches of the same playback imply nearly the same distance however
        # far apart they are, which is what makes them comparable at all.
        offset_ms = line_start_ms - int(at * 1000)
        strong = confident or score >= SEEK_SCORE
        if line_start_ms == self._anchor_ms and at == self._anchor_at:
            # A cleaner reread corroborates this cue without moving its onset.
            if strong:
                self._strong_match = offset_ms, line_index, at
            self._misses = 0
            return True

        # A held cue may have accumulated pause credit since its first read.
        # Recomputing its earlier position would subtract that credit twice.
        predicted = (
            self._cue_started_ms
            if at == self._cue_since and self._cue_started_ms is not None
            else self.predicted_ms(at)
        )
        if predicted is None:
            if self._require_confirmation:
                # Translated cues can use different wording. Three consistent
                # observations can establish time even if none is near-exact.
                agrees = self._agrees_with_pending(offset_ms, line_index, at)
                if agrees and (self._pending_count >= 2 or (strong and self._pending_strong)):
                    self._anchor(line_start_ms, line_index, at, drift=None, strong=strong)
                    return True
                self._pending_count = self._pending_count + 1 if agrees else 1
                self._pending_strong = strong
                self._remember_pending(offset_ms, line_index, at)
                return False
            if self._recovering and not strong:
                self._pending_offset_ms = None
                return False
            if (not self._recovering and strong) or self._agrees_with_pending(
                offset_ms, line_index, at
            ):
                self._anchor(line_start_ms, line_index, at, drift=None, strong=strong)
                return True
            self._remember_pending(offset_ms, line_index, at)
            return False

        if not self._require_confirmation and self._inside_anchored_line(
            line_start_ms, line_end_ms, line_index, predicted
        ):
            # Checked before the agreement window: a long line is read again
            # well past its start, where the window would call it a miss.
            self._corroborate(line_index, at, predicted, strong=strong)
            return True
        in_window = predicted - WINDOW_BACK_MS <= line_start_ms <= predicted + WINDOW_FORWARD_MS
        if abs(line_start_ms - predicted) <= AGREEING_OFFSET_MS or (
            in_window and strong and not self._require_confirmation
        ):
            if self._explains(line_start_ms, line_end_ms, line_index, predicted, at):
                self._corroborate(line_index, at, predicted, strong=strong)
                return True
            self._anchor(
                line_start_ms, line_index, at, drift=line_start_ms - predicted, strong=strong
            )
            return True

        if (strong and not in_window) or self._require_confirmation:
            # Do not keep playing the old scene while a whole-file seek waits
            # for another progressing cue to corroborate its new position.
            self.invalidate()
            self._pending_count = 1
            self._pending_strong = strong
            self._remember_pending(offset_ms, line_index, at)
            return False

        self._misses += 1
        if not in_window and not strong:
            self._pending_offset_ms = None
            self._forget_anchor_if_hopeless()
            return False

        if self._agrees_with_pending(offset_ms, line_index, at):
            logger.debug("Timeline re-anchored to line %d after a seek", line_index)
            self._anchor(line_start_ms, line_index, at, drift=None, strong=strong)
            return True

        # Recorded after the anchor is given up rather than before, so that
        # abandoning a hopeless anchor does not also discard the evidence that
        # would let the next match replace it.
        self._forget_anchor_if_hopeless()
        if not self._recovering or strong:
            self._remember_pending(offset_ms, line_index, at)
        return False

    def _inside_anchored_line(
        self, start_ms: int, end_ms: int | None, line_index: int, predicted: int
    ) -> bool:
        return (
            line_index == self._clock_line
            and self._clock_line_unbroken
            and end_ms is not None
            and start_ms <= predicted <= end_ms
        )

    def _explains(
        self, start_ms: int, end_ms: int | None, line_index: int, predicted: int, at: float
    ) -> bool:
        """Whether the clock already sits where this sighting allows the video to be.

        A line on screen puts the video somewhere in its run, not at its start:
        the start only holds when the read caught the line as it appeared. Two
        reads catch it late, and anchoring them at the start pulled the clock
        back by up to the line's length: a new read of the line the clock is
        playing while it never left the screen (a second row arriving, a cleaner
        read), and the first read after recognition held up the captures.
        Blank reads do not count as late, because silence reads blank too.
        """
        if predicted < start_ms:
            return False
        if self._inside_anchored_line(start_ms, end_ms, line_index, predicted):
            return True
        gap = self._cue_capture_gap_s
        return (
            at == self._cue_since
            and gap is not None
            and len(self._capture_gaps) > 2
            and gap > LATE_CAPTURE_INTERVALS * median(self._capture_gaps)
            and predicted <= start_ms + int(gap * 1000)
            and (end_ms is None or predicted <= end_ms)
        )

    def _corroborate(self, line_index: int, at: float, predicted: int, *, strong: bool) -> None:
        """Accept a match as evidence for the clock without moving it."""
        if strong:
            self._strong_match = predicted - int(at * 1000), line_index, at
        self._supported_at = max(self._supported_at, at)
        self._confirmed_ms = predicted
        self._uncertain_since = None
        self._pending_freeze_until = None
        self._misses = 0
        self._pending_offset_ms = None
        self._recovering = False
        if line_index != self._clock_line:
            # A late first read confirmed a new line: later reads of it, while
            # it stays on screen, are judged against this line.
            self._clock_line = line_index
            self._clock_line_unbroken = True

    def _remember_pending(self, offset_ms: int, line_index: int, at: float) -> None:
        self._pending_offset_ms = offset_ms
        self._pending_index = line_index
        self._pending_at = at

    def _agrees_with_pending(self, offset_ms: int, line_index: int, at: float) -> bool:
        pending = self._pending_offset_ms
        return (
            pending is not None
            and self._pending_index is not None
            and line_index > self._pending_index
            and 0 < at - self._pending_at <= CONFIRMATION_MAX_AGE_S
            and abs(offset_ms - pending) <= AGREEING_OFFSET_MS
        )

    def _anchor(
        self, line_start_ms: int, line_index: int, at: float, drift: int | None, *, strong: bool
    ) -> None:
        if strong:
            self._strong_match = line_start_ms - int(at * 1000), line_index, at
        self._visible_cue_end_ms = None
        self._anchor_ms = line_start_ms
        self._clock_line = line_index
        self._clock_line_unbroken = True
        self._confirmed_ms = line_start_ms
        self._anchor_at = at
        self._supported_at = at
        self._uncertain_since = None
        self._pending_freeze_until = None
        # A model answer is anchored at first sight. Pauses already observed
        # between that sighting and this answer still belong to this cue.
        same_cue = self._require_confirmation and at == self._cue_since
        self._paused_s = max(0.0, self._paused_s - self._pause_before_cue) if same_cue else 0.0
        self._pause_before_cue = 0.0
        # A source match can describe a seek on a still-paused frame. Preserve
        # that stop until independent player progression releases the clock.
        if self._stopped_since is not None:
            self._stopped_since = max(at, self._stopped_since)
        # The cue this line was matched from went up at the same moment the
        # clock is being anchored to, so the hold that catches a paused video
        # measures from there too.
        self._cue_since = at
        self._cue_started_ms = line_start_ms
        if same_cue and self._hold_since is not None:
            self._hold_started_ms = self._running_ms(self._hold_since)
        else:
            self._hold_since = at
            self._hold_started_ms = line_start_ms
            self._cue_credited_s = 0.0
        self._drift_ms = drift
        self._misses = 0
        self._pending_offset_ms = None
        self._recovering = False

    def _forget_anchor_if_hopeless(self) -> None:
        if self._misses >= ANCHOR_ABANDON_MISSES:
            logger.debug("Timeline dropped its anchor after %d rejected matches", self._misses)
            self.invalidate()

    def invalidate(self) -> None:
        """Drop projection while retaining an in-flight cue's capture time."""
        recovering = self.anchored or self._recovering
        cue_since = self._cue_since
        self.reset()
        self._cue_since = cue_since
        self._recovering = recovering

    def _expire_stale_anchor(self, now: float) -> None:
        if self._anchor_ms is None:
            return
        running = self._running_ms(now)
        capture_pending = (
            self._capture_pending_until is not None and now <= self._capture_pending_until
        )
        pending_freeze = self._pending_freeze_until is not None and (
            now <= self._pending_freeze_until or capture_pending
        )
        ambiguous = (
            self._uncertain_since is not None
            and now - self._uncertain_since > UNCERTAIN_GRACE_S
            and not pending_freeze
        )
        stale_stop = (
            self._stopped_since is not None
            and self._playback_received_at is not None
            and now > self._playback_received_at + MAX_PLAYBACK_SAMPLE_GAP_S
            and not capture_pending
        )
        identity_overdue = (
            self._has_activity_evidence
            and running is not None
            and running - self._confirmed_ms > ACTIVITY_IDENTITY_MAX_S * 1000
        )
        if (
            ambiguous
            or stale_stop
            or identity_overdue
            or now - self._supported_at > ANCHOR_MAX_AGE_S
        ):
            logger.debug(
                "Timeline invalidated projection (ambiguous=%s, identity_overdue=%s, stale_stop=%s)",
                ambiguous,
                identity_overdue,
                stale_stop,
            )
            # Expiry can run between a frame's capture and its OCR result.
            # Brief ambiguity removes projection, not a recent strong cue's
            # independent evidence. Capture loss and stale stops discard both.
            corroboration = self._strong_match if ambiguous and not stale_stop else None
            self.invalidate()
            if (
                corroboration is not None
                and not identity_overdue
                and 0 < now - corroboration[2] <= CONFIRMATION_MAX_AGE_S
            ):
                self._remember_pending(*corroboration)

    def reset(self) -> None:
        self._anchor_ms: int | None = None
        self._clock_line: int | None = None
        self._clock_line_unbroken = False
        self._confirmed_ms = 0
        self._anchor_at = 0.0
        self._supported_at = 0.0
        self._has_activity_evidence = False
        self._uncertain_since: float | None = None
        self._pending_freeze_until: float | None = None
        self._playback_received_at: float | None = None
        self._capture_pending_until: float | None = None
        self._paused_s = 0.0
        self._pause_before_cue = 0.0
        self._last_completed_stop: tuple[float, float] | None = None
        self._stopped_since: float | None = None
        self._cue_since: float | None = None
        self._cue_started_ms: int | None = None
        self._hold_since: float | None = None
        self._hold_started_ms: int | None = None
        self._cue_credited_s = 0.0
        self._visible_cue_end_ms: int | None = None
        self._misses = 0
        self._drift_ms: int | None = None
        self._pending_offset_ms: int | None = None
        self._pending_index: int | None = None
        self._pending_at = 0.0
        self._pending_count = 0
        self._pending_strong = False
        self._recovering = self._require_confirmation
        self._strong_match: tuple[int, int, float] | None = None
