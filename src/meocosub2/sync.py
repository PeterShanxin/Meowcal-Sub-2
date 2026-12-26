"""Synchronize OCR to source subtitles and render the chosen presentation track.

A source match places PlaybackTimeline. An independent target file then owns
its cue transitions; source-carried and model translations answer uncovered
source cues. Without an anchor, live OCR translation supplies the plate.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from time import monotonic

from meocosub2 import runtime_diagnostics as diagnostics
from meocosub2.capture import capture_region, ocr_image
from meocosub2.config import AppConfig
from meocosub2.engine import EngineInstallError, EngineStartError
from meocosub2.gapfill import fill_gaps
from meocosub2.live_translation import LiveTranslator
from meocosub2.match_status import AGREEING_LINES, MatchReport, MatchStatus
from meocosub2.matcher import BOTH, FOLLOW_GRACE_MS, SubtitleMatcher
from meocosub2.models import MatchResult, SourceSubtitleCandidate, SubtitleLine, SubtitlePair
from meocosub2.ocr_fallback import run_ocr_fallback
from meocosub2.plate import Plate
from meocosub2.playback_capture import PlaybackCapture, PlaybackCaptureError
from meocosub2.playback_observation import PlaybackObserver
from meocosub2.presentation import PresentationTrack
from meocosub2.resolution import MATCHED, TRANSLATED, Resolution, display_position_ms, target_frame
from meocosub2.semantic import SemanticError, SemanticIndex
from meocosub2.source_track import SourceTrackTranslation
from meocosub2.standing_text import StandingText
from meocosub2.subtitle_gate import LineChange, SubtitleGate
from meocosub2.target_follower import TargetTrackFollower
from meocosub2.timeline import SEEK_SCORE, PlaybackState, PlaybackTimeline
from meocosub2.translator import is_untranslatable

logger = logging.getLogger(__name__)

# A candidate has to win by this much before the session commits to it, or by
# agreeing with itself across this many reads.
AUTO_LOCK_SCORE = 92.0
AUTO_CONFIRM_HITS = 2
AUTO_UNLOCK_MISSES = 3
# Consecutive empty reads before the overlay clears. One blank frame is a cue
# transition; several in a row mean nothing is on screen.
CLEAR_AFTER_EMPTY_READS = 3
# How long to wait before looking again at which candidate is being followed.
# Locking onto one is what a whole run of reads decides, so this costs nothing
# to check slowly.
FOLLOW_POLL_S = 1.0
# How far ahead of the clock the plate is drawn, negative to hold it back.
# The clock does not need help arriving early: it anchors at the moment a cue
# was first seen rather than the moment it was recognised, which already takes
# the capture and OCR delay out of it. Measured against a real player twice,
# each run about half a second ahead of the dialogue, so the plate waits.
DISPLAY_LEAD_MS = -650
# The longest the renderer sleeps in one go. Every cue boundary is still woken
# for exactly, and a nudge still wakes it at once; this only bounds how stale
# the viewer's own offset can be, because changing it moves every boundary the
# renderer has already worked out and nothing tells it so. Redrawing the line
# already on the plate broadcasts nothing, so the extra wakes cost a comparison.
RETIME_CHECK_S = 0.2

Broadcast = Callable[[str, str], Awaitable[None]]
DebugBroadcast = Callable[[dict[str, object]], Awaitable[None]]
RegionSource = Callable[[], tuple[int, ...]]
BiasSource = Callable[[], int]
TranslatorFactory = Callable[[], Awaitable[LiveTranslator]]
# Supplied by whoever starts the session rather than reached for here, so a
# session can be run - and tested - without an embedding engine behind it.
SemanticFactory = Callable[[], Awaitable[SemanticIndex]]


class CandidateSession:
    """Matches OCR against source candidates and resolves their presentation tracks.

    With one candidate this is a straight match. With several it locks onto the
    one that agrees with the screen and unlocks when it stops agreeing, so a
    wrong release or a mismatched cut does not pin the session to bad timings.
    """

    mode = "candidates"

    def __init__(
        self,
        candidates: list[SourceSubtitleCandidate],
        config: AppConfig,
        translator: TranslatorFactory,
        semantic: SemanticFactory | None = None,
        bias_source: BiasSource | None = None,
    ) -> None:
        self._matchers = {
            candidate.result_id: SubtitleMatcher(
                candidate.pair.source_lines,
                config.fuzzy_threshold,
                config.match_window_size,
                config.match_window_backward,
                target_language=config.target_language,
            )
            for candidate in candidates
        }
        self._pairs = {candidate.result_id: candidate.pair for candidate in candidates}
        self._open_translator = translator
        self._open_index = semantic
        # Read rather than captured: the viewer retimes the plate from the live
        # controls while the session runs, the same way they reselect the capture region.
        self._bias_ms = bias_source or (lambda: config.sync_bias_ms)
        self._timeline = PlaybackTimeline()
        self._locked: str | None = next(iter(self._matchers)) if len(self._matchers) == 1 else None
        self._pending: str = ""
        self._pending_hits = 0
        self._misses = 0
        self._semantic: SemanticIndex | None = None
        self._semantic_build: asyncio.Task[None] | None = None
        self._confirmed_read: tuple[str, int] | None = None
        self._read_at: float | None = None
        self._cue_matched = False
        self._answers_changed = False

    def change_answers(self, pairs: dict[str, SubtitlePair]) -> None:
        """Answer from other translations of the same source lines.

        The place in the file and what matched so far stay as they are.
        """
        for result_id, pair in pairs.items():
            self._matchers[result_id].subtitles = pair.source_lines
        self._pairs = dict(pairs)
        self._answers_changed = True

    def take_changed_answers(self) -> bool:
        changed, self._answers_changed = self._answers_changed, False
        if changed:
            # A caption can hold two lines of the file, and both need their new answer.
            for matcher in self._matchers.values():
                matcher.clear_cue()
        return changed

    @property
    def presentation(self) -> PresentationTrack | None:
        if self._locked is None:
            return None
        pair = self._pairs[self._locked]
        generated = pair.source_translation
        if generated is not None and generated.presentation is not None:
            return generated.presentation
        return pair.presentation

    @property
    def source_translation(self) -> SourceTrackTranslation | None:
        return self._pairs[self._locked].source_translation if self._locked is not None else None

    @property
    def independent_target(self) -> bool:
        track = self.presentation
        return track is not None and bool(track.target_lines)

    @property
    def followed_lines(self) -> list[SubtitleLine]:
        """The source lines of the candidate being followed, empty until one is."""
        if self._locked is None:
            return []
        return self._matchers[self._locked].subtitles

    async def translate_from_file(self, text: str, pairs: list[tuple[str, str]]) -> str:
        translator = await self._open_translator()
        return await translator.translate_from_file(text, pairs)

    def close(self) -> None:
        if self._semantic_build is not None:
            self._semantic_build.cancel()

    def _open_semantic(self) -> None:
        """Start encoding the locked candidate, if that has not been tried yet.

        In the background: starting the engine and encoding a whole file takes
        seconds, and the capture loop cannot stop for them. Until it finishes,
        reads are matched on text alone, which is what a session did before this
        model existed. It is attempted once - a machine without the model, or
        without the engine, is not going to acquire either mid-session.
        """
        if self._open_index is None or self._locked is None or self._semantic_build is not None:
            return
        lines = [line.text for line in self._matchers[self._locked].subtitles]
        self._semantic_build = asyncio.create_task(self._build_semantic(self._open_index, lines))

    async def _build_semantic(self, open_index: SemanticFactory, lines: list[str]) -> None:
        try:
            index = await open_index()
            await index.build(lines)
        except asyncio.CancelledError:
            raise
        except (EngineInstallError, EngineStartError, SemanticError) as error:
            # Matching by meaning improves a session; it is not required for
            # one. Without it, reads are matched on text alone.
            logger.warning("Matching by meaning is unavailable this session: %s", error)
            return
        self._semantic = index

    def saw_new_cue(self, at: float | None = None) -> None:
        self._read_at = at
        self._confirmed_read = None
        self._cue_matched = False
        self._timeline.saw_new_cue(at)

    def saw_same_cue(self, at: float | None = None) -> None:
        self._read_at = at
        self._timeline.saw_same_cue(at)

    def begin_capture(self, at: float) -> None:
        self._read_at = at
        self._timeline.begin_capture(at)

    def observe_playback(
        self,
        state: PlaybackState,
        at: float,
        state_since: float | None = None,
        received_at: float | None = None,
    ) -> None:
        self._timeline.observe_playback(state, at, state_since, received_at)

    def clear_cue(self) -> None:
        self._confirmed_read = None
        self._cue_matched = False
        self._timeline.clear_cue()
        for matcher in self._matchers.values():
            matcher.clear_cue()

    def confirm_read(self, text: str, seen_at: float | None = None) -> None:
        if (
            self._confirmed_read is not None
            and self._confirmed_read[0] == self._locked
            and self._matchers[self._confirmed_read[0]].is_repeated_frame(text)
        ):
            self._timeline.confirm_visible_cue(self._confirmed_read[1], seen_at)

    def status(self) -> dict[str, object]:
        timeline = self._timeline.status()
        return {
            "predictedMs": timeline.predicted_ms,
            "driftMs": timeline.drift_ms,
            "anchored": timeline.anchored,
            "lockedCandidateId": self._locked,
        }

    async def match(self, ocr_text: str, follow: bool = True) -> Resolution | None:
        self._open_semantic()
        previous_start = self._timeline.anchor_ms
        winner, result = await self._match(ocr_text)
        if winner is None or result is None:
            return self.line_now() if follow else None
        self._cue_matched = True
        covers_through = result.line_index + result.span - 1
        covered = self._matchers[winner].subtitles[result.line_index : covers_through + 1]
        strong = result.score >= SEEK_SCORE or result.confidence == BOTH
        if strong:
            self._confirmed_read = winner, max(line.end_ms for line in covered)
            if result.start_ms == previous_start:
                self.confirm_read(ocr_text, self._read_at)
        detail: dict[str, object] = {
            "matchIdx": result.line_index,
            "matchScore": round(result.score, 1),
            "matchSpan": result.span,
            "matchSrc": result.source_text[:60],
            "matchBy": result.confidence,
            "telling": result.telling,
            "candidateId": winner,
            # A weak read may follow the clock, but must not suppress a later
            # clean read of this cue or certify its continued presence.
            "confirmed": strong,
            **self.status(),
        }
        if self.independent_target:
            resolution = self.line_now()
            if resolution is not None:
                resolution.detail.update(detail)
            return resolution
        covers_until_ms = max(line.end_ms for line in covered) + FOLLOW_GRACE_MS
        if result.translated:
            return Resolution(
                text=result.target_text,
                matched=True,
                covers_through=covers_through,
                covers_until_ms=covers_until_ms,
                detail=detail,
            )
        # The file carries this line but nothing paired with it. Translating the
        # subtitle's own words beats translating the read: same sentence, none
        # of the OCR damage.
        return Resolution(
            translate=result.source_text,
            matched=True,
            covers_through=covers_through,
            covers_until_ms=covers_until_ms,
            detail=detail,
        )

    @property
    def anchored(self) -> bool:
        return self._locked is not None and self._timeline.anchored

    def clock_ms(self, now: float | None = None) -> int | None:
        """Where the plate reads from, which is a little behind the video.

        Every caller that draws or schedules goes through here, so the line that
        is shown and the moment it is scheduled to change cannot disagree.

        The measured lag and the viewer's own offset add up: both answer the same
        question, and the viewer is correcting what the measurement did not cover
        for their player.
        """
        return display_position_ms(self._timeline, DISPLAY_LEAD_MS, self._bias_ms(), now)

    @property
    def followed_position(self) -> int | None:
        """How far into the followed file the video has reached, None until placed."""
        position = self.clock_ms()
        if self._locked is None or position is None:
            return None
        return self._matchers[self._locked].position_at(position)

    def seconds_to_next_line(self) -> float | None:
        """How long until the file's line changes; None when nothing is placed."""
        position = self.clock_ms()
        if self._locked is None or position is None:
            return None
        track = self.presentation
        change = (
            track.next_change_ms(position)
            if track is not None and track.target_lines
            else self._matchers[self._locked].next_change_ms(position)
        )
        return None if change is None else max(0.0, (change - position) / 1000)

    def line_now(self, position_ms: int | None = None) -> Resolution | None:
        """Resolve the current source clock through the chosen presentation owner.

        Independent target intervals also answer with explicit silence. Sessions
        using only source-aligned translations retain their source cue behavior.
        """
        position = self.clock_ms() if position_ms is None else position_ms
        if self._locked is None or position is None:
            return None
        track = self.presentation
        if track is not None and track.target_lines:
            return target_frame(track, position, {"candidateId": self._locked, **self.status()})
        result = self._matchers[self._locked].line_at(position)
        if result is None:
            return Resolution(text="", matched=True, detail=dict(self.status()))
        return Resolution(
            text=result.target_text if result.translated else "",
            translate="" if result.translated else result.source_text,
            matched=True,
            covers_through=result.line_index + result.span - 1,
            detail={
                "matchIdx": result.line_index,
                "matchSrc": result.source_text[:60],
                "candidateId": self._locked,
                "confirmed": False,
                **self.status(),
            },
        )

    async def translate(self, text: str) -> str:
        translator = await self._open_translator()
        return await translator.translate(text)

    async def translate_resolution(self, resolution: Resolution) -> str:
        candidate = resolution.detail.get("candidateId")
        index = resolution.detail.get("matchIdx")
        if (
            candidate == self._locked
            and isinstance(index, int)
            and index == resolution.covers_through
        ):
            generation = self.source_translation
            if generation is not None:
                return await generation.translate_cue(index, self.translate_from_file)
        return await self.translate(resolution.translate)

    async def _match(self, ocr_text: str) -> tuple[str | None, MatchResult | None]:
        window = self._timeline.window_ms()
        position = self._timeline.cue_position_ms
        # Repairing a first failed read keeps its onset. Only another file cue
        # within an already matched gate cue uses the latest capture time.
        read_at = self._read_at if self._cue_matched else None
        if self._locked is not None:
            matcher = self._matchers[self._locked]
            # An unchanged read supplies no new evidence against this candidate.
            if matcher.is_repeated_frame(ocr_text):
                self.confirm_read(ocr_text, self._read_at)
                return None, None
            self._confirmed_read = None
            result = await matcher.match_best(ocr_text, window, self._semantic, position)
            if result is not None and self._timeline.accepts(
                result.start_ms,
                result.line_index,
                result.score,
                confident=result.confidence == BOTH,
                seen_at=read_at if result.start_ms != self._timeline.anchor_ms else None,
            ):
                self._misses = 0
                return self._locked, result
            self._misses += 1
            if len(self._matchers) == 1 or self._misses < AUTO_UNLOCK_MISSES:
                return None, None
            logger.debug(
                "Unlocking subtitle candidate %s after %d misses", self._locked, self._misses
            )
            self._locked = None
            self._misses = 0

        # Candidates are separated on text alone: the semantic index is built
        # for the one that wins, so there is none to consult until it has.
        best_id, best = "", None
        for result_id, matcher in self._matchers.items():
            result = matcher.match(ocr_text, window, position)
            if result is not None and (best is None or result.score > best.score):
                best_id, best = result_id, result
        if best is None:
            return None, None

        if best.score >= AUTO_LOCK_SCORE:
            self._lock(best_id)
        elif best_id == self._pending:
            self._pending_hits += 1
            if self._pending_hits >= AUTO_CONFIRM_HITS:
                self._lock(best_id)
        else:
            self._pending, self._pending_hits = best_id, 1
        if self._locked != best_id:
            # Only a locked candidate is trusted enough to put text on screen.
            return None, None
        if not self._timeline.accepts(
            best.start_ms,
            best.line_index,
            best.score,
            seen_at=read_at if best.start_ms != self._timeline.anchor_ms else None,
        ):
            return None, None
        return best_id, best

    def _lock(self, result_id: str) -> None:
        logger.debug("Locked subtitle candidate %s", result_id)
        # An index built for the candidate being left behind holds vectors for a
        # different subtitle file, and its row numbers mean different lines
        # there. Kept, it would let the new candidate anchor on an unrelated
        # line; dropped, the next read starts building an index for this one.
        self.close()
        self._semantic = None
        self._semantic_build = None
        self._confirmed_read = None
        self._cue_matched = False
        self._locked = result_id
        self._pending, self._pending_hits, self._misses = "", 0, 0


class DirectTranslationSession:
    """Translates what OCR reads, with no source subtitle file to match against."""

    mode = "translation"

    def __init__(
        self,
        target_lines: list[SubtitleLine],
        config: AppConfig,
        translator: TranslatorFactory,
        bias_source: BiasSource | None = None,
    ) -> None:
        self._open_translator = translator
        self.target = (
            TargetTrackFollower(target_lines, config, bias_source or (lambda: config.sync_bias_ms))
            if target_lines
            else None
        )

    @property
    def independent_target(self) -> bool:
        return self.target is not None

    def saw_new_cue(self, at: float) -> None:
        if self.target:
            self.target.new_cue(at)

    def saw_same_cue(self, at: float) -> None:
        if self.target:
            self.target.same_cue(at)

    def begin_capture(self, at: float) -> None:
        if self.target:
            self.target.timeline.begin_capture(at)

    def observe_playback(
        self,
        state: PlaybackState,
        at: float,
        state_since: float | None = None,
        received_at: float | None = None,
    ) -> None:
        if self.target:
            if state is PlaybackState.INVALIDATED:
                self.target.reset()
            self.target.timeline.observe_playback(state, at, state_since, received_at)

    def clear_cue(self) -> None:
        if self.target:
            self.target.clear_cue()

    def status(self) -> dict[str, object]:
        return {}

    @property
    def anchored(self) -> bool:
        return self.target is not None and self.target.timeline.anchored

    def clock_ms(self, now: float | None = None) -> int | None:
        return self.target.position_ms(DISPLAY_LEAD_MS, now) if self.target else None

    def line_now(self, position_ms: int | None = None) -> Resolution | None:
        position = self.clock_ms() if position_ms is None else position_ms
        return (
            target_frame(self.target.track, position, {})
            if self.target and position is not None
            else None
        )

    def seconds_to_next_line(self) -> float | None:
        position = self.clock_ms()
        if self.target is None or position is None:
            return None
        change = self.target.track.next_change_ms(position)
        return None if change is None else max(0.0, (change - position) / 1000)

    def close(self) -> None:
        return None

    async def match(self, ocr_text: str, follow: bool = True) -> Resolution | None:
        # Nothing to match against until the read has been translated, so every
        # read takes the slow path.
        return None

    async def translate_read(self, text: str) -> str:
        translator = await self._open_translator()
        return await translator.translate(text)

    async def translate(self, text: str) -> str:
        translation = await self.translate_read(text)
        return self.target.answer(translation, 0, current=False) if self.target else translation


Session = CandidateSession | DirectTranslationSession


@dataclass
class _Screen:
    """What the plate is showing, and which read put it there."""

    seq: int = 0
    text: str = ""
    matched: bool = False
    # Whether the read itself matched, rather than the clock placing the line.
    # A followed line is right about as often as the anchor is, so reads of the
    # same cue keep trying to match until one of them confirms it.
    confirmed: bool = False
    # The last file line a confirmed match covered. A read can match a cue the
    # file splits across two lines, and the clock only ever answers with one of
    # them, so the clock waits until it has moved past the whole match.
    covers_through: int | None = None
    covers_until_ms: int | None = None


async def wait_for_redraw(event: asyncio.Event, timeout: float) -> None:
    # Keep the wait inside the renderer task so cancellation at the same
    # instant as a capture wakeup cannot be lost (Python 3.11 wait_for race).
    with suppress(TimeoutError):
        async with asyncio.timeout(timeout):
            await event.wait()


async def run_session_loop(
    session: Session,
    config: AppConfig,
    broadcast: Broadcast,
    debug_broadcast: DebugBroadcast | None = None,
    region_source: RegionSource | None = None,
    match_report: MatchReport | None = None,
) -> None:
    # Read the region every frame: the live controls can reselect it without stopping.
    read_region = region_source or (lambda: tuple(config.capture_region))
    interval_s = config.capture_interval_ms / 1000
    if isinstance(session, DirectTranslationSession) and session.target is None:
        standing = StandingText()

        async def read_text(region: tuple[int, ...]) -> str:
            try:
                image = await asyncio.to_thread(capture_region, region)
            except Exception as error:
                raise PlaybackCaptureError("OCR fallback capture unavailable") from error
            standing.follow(region)
            return await ocr_image(
                image, config.ocr_source, engine=config.ocr_engine, standing=standing
            )

        async def publish_fallback(text: str) -> None:
            await broadcast(text, TRANSLATED if text else MATCHED)

        try:
            await run_ocr_fallback(
                read_region,
                read_text,
                session.translate_read,
                publish_fallback,
                interval_s,
                config.translation_timeout_s,
                debug_broadcast,
            )
        finally:
            session.close()
        return

    gate = SubtitleGate(require_stable_read=isinstance(session, DirectTranslationSession))
    playback_capture = PlaybackCapture(PlaybackObserver())
    target = session.target if isinstance(session, DirectTranslationSession) else None
    match_status = MatchStatus(match_report, 0 if target is not None else AGREEING_LINES)
    plate = Plate(broadcast, match_status)
    screen = _Screen()
    pending: asyncio.Task[None] | None = None
    pending_cue: tuple[str, int, int] | None = None
    pending_seq = -1
    empty_reads = 0
    iteration = 0

    async def show(text: str, source: str) -> bool:
        if text == screen.text and source == (MATCHED if screen.matched else TRANSLATED):
            return False
        screen.text = text
        screen.matched = source == MATCHED
        await plate.draw(text, source)
        if text:
            diagnostics.displayed(diagnostics.cue.get())
        return True

    async def publish(text: str, source: str, seq: int) -> None:
        if seq != screen.seq or not text:
            return
        # A matched line is the better answer for this read; a translation that
        # arrives after it is stale by the time it lands.
        if source == TRANSLATED and (screen.matched or session.anchored):
            return
        await show(text, source)

    async def clear_plate(keep_cue: bool = False) -> None:
        nonlocal pending, pending_cue
        # Read as new, the same words reach live translation, but set a running clock back.
        if not keep_cue:
            gate.clear()
            session.clear_cue()
        if pending is not None:
            pending.cancel()
            pending = None
        screen.seq += 1
        screen.confirmed = False
        screen.covers_through = None
        screen.covers_until_ms = None
        pending_cue = None
        screen.matched = keep_cue
        if screen.text:
            screen.text = ""
            await plate.draw("", MATCHED)

    async def render_from_the_clock() -> None:
        """Play the file forward, once a match has said where the video is.

        A read places the video; it is not what draws it. OCR misses lines - a
        frame caught mid-fade, white text over a white background - and drawing
        only what a read returned left those lines blank and every other line a
        beat late.

        Each line is drawn at the timestamp the file gives it rather than on a
        poll, because fast dialogue changes cue faster than any poll worth
        running would notice. `nudge` covers the other half: a read can move the
        anchor at any time, which moves every boundary after it.
        """
        nonlocal pending, pending_cue, pending_seq
        while True:
            waiting = session.seconds_to_next_line()
            await wait_for_redraw(
                nudge, RETIME_CHECK_S if waiting is None else min(waiting, RETIME_CHECK_S)
            )
            nudge.clear()
            diagnostics.cue.set(diagnostics.CueTiming())
            await match_status.observe(session.anchored)
            if not session.anchored:
                if target is not None:
                    diagnostics.cue.set(target.live_timing)
                    await show(target.live_text, TRANSLATED)
                elif screen.matched:
                    await clear_plate()
                continue
            position = session.clock_ms()
            line = session.line_now(position) if position is not None else None
            if line is None:
                if not session.anchored:
                    await clear_plate()
                continue
            covered, reached = screen.covers_through, line.covers_through
            if (
                not session.independent_target
                and covered is not None
                and (reached is None or reached <= covered)
                and position is not None
                and screen.covers_until_ms is not None
                and position <= screen.covers_until_ms
            ):
                # A read matched this cue outright, which is the better answer
                # for it - and a match can cover a pair of file lines where the
                # clock names only one. The clock takes over past the match, and
                # a gap inside it is the two files breaking their cues
                # differently rather than silence.
                continue
            if line.translate:
                cue = cue_key(line)
                if cue == pending_cue and pending_seq == screen.seq:
                    continue
                if pending is not None:
                    pending.cancel()
                screen.seq += 1
                screen.confirmed = False
                screen.covers_through = None
                screen.covers_until_ms = None
                if cue != pending_cue and screen.text:
                    await show("", MATCHED)
                pending_cue, pending_seq = cue, screen.seq
                pending = start_translation(line, screen.seq)
                continue
            if pending_cue is not None:
                if pending is not None:
                    pending.cancel()
                    pending = None
                pending_cue = None
            if await show(line.text, MATCHED):
                # A clock transition lets similar OCR reads confirm the source
                # again: REPEAT alone cannot prove the same dialogue is still up.
                # The sequence also invalidates translations still in flight.
                screen.seq += 1
                screen.confirmed = False
                screen.covers_through = None
                screen.covers_until_ms = None

    async def translate_into(resolution: Resolution, seq: int) -> None:
        translating = monotonic()
        try:
            if isinstance(session, CandidateSession):
                translated = await session.translate_resolution(resolution)
            else:
                translated = await session.translate(resolution.translate)
        except asyncio.CancelledError:
            raise
        except Exception:
            diagnostics.failed("TRANSLATION_FAILED")
            logger.exception("Translating cue failed (input_chars=%d)", len(resolution.translate))
            translated = ""
        if seq != screen.seq or asyncio.current_task() is not pending:
            return
        if resolution.matched and not session.anchored:
            return
        if session.independent_target and session.anchored:
            nudge.set()
            return
        if not translated:
            await show("", MATCHED)
            return
        if timing := diagnostics.cue.get():
            timing.translation = monotonic() - translating
        await publish(translated, resolution.source, seq)

    def start_translation(resolution: Resolution, seq: int) -> asyncio.Task[None]:
        return asyncio.create_task(translate_into(resolution, seq))

    def cue_key(resolution: Resolution) -> tuple[str, int, int] | None:
        candidate = resolution.detail.get("candidateId")
        first = resolution.detail.get("matchIdx")
        if (
            not isinstance(candidate, str)
            or not isinstance(first, int)
            or resolution.covers_through is None
        ):
            return None
        return candidate, first, resolution.covers_through

    async def handle(ocr_text: str, fresh: bool) -> dict[str, object]:
        nonlocal pending, pending_cue, pending_seq
        if isinstance(session, DirectTranslationSession) and target is not None:
            if fresh:
                target.submit(ocr_text, session.translate_read, nudge)
            return {}
        # A read of a cue already on screen may only improve on it by matching
        # outright. Letting the clock answer again would swap the line mid-cue,
        # as soon as the prediction crossed into the next one.
        resolution = await session.match(ocr_text, follow=fresh)
        await match_status.observe(session.anchored, resolution.detail if resolution else {})
        if resolution is None:
            if not fresh:
                # A read of a cue already on screen only gets a second chance at
                # matching; it is not worth a second trip to the model.
                return {}
            resolution = Resolution(translate=ocr_text)
        if session.independent_target and session.anchored:
            if pending is not None:
                pending.cancel()
                pending = None
            if resolution.detail.get("confirmed"):
                screen.confirmed = True
            # Matching and scheduled rendering resolve the same target intervals,
            # including silence. Source spans cannot hold a target cue on screen.
            screen.covers_through = None
            screen.covers_until_ms = None
            pending_cue = None
            await show(resolution.text, MATCHED)
            return resolution.detail
        if resolution.text:
            if pending is not None:
                pending.cancel()
                pending = None
            pending_cue = None
            if resolution.detail.get("confirmed"):
                screen.confirmed = True
                screen.covers_through = resolution.covers_through
                screen.covers_until_ms = resolution.covers_until_ms
            await publish(resolution.text, resolution.source, screen.seq)
            return resolution.detail
        if session.anchored and not resolution.matched:
            # The clock is drawing the plate and the file has no line here, so
            # the video is between cues however it looked to OCR. A translation
            # would only be wiped by the next redraw.
            return resolution.detail
        if not fresh and pending is not None and not pending.done():
            return resolution.detail
        if not resolution.translate:
            return resolution.detail
        cue = cue_key(resolution) if resolution.matched else None
        if cue is not None and cue == pending_cue and pending_seq == screen.seq:
            return resolution.detail
        if pending is not None:
            pending.cancel()
        if cue is not None and cue != pending_cue and screen.text:
            await show("", MATCHED)
        pending_cue, pending_seq = cue, screen.seq
        pending = start_translation(resolution, screen.seq)
        return resolution.detail

    async def fill_ahead() -> None:
        if not isinstance(session, CandidateSession):
            return

        def busy() -> bool:
            return pending is not None and not pending.done()

        finished: list[list[SubtitleLine]] = []
        while True:
            following = session.followed_lines
            track = session.presentation
            done = any(lines is following for lines in finished)
            if following and track is not None and not done:
                generation = session.source_translation
                if generation is not None:
                    # A first live read must get the only engine slot before background work.
                    await first_capture.wait()
                    outcome = await generation.fill(
                        session.translate_from_file,
                        busy,
                        redraw,
                        lambda: session.followed_position,
                        lambda current=following: session.followed_lines is current,
                    )
                    if session.followed_lines is following:
                        finished.append(following)
                else:
                    outcome = await fill_gaps(
                        lambda: session.followed_lines,
                        session.translate_from_file,
                        busy,
                        redraw,
                        lambda: session.followed_position,
                        answer=track.answer,
                    )
                if outcome.completed:
                    finished.append(following)
                if outcome.engine_failed:
                    diagnostics.failed("TRANSLATION_FAILED")
                    return
                continue
            await asyncio.sleep(FOLLOW_POLL_S)

    first_capture = asyncio.Event()
    nudge = asyncio.Event()

    async def redraw() -> None:
        nudge.set()

    renderer = asyncio.create_task(render_from_the_clock())
    filler = asyncio.create_task(fill_ahead())
    try:
        while True:
            iteration += 1
            started = monotonic()
            ocr_text = ""
            change: LineChange | None = None
            detail: dict[str, object] = {}
            try:
                if isinstance(session, CandidateSession) and session.take_changed_answers():
                    await clear_plate(keep_cue=session.anchored)
                region = read_region()
                session.begin_capture(started)
                image, playback = await playback_capture.capture(capture_region, region, started)
                received_at = monotonic()
                session.observe_playback(
                    playback, started, playback_capture.state_since, received_at
                )
                ocr_text = await ocr_image(image, config.ocr_source, engine=config.ocr_engine)
                diagnostics.cue.set(diagnostics.CueTiming(started, monotonic() - received_at))
                combined = playback_capture.observe_text(ocr_text, started, playback)
                if combined is not playback:
                    session.observe_playback(
                        combined, started, playback_capture.state_since, received_at
                    )
                if target is not None and playback is PlaybackState.INVALIDATED:
                    await clear_plate()
                    ocr_text = ""
                elif target is None and screen.matched and not session.anchored:
                    await clear_plate()

                if is_untranslatable(ocr_text):
                    gate.interrupt_read()
                    empty_reads += 1
                    if empty_reads == CLEAR_AFTER_EMPTY_READS:
                        gate.clear()
                        session.clear_cue()
                        screen.confirmed = False
                        screen.covers_through = None
                        screen.covers_until_ms = None
                    # While the clock is running it decides what is on screen.
                    # A read comes back empty often enough - a frame caught
                    # mid-fade, pale text over a pale background - that letting
                    # it blank the plate loses lines that are plainly there.
                    if empty_reads >= CLEAR_AFTER_EMPTY_READS and not session.anchored:
                        await clear_plate()
                else:
                    empty_reads = 0
                    change = gate.classify(ocr_text, started)
                    if change is LineChange.REPEAT:
                        session.saw_same_cue(started)
                        # A changed read can repair OCR damage or identify another
                        # file cue even when the gate considers its wording similar.
                        if not screen.confirmed or isinstance(session, CandidateSession):
                            detail = await handle(ocr_text, fresh=False)
                    elif change is not LineChange.UNSTABLE:
                        gate.remember(ocr_text)
                        screen.seq += 1
                        if not (session.independent_target and session.anchored):
                            screen.matched = False
                        screen.confirmed = False
                        screen.covers_through = None
                        screen.covers_until_ms = None
                        # Timed from before the capture, not from after the
                        # OCR: the recognising is what puts a read behind the
                        # picture, and the clock should not inherit it.
                        session.saw_new_cue(gate.first_seen if target is not None else started)
                        detail = await handle(ocr_text, fresh=True)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                diagnostics.failed(
                    "CAPTURE_FAILED" if isinstance(error, PlaybackCaptureError) else "OCR_FAILED"
                )
                if isinstance(error, PlaybackCaptureError):
                    session.observe_playback(PlaybackState.INVALIDATED, started)
                    if target is not None:
                        await clear_plate()
                logger.exception("Capture loop #%d failed (ocr=%r)", iteration, ocr_text[:60])

            first_capture.set()
            nudge.set()
            model_line = bool(screen.text) and not screen.matched
            await match_status.observe(
                session.anchored, detail, change is LineChange.NEW, model_line
            )
            await plate.follow_status()

            if debug_broadcast is not None:
                await debug_broadcast(
                    {
                        "iteration": iteration,
                        "ocrText": ocr_text[:120],
                        "change": change.value if change else "empty",
                        "displayed": screen.text[:60],
                        "source": MATCHED if screen.matched else TRANSLATED,
                        "elapsedMs": int((monotonic() - started) * 1000),
                        "playingConfidence": round(playback_capture.confidence, 3),
                        **detail,
                    }
                )
            await asyncio.sleep(max(0.0, interval_s - (monotonic() - started)))
    finally:
        session.close()
        tasks = [renderer, filler]
        if pending is not None:
            tasks.append(pending)
        if target is not None and target.worker is not None:
            tasks.append(target.worker)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
