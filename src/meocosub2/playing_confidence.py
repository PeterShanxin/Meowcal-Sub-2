"""Fuse observable progression and apply a sustained player-freeze policy."""

from __future__ import annotations

import math

from meocosub2.audio_observation import AudioObservation
from meocosub2.sound_trust import MIN_TRUST, SMALL_CHANGE, SoundTrust
from meocosub2.subtitle_gate import normalize
from meocosub2.timeline import MAX_PLAYBACK_SAMPLE_GAP_S, UNCERTAIN_GRACE_S, PlaybackState

# Reproduced by scripts/fit_playing_confidence.py from 288 authored physical
# FFplay/Edge samples and balanced indistinguishable static observations.
# These are an evidence index, not a probability calibrated on arbitrary media.
# The still/silent pause and static-playing pair deliberately share observations.
COEFFICIENTS = (0.311437, 1.422677, 0.029923, 2.251407, -0.356064, 0.0, -0.103645)
ENTER_SCORE = 0.704544
LEAVE_SCORE = 0.628153
AMBIGUOUS_SCORE = 0.551762
SUPPORTING_SCORE = 0.559150
EVIDENCE_WINDOW_S = 1.0
FREEZE_CONFIRM_S = 2.0


class PlayingConfidence:
    """Keep image motion, confirmed text changes and audio as separate features.

    Image motion has already required distributed consecutive changes. Text
    changes require consecutive matching reads. Recent strong evidence decays
    over the measured image window; separate entry/exit scores resist flicker.
    Sound counts in full when its player is known and in part, by earned trust,
    when it is not. The player's own report of playing or paused is an input too.
    A separate two-second freeze heuristic holds an existing clock. It is not
    a calibrated pause probability: silent static content can also trigger it.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._at: float | None = None
        self._features: list[float] = [False] * 6
        self._sound = SoundTrust()
        self._sound_weight = 0.0
        self._sound_owned = False
        # Sound with no known owner is what currently keeps the clock running.
        self._carried = False
        self._playing: bool | None = None
        self._played_at = -float("inf")
        self._previous_text: str | None = None
        self._stable_text: str | None = None
        self._text_at = -float("inf")
        self._changed_at = -float("inf")
        self._supported_at = -float("inf")
        self._supported_score = 0.0
        self._advancing = False
        self._audio: AudioObservation | None = None
        self._visual_at = -float("inf")
        self._quiet_since: float | None = None
        self._still_since: float | None = None
        self._motion_since: float | None = None
        self._stopped_since: float | None = None
        self._unqualified_since: float | None = None
        self.state_since: float | None = None
        self.confidence = 0.5

    @property
    def stopped(self) -> bool:
        return self._stopped_since is not None

    def observe(
        self,
        motion: bool,
        still: bool,
        audio: AudioObservation | None,
        at: float,
        *,
        still_since: float | None = None,
        motion_since: float | None = None,
        playing: bool | None = None,
        changing: bool = False,
    ) -> PlaybackState:
        if self._at is not None and (at <= self._at or at - self._at > MAX_PLAYBACK_SAMPLE_GAP_S):
            self.reset()
        self._at = at
        self._audio = audio
        self._still_since = still_since
        self._motion_since = motion_since
        audible = (
            audio is not None and audio.running and audio.peak is not None and audio.peak > 0.001
        )
        silent = audio is not None and audio.peak is not None and audio.peak <= 0.001
        self._playing = playing
        if playing:
            self._played_at = at
        self._sound_weight = self._weigh_sound(
            audible, 1.0 if motion else SMALL_CHANGE if changing else 0.0, at
        )
        fresh_text = at - self._text_at <= EVIDENCE_WINDOW_S
        changed = at - self._changed_at <= EVIDENCE_WINDOW_S
        self._features = [
            motion,
            changed,
            self._sound_feature(audible, motion or changed),
            silent,
            fresh_text and self._stable_text is not None,
            still,
        ]
        return self._judge(at)

    def observe_text(self, text: str, at: float) -> PlaybackState:
        if self._at != at:
            return PlaybackState.UNCERTAIN
        current = normalize(text)
        stable = current == self._previous_text and at - self._text_at <= EVIDENCE_WINDOW_S
        if stable:
            if current and self._stable_text is not None and current != self._stable_text:
                self._changed_at = at
            self._stable_text = current
        self._previous_text, self._text_at = current, at
        self._features[1] = at - self._changed_at <= EVIDENCE_WINDOW_S
        self._features[4] = stable
        self._features[2] = self._sound_feature(
            self._sound.audible_since is not None, bool(self._features[0] or self._features[1])
        )
        return self._judge(at)

    def _weigh_sound(self, audible: bool, movement: float, at: float) -> float:
        # A playing report over a picture that froze and fell silent together may
        # hide a stall: a page that publishes its own position never shows one.
        frozen = self._still_since is not None and self._sound.heard and not audible
        reported = bool(self._playing) and not frozen
        owned = audible and self._audio is not None and self._audio.attributed
        changed = at - self._changed_at <= EVIDENCE_WINDOW_S
        self._sound.observe(at, audible, movement, reported or changed, self._stopped_since)
        self._sound_owned = self._playing is not False and (reported or owned)
        if self._playing is False:
            return 0.0
        if self._sound_owned:
            return 1.0
        return self._sound.value if audible else 0.0

    def _sound_feature(self, audible: bool, progressing: bool) -> float:
        if self._playing is not False and audible and progressing:
            return 1.0
        return self._sound_weight

    def _judge(self, at: float) -> PlaybackState:
        logit = COEFFICIENTS[0] + sum(
            weight * value for weight, value in zip(COEFFICIENTS[1:], self._features, strict=True)
        )
        score = 1 / (1 + math.exp(-logit))
        weak_sound = (
            self._audio is not None
            and not self._audio.attributed
            and self._audio.running
            and self._audio.peak is not None
            and self._audio.peak > 0.001
            and self._sound_weight < MIN_TRUST
        )
        if weak_sound and not self._features[0]:
            # A changing overlay and unrelated sound can coincide on a paused
            # web video. They add support, but cannot certify image progression.
            score = min(max(score, SUPPORTING_SCORE), (SUPPORTING_SCORE + ENTER_SCORE) / 2)
        if self._features[0] or self._features[1]:
            self._visual_at = at
        if score >= ENTER_SCORE:
            self._supported_at, self._supported_score = at, score
        retained = max(0.0, 1 - (at - self._supported_at) / EVIDENCE_WINDOW_S)
        self.confidence = score + max(0.0, self._supported_score - score) * retained
        trusted_sound = self._sound_weight >= MIN_TRUST
        ambiguous = (
            self._features[5]
            and self._features[4]
            and not self._features[0]
            and not self._features[1]
            and not trusted_sound
        )
        if ambiguous:
            # These observations are shared by a real pause and a naturally
            # static silent scene. The model's class proportions cannot resolve
            # that ambiguity, including with unrelated sound or a recent cue.
            self.confidence = min(self.confidence, AMBIGUOUS_SCORE)
        expired_context = weak_sound and at - self._visual_at > EVIDENCE_WINDOW_S
        if ambiguous or expired_context or self.confidence < LEAVE_SCORE:
            self._advancing = False
        elif self.confidence >= ENTER_SCORE:
            self._advancing = True
        return self._freeze_state(at, trusted_sound)

    def _freeze_state(self, at: float, trusted_sound: bool) -> PlaybackState:
        # OCR can correct a seek while stopped, but only independent image or
        # attributed sound resumes the player. A new source cue can be a seek
        # on a paused frame, so it must not release an already confirmed stop.
        learned = trusted_sound and not self._sound_owned
        if learned and self._stopped_since is not None:
            # One notification must not restart a paused video.
            since = self._sound.audible_since
            trusted_sound = since is not None and at >= since + FREEZE_CONFIRM_S
        if self._features[0] or trusted_sound:
            return self._progress(at)
        if self._playing is False:
            return self._reported_pause(at)
        if self._stopped_since is not None:
            if self._still_since is not None or self._features[5]:
                self._unqualified_since = None
                self.state_since = self._stopped_since
                return PlaybackState.STOPPED
            if self._unqualified_since is None:
                self._unqualified_since = at
            if at > self._unqualified_since + UNCERTAIN_GRACE_S:
                self.reset()
                return PlaybackState.INVALIDATED
            self.state_since = None
            return PlaybackState.UNCERTAIN
        if self._quiet_since is None or (self._carried and self._sound.audible_since is None):
            self._quiet_since = at
        self._carried = False
        if self._still_since is not None or self._features[5]:
            onset = max(
                self._quiet_since,
                self._still_since if self._still_since is not None else self._quiet_since,
            )
            self.state_since = onset
            if self._features[5] and at >= onset + FREEZE_CONFIRM_S:
                self._stopped_since = onset
                return PlaybackState.STOPPED
        else:
            self.state_since = None
        return PlaybackState.ADVANCING if self._advancing else PlaybackState.UNCERTAIN

    def _progress(self, at: float) -> PlaybackState:
        self.state_since = at
        if self._features[0]:
            self.state_since = self._motion_since
            self._quiet_since = None
        elif self._sound_owned:
            self._quiet_since = None
        elif self._stopped_since is not None:
            self.state_since = self._sound.audible_since
            self._quiet_since = at
        elif self._quiet_since is None:
            # Remember when the picture stopped: if the sound outlasts its trust,
            # it is someone else's and the pause began there.
            self._quiet_since = at
        self._carried = not self._features[0] and not self._sound_owned
        self._stopped_since = None
        self._unqualified_since = None
        return PlaybackState.ADVANCING if self._advancing else PlaybackState.UNCERTAIN

    def _reported_pause(self, at: float) -> PlaybackState:
        if self._stopped_since is None:
            # Reports are polled, so the picture can show the pause first.
            seen = at if self._still_since is None else self._still_since
            self._stopped_since = max(seen, self._played_at - EVIDENCE_WINDOW_S)
        self._unqualified_since = None
        self.state_since = self._stopped_since
        return PlaybackState.STOPPED
