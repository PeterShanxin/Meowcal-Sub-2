"""Learn whether sound with no known owner follows the captured video.

Windows cannot say which browser tab a sound comes from. Sound that keeps
running with this picture earns weight. Movement in silence and a picture that
stands still under the sound spend it; sound that outlasts a pause loses it.
"""

from __future__ import annotations

EARN_S = 5.0
# Mouths and small gestures move too little of the picture to prove progress, but
# a paused picture has none, so they count for part of a distributed change.
SMALL_CHANGE = 0.5
# The longest unmoving picture that full trust carries before it counts as a pause.
CARRY_S = 15.0
# The weight at which sound alone reaches the entry score for playing.
MIN_TRUST = 0.3
OUTLASTS_S = 2.0
SILENCE_S = 1.0


class SoundTrust:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._at: float | None = None
        self._earned = 0.0
        self._independent = False
        self._audible_at = -float("inf")
        self.audible_since: float | None = None

    @property
    def value(self) -> float:
        return 0.0 if self._independent else self._earned

    @property
    def heard(self) -> bool:
        """Whether silence says anything about a video that may simply be muted."""
        return self._earned > 0

    def observe(
        self, at: float, audible: bool, movement: float, carried: bool, stopped_since: float | None
    ) -> None:
        """`movement` runs from 0 for no change to 1 for distributed motion, and
        `carried` means other evidence explains the sound over a still picture."""
        elapsed = 0.0 if self._at is None else at - self._at
        self._at = at
        if not audible:
            self.audible_since = None
            self._earned = max(0.0, self._earned - movement * elapsed / EARN_S)
            if at - self._audible_at > SILENCE_S:
                self._independent = False
            return
        self._audible_at = at
        if self.audible_since is None:
            self.audible_since = at
        if stopped_since is not None:
            if self.audible_since <= stopped_since + SILENCE_S and at >= stopped_since + OUTLASTS_S:
                self._independent = True
        elif self._independent:
            return
        elif movement:
            self._earned = min(1.0, self._earned + movement * elapsed / EARN_S)
        elif not carried:
            self._earned = max(0.0, self._earned - elapsed * (1 - MIN_TRUST) / CARRY_S)
