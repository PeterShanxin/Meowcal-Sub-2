import pytest

from meocosub2.timeline import (
    AGREEING_OFFSET_MS,
    ANCHOR_ABANDON_MISSES,
    ANCHOR_MAX_AGE_S,
    CUE_HOLD_S,
    PlaybackState,
    PlaybackTimeline,
)


def anchored_at(start_ms: int, index: int = 10, now: float = 0.0) -> PlaybackTimeline:
    timeline = PlaybackTimeline()
    read(timeline, start_ms, index, score=100.0, now=now)
    assert timeline.anchored
    return timeline


def read(timeline: PlaybackTimeline, start_ms: int, index: int, score: float, now: float) -> bool:
    """A match, offered the way the capture loop offers one.

    The loop reports the cue before it reports what matched in it, and the clock
    anchors to when the cue appeared rather than to when it was recognised.
    """
    timeline.saw_new_cue(now=now)
    return timeline.accepts(start_ms, index, score, now=now)


def test_an_unanchored_timeline_has_nothing_to_offer_the_matcher() -> None:
    timeline = PlaybackTimeline()
    assert timeline.window_ms(now=0.0) is None
    assert timeline.predicted_ms(now=0.0) is None
    assert not timeline.anchored


def test_abandoned_anchor_does_not_turn_same_frame_variants_into_new_observations():
    timeline = anchored_at(600_000)
    timeline.saw_new_cue(now=3)
    for attempt in range(ANCHOR_ABANDON_MISSES):
        now = 3 + attempt / 4
        timeline.saw_same_cue(now=now)
        assert not timeline.accepts(1_200_000, 400, 70, now=now)
    assert not timeline.anchored
    timeline.saw_same_cue(now=5)
    assert not timeline.accepts(1_200_000, 400, 95, now=5)
    timeline.saw_same_cue(now=5.5)
    assert not timeline.accepts(1_200_500, 401, 95, now=5.5)
    assert not timeline.anchored


def test_a_near_exact_first_match_anchors_on_its_own() -> None:
    timeline = anchored_at(600_000)
    assert timeline.anchored
    assert timeline.predicted_ms(now=0.0) == 600_000


def test_a_new_observation_of_the_same_file_cue_can_correct_its_onset() -> None:
    timeline = anchored_at(600_000)
    assert read(timeline, 600_000, 10, 100, now=3)
    assert timeline.position_ms(now=3) == 600_000


def test_capture_changes_before_initial_lock_do_not_require_recovery() -> None:
    timeline = PlaybackTimeline()
    timeline.observe_playback(PlaybackState.INVALIDATED, now=0)
    assert read(timeline, 600_000, 10, 100, now=0.25)


def test_the_prediction_advances_with_the_wall_clock() -> None:
    timeline = anchored_at(600_000)
    assert timeline.predicted_ms(now=4.0) == 604_000


def test_motion_keeps_an_unchanged_cue_from_freezing_the_clock() -> None:
    timeline = anchored_at(600_000)
    for second in range(1, 31):
        timeline.observe_playback(PlaybackState.ADVANCING, now=float(second))
        timeline.saw_same_cue(now=float(second))
    assert timeline.position_ms(now=30) == 630_000


def test_motion_does_not_rewrite_when_an_ocr_cue_first_appeared() -> None:
    timeline = anchored_at(600_000)
    timeline.saw_new_cue(now=3)
    timeline.observe_playback(PlaybackState.ADVANCING, now=4)
    assert timeline.cue_position_ms == 603_000
    assert timeline.accepts(603_000, 11, 100, now=4)
    assert timeline.predicted_ms(now=4) == 604_000


def test_continuous_motion_supports_a_long_dialogue_free_scene() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    for second in range(1, 121):
        timeline.observe_playback(PlaybackState.ADVANCING, now=float(second))
    assert timeline.position_ms(now=120) == 720_000


def test_motion_does_not_certify_a_subtitle_identity_forever() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    for second in range(1, 302):
        timeline.observe_playback(PlaybackState.ADVANCING, now=float(second))
        timeline.position_ms(now=float(second))
    assert timeline.position_ms(now=302) is None
    assert not read(timeline, 900_000, 40, 100, now=302)
    assert read(timeline, 903_000, 41, 100, now=305)


def test_a_late_activity_sample_cannot_revive_an_expired_anchor() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.ADVANCING, now=100)
    assert timeline.position_ms(now=100) is None


def test_recent_strong_cue_can_corroborate_recovery_after_a_brief_unknown_gap() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=1)
    assert timeline.position_ms(now=5) is None
    assert read(timeline, 605_000, 11, 100, now=5)
    assert timeline.position_ms(now=5) == 605_000


@pytest.mark.parametrize(
    "start_ms,index,score,at",
    [
        (670_000, 11, 100, 5),
        (605_000, 11, 70, 5),
        (605_000, 10, 100, 5),
        (605_000, 9, 100, 5),
        (616_000, 11, 100, 16),
    ],
    ids=["inconsistent-offset", "weak", "same-cue", "backward", "old-evidence"],
)
def test_ambiguous_recovery_still_requires_recent_progressing_strong_agreement(
    start_ms, index, score, at
) -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=1)
    assert timeline.position_ms(now=5) is None
    assert not read(timeline, start_ms, index, score, now=at)
    assert not timeline.anchored


def test_capture_invalidation_does_not_reuse_pre_loss_corroboration() -> None:
    timeline = anchored_at(600_000)
    timeline.observe_playback(PlaybackState.INVALIDATED, now=5)
    assert not read(timeline, 605_000, 11, 100, now=5)
    assert not timeline.anchored


@pytest.mark.parametrize("state_since", [None, 29.75])
@pytest.mark.parametrize("previous_motion", [False, True])
def test_motion_resumes_from_the_bounded_visible_cue_position(
    monkeypatch, state_since, previous_motion
) -> None:
    import meocosub2.timeline as module

    now = 0.0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    timeline = anchored_at(600_000)
    if previous_motion:
        timeline.observe_playback(PlaybackState.ADVANCING, now)
    for step in range(1, 121):
        now = step / 4
        timeline.observe_playback(PlaybackState.UNCERTAIN, now)
        timeline.saw_same_cue(now)
        timeline.confirm_visible_cue(608_000, now)
    expected = 607_999 if previous_motion else 600_000
    assert timeline.position_ms(now) == expected

    now = 30.25
    timeline.observe_playback(PlaybackState.ADVANCING, now, state_since=state_since)
    assert expected <= timeline.position_ms(now) <= expected + 500


def test_uncertainty_after_motion_withholds_timed_cues_without_claiming_pause() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.ADVANCING, now=10)
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=11)
    assert timeline.position_ms(now=11.5) == 611_500
    assert timeline.position_ms(now=15) is None
    # Stillness cannot tell a paused frame from a silent static playing shot.
    # Returning activity therefore cannot safely count or subtract this gap.
    timeline.observe_playback(PlaybackState.ADVANCING, now=30)
    assert timeline.position_ms(now=30) is None
    assert not read(timeline, 612_000, 11, 100, now=30)
    assert read(timeline, 615_000, 12, 100, now=33)


def test_confirmed_stop_does_not_spend_the_activity_identity_budget() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.STOPPED, now=10)
    for second in range(11, 501):
        timeline.observe_playback(PlaybackState.STOPPED, now=float(second))
    assert timeline.position_ms(now=500) == 610_000
    timeline.observe_playback(PlaybackState.ADVANCING, now=501)
    assert timeline.position_ms(now=502) == 611_000


def test_invalidated_capture_or_source_requires_progressing_identity_evidence():
    timeline = anchored_at(600_000)
    timeline.observe_playback(PlaybackState.INVALIDATED, now=10)
    timeline.observe_playback(PlaybackState.ADVANCING, now=11)
    assert timeline.position_ms(now=11) is None
    assert not read(timeline, 610_000, 11, 100, now=12)
    assert read(timeline, 613_000, 12, 100, now=15)


def test_lost_motion_evidence_allows_stale_anchor_to_expire() -> None:
    timeline = anchored_at(600_000)
    timeline.observe_playback(PlaybackState.ADVANCING, now=30)
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=31)
    assert timeline.position_ms(now=31 + ANCHOR_MAX_AGE_S) is None


def test_confirmed_stop_holds_clock_without_visible_subtitles() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.STOPPED, now=10)
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=11)
    assert timeline.position_ms(now=12) == 610_000
    timeline.observe_playback(PlaybackState.ADVANCING, now=12)
    assert timeline.position_ms(now=15) == 613_000


def test_confirmed_match_reanchors_but_independent_playback_releases_a_stopped_clock() -> None:
    timeline = anchored_at(600_000)
    timeline.observe_playback(PlaybackState.STOPPED, now=10)
    assert read(timeline, 610_000, 11, 100, now=12)
    assert timeline.position_ms(now=14) == 610_000
    timeline.observe_playback(PlaybackState.ADVANCING, now=15, state_since=14)
    assert timeline.position_ms(now=15) == 611_000


def test_uncertain_image_does_not_prove_a_pause_without_a_cue() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    timeline.observe_playback(PlaybackState.UNCERTAIN, now=10)
    assert timeline.predicted_ms(now=12) == 612_000
    assert timeline.position_ms(now=30) is None


def test_motion_does_not_restore_an_anchor_dropped_by_conflicting_matches() -> None:
    timeline = anchored_at(600_000)
    for attempt in range(ANCHOR_ABANDON_MISSES):
        timeline.observe_playback(PlaybackState.ADVANCING, now=float(attempt + 1))
        assert not read(timeline, 1_200_000, 400, 70, float(attempt + 1))
    assert not timeline.anchored
    timeline.observe_playback(PlaybackState.ADVANCING, now=30)
    assert timeline.position_ms(now=30) is None


def test_a_line_near_the_prediction_is_accepted() -> None:
    timeline = anchored_at(600_000)
    # Three seconds of playback later, the next subtitle starts where the clock
    # says the video is.
    assert read(timeline, 603_000, 11, score=70.0, now=3.0)
    assert timeline.predicted_ms(now=3.0) == 603_000


def test_a_far_off_line_with_an_ordinary_score_is_rejected() -> None:
    timeline = anchored_at(600_000)
    # "Yes." appears sixty times in an episode; text alone cannot say which one
    # is on screen, and this one is ten minutes from where the video is.
    assert not read(timeline, 1_200_000, 400, score=70.0, now=3.0)
    assert timeline.predicted_ms(now=3.0) == 603_000


def test_a_seek_is_followed_once_a_second_read_agrees_with_it() -> None:
    timeline = anchored_at(600_000)
    assert not read(timeline, 1_200_000, 400, score=95.0, now=3.0)
    assert read(timeline, 1_202_500, 402, score=95.0, now=6.0)
    assert timeline.predicted_ms(now=6.0) == 1_202_500


def test_a_strong_seek_withholds_old_subtitles_while_waiting_for_corroboration() -> None:
    timeline = anchored_at(600_000)
    assert not read(timeline, 1_200_000, 400, score=95.0, now=3.0)
    assert timeline.position_ms(now=3.0) is None
    assert not timeline.anchored


def test_two_high_scores_in_different_places_do_not_move_the_clock() -> None:
    timeline = anchored_at(600_000)
    assert not read(timeline, 1_200_000, 400, score=95.0, now=3.0)
    assert not read(timeline, 300_000, 90, score=95.0, now=6.0)
    assert timeline.position_ms(now=6.0) is None


def test_a_paused_video_walks_the_clock_back_to_where_it_was_paused() -> None:
    """Not just stopped: returned to the line the viewer is looking at.

    The clock runs on for a few seconds before a hold is long enough to read as
    a pause, and those seconds put two or three lines on the plate that the
    viewer never reached.
    """
    timeline = anchored_at(600_000)
    # The same subtitle sits on screen for half a minute, which no subtitle does
    # while the video is playing.
    for elapsed in range(1, 31):
        timeline.saw_same_cue(now=float(elapsed))
    assert timeline.predicted_ms(now=30.0) == 600_000


def test_the_walk_back_is_given_up_as_soon_as_the_video_moves_again() -> None:
    """Otherwise a pause would leave the clock behind for the rest of the episode."""
    timeline = anchored_at(600_000)
    for elapsed in range(1, 31):
        timeline.saw_same_cue(now=float(elapsed))
    timeline.saw_new_cue(now=30.0)

    # The seconds the hold took out of the clock stay out; the walk back does not.
    assert timeline.predicted_ms(now=30.0) == 600_000 + int(CUE_HOLD_S * 1000)


def test_a_cue_of_ordinary_length_is_not_mistaken_for_a_pause() -> None:
    timeline = anchored_at(600_000)
    timeline.saw_same_cue(now=3.0)
    assert timeline.predicted_ms(now=3.0) == 603_000


def test_an_anchor_nothing_agrees_with_is_eventually_abandoned() -> None:
    timeline = anchored_at(600_000)
    for attempt in range(ANCHOR_ABANDON_MISSES):
        assert not timeline.accepts(1_200_000, 400, score=70.0, now=1.0 + attempt)
    assert not timeline.anchored
    # Losing a contradicted anchor must not reopen single-match startup trust.
    assert not read(timeline, 1_200_000, 400, score=100.0, now=10.0)
    assert not timeline.anchored
    assert read(timeline, 1_203_000, 401, score=100.0, now=13.0)


def test_an_anchor_no_match_has_confirmed_for_a_long_time_expires() -> None:
    timeline = anchored_at(600_000)
    late = ANCHOR_MAX_AGE_S + 1
    assert timeline.position_ms(now=late) is None
    assert not timeline.anchored
    assert not read(timeline, 60_000, 20, score=100.0, now=late)
    assert read(timeline, 63_000, 21, score=100.0, now=late + 3)
    assert timeline.predicted_ms(now=late + 3) == 63_000


def test_search_expires_the_anchor_before_selecting_candidates() -> None:
    timeline = anchored_at(600_000)
    assert timeline.window_ms(now=ANCHOR_MAX_AGE_S + 1) is None
    assert not timeline.anchored


def test_expiry_during_ocr_keeps_the_capture_time_for_recovery() -> None:
    timeline = anchored_at(600_000)
    timeline.saw_new_cue(now=89)
    assert timeline.window_ms(now=94) is None
    assert not timeline.accepts(100_000, 20, 100, now=94)
    assert read(timeline, 107_000, 21, 100, now=96)


@pytest.mark.parametrize("score,confident", [(100.0, False), (70.0, True)])
def test_expired_anchor_requires_progressing_cues_even_with_strong_evidence(score, confident):
    timeline = anchored_at(600_000)
    late = ANCHOR_MAX_AGE_S + 1
    timeline.saw_new_cue(late)
    assert not timeline.accepts(60_000, 20, score, now=late, confident=confident)
    assert timeline.position_ms(late) is None
    # A near-exact read of the same phrase cannot corroborate its own location.
    timeline.saw_new_cue(late + 1)
    assert not timeline.accepts(60_000, 20, score, now=late + 1, confident=confident)
    timeline.saw_new_cue(late + 2)
    assert timeline.accepts(62_000, 21, score, now=late + 2, confident=confident)


def test_expiry_recovery_rejects_cues_running_backwards() -> None:
    timeline = anchored_at(600_000)
    late = ANCHOR_MAX_AGE_S + 1
    assert not read(timeline, 60_000, 20, 100, late)
    assert not read(timeline, 59_500, 19, 100, late + 0.5)
    assert not timeline.anchored


@pytest.mark.parametrize("scores", [(65, 65), (100, 65), (65, 100)])
@pytest.mark.parametrize("lost_by", ["expiry", "misses"])
def test_recovery_requires_strong_evidence_from_both_cues(scores, lost_by) -> None:
    timeline = anchored_at(600_000)
    if lost_by == "expiry":
        assert timeline.position_ms(ANCHOR_MAX_AGE_S + 1) is None
    else:
        for now in range(1, ANCHOR_ABANDON_MISSES + 1):
            assert not read(timeline, 1_200_000, 400, 65, now)
    assert not read(timeline, 60_000, 20, scores[0], 100)
    assert not read(timeline, 63_000, 21, scores[1], 103)
    assert not timeline.anchored


def test_weak_match_that_drops_an_anchor_cannot_seed_recovery() -> None:
    timeline = anchored_at(600_000)
    for now in range(1, ANCHOR_ABANDON_MISSES):
        assert not read(timeline, 1_200_000, 400, 65, now)
    assert not read(timeline, 628_000, 30, 65, 8)
    assert not timeline.anchored
    assert not read(timeline, 631_000, 31, 100, 11)
    assert read(timeline, 634_000, 32, 100, 14)


def test_cleared_cue_does_not_freeze_the_clock_during_silence() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    assert timeline.position_ms(now=30) == 630_000


def test_cleared_cue_keeps_time_already_spent_paused() -> None:
    timeline = anchored_at(600_000)
    timeline.saw_same_cue(now=30)
    timeline.clear_cue()
    assert timeline.position_ms(now=40) == 616_000


def test_the_window_brackets_the_prediction() -> None:
    timeline = anchored_at(600_000)
    low, high = timeline.window_ms(now=0.0)
    assert low < 600_000 < high
    # Playback runs forward, so a run of missed reads leaves the next hit ahead.
    assert high - 600_000 > 600_000 - low


def test_drift_records_how_far_the_prediction_was_out() -> None:
    timeline = anchored_at(600_000)
    read(timeline, 604_000, 11, score=70.0, now=3.0)
    assert timeline.status(now=3.0).drift_ms == 1_000


def test_the_clock_anchors_to_when_the_cue_appeared_not_when_it_was_read() -> None:
    timeline = PlaybackTimeline()
    timeline.saw_new_cue(now=10.0)
    # Capturing every quarter second and then running OCR puts the read a beat
    # behind the picture.
    assert timeline.accepts(600_000, 10, score=100.0, now=10.5)
    # The line began half a second ago, so the video is half a second past its
    # start - not sitting on it, which is what made every drawn line late.
    assert timeline.predicted_ms(now=10.5) == 600_500


def test_a_weak_first_match_waits_for_a_second_that_agrees_with_it() -> None:
    """One ordinary match is not enough to place a whole episode.

    Most reads share no words with the file, so the score that gets one over the
    threshold is often circumstantial. A wrong anchor then draws wrong subtitles
    until something disagrees with it, which is far more expensive than waiting.
    """
    timeline = PlaybackTimeline()
    assert not read(timeline, 600_000, 10, score=70.0, now=0.0)
    assert not timeline.anchored
    # Four seconds later, four seconds further into the file: the same playback.
    assert read(timeline, 604_000, 12, score=70.0, now=4.0)
    assert timeline.predicted_ms(now=4.0) == 604_000


def test_a_weak_first_match_is_refused_when_the_second_disagrees() -> None:
    timeline = PlaybackTimeline()
    assert not read(timeline, 600_000, 10, score=70.0, now=0.0)
    # Four seconds of playback cannot have moved the video a minute on, so these
    # two reads are not describing the same video.
    assert not read(timeline, 660_000, 90, score=70.0, now=4.0)
    assert not timeline.anchored


def test_agreement_is_judged_on_position_rather_than_on_the_line_number() -> None:
    """Two matches agree when they put the video in the same place.

    Lines are not evenly spaced - a minute of silence and a minute of argument
    are the same number of lines apart or wildly different - so the distance
    between two line numbers says nothing about whether they agree.
    """
    timeline = PlaybackTimeline()
    assert not read(timeline, 600_000, 10, score=70.0, now=0.0)
    drifted = 600_000 + 4_000 + AGREEING_OFFSET_MS + 1
    assert not read(timeline, drifted, 11, score=70.0, now=4.0)
    assert not timeline.anchored


def captured(timeline: PlaybackTimeline, *moments: float) -> None:
    for moment in moments:
        timeline.begin_capture(moment)


def test_a_second_row_does_not_move_the_line_it_joins_back_to_its_onset() -> None:
    timeline = anchored_at(600_000)
    timeline.saw_same_cue(now=1.0)
    # A second speaker's row arrives 1.5 s in; the read still matches the first line.
    timeline.saw_new_cue(now=1.5)
    assert timeline.accepts(600_000, 10, score=95.0, now=1.5, line_end_ms=603_000)
    assert timeline.predicted_ms(now=1.5) == 601_500
    # The capture loop compares later matches with the line the clock anchored on.
    assert timeline.anchor_ms == 600_000


def test_a_line_seen_again_after_it_ended_moves_the_clock() -> None:
    timeline = anchored_at(600_000)
    # The line ran two seconds; seeing it again at four is a replay.
    timeline.saw_new_cue(now=4.0)
    assert timeline.accepts(600_000, 10, score=95.0, now=4.0, line_end_ms=602_000)
    assert timeline.predicted_ms(now=4.0) == 600_000


def test_a_line_seen_again_after_the_screen_cleared_moves_the_clock() -> None:
    timeline = anchored_at(600_000)
    timeline.clear_cue()
    # A rewind to the same line, inside its six seconds.
    timeline.saw_new_cue(now=5.0)
    assert timeline.accepts(600_000, 10, score=95.0, now=5.0, line_end_ms=606_000)
    assert timeline.predicted_ms(now=5.0) == 600_000


def test_a_line_read_after_a_recognition_stall_does_not_pull_the_clock_back() -> None:
    timeline = anchored_at(600_000)
    # Captures every quarter second, then one held up until 3.0 s.
    captured(timeline, 0.0, 0.25, 0.5, 0.75, 1.0, 3.0)
    timeline.saw_new_cue(now=3.0)
    assert timeline.accepts(602_000, 11, score=95.0, now=3.0, line_end_ms=604_000)
    assert timeline.predicted_ms(now=3.0) == 603_000


def test_a_line_read_after_blank_captures_still_corrects_the_clock() -> None:
    # Blank reads look the same as silence; an unseen pause in it left the
    # clock ahead, and the first line after it must bring the clock back.
    timeline = anchored_at(600_000)
    captured(timeline, *[step / 4 for step in range(13)])
    timeline.saw_new_cue(now=3.0)
    assert timeline.accepts(602_000, 11, score=95.0, now=3.0, line_end_ms=604_000)
    assert timeline.predicted_ms(now=3.0) == 602_000


def test_a_stalled_read_cannot_hold_a_clock_that_is_behind_the_line() -> None:
    timeline = anchored_at(600_000)
    captured(timeline, 0.0, 0.25, 0.5, 0.75, 1.0, 3.0)
    timeline.saw_new_cue(now=3.0)
    assert timeline.accepts(604_000, 11, score=95.0, now=3.0, line_end_ms=606_000)
    assert timeline.predicted_ms(now=3.0) == 604_000


def test_a_kept_clock_still_renews_its_subtitle_identity() -> None:
    timeline = anchored_at(600_000)
    for second in (1.0, 60.0, 120.0, 180.0, 199.0):
        timeline.observe_playback(PlaybackState.ADVANCING, now=second)
    captured(timeline, 199.0, 199.25, 199.5, 199.75, 200.0, 202.0)
    timeline.saw_new_cue(now=202.0)
    assert timeline.accepts(801_000, 300, score=95.0, now=202.0, line_end_ms=804_000)
    for second in (260.0, 300.0, 320.0):
        timeline.observe_playback(PlaybackState.ADVANCING, now=second)
    # Five minutes past the anchored line, but two after the line that agreed.
    assert timeline.position_ms(now=320.0) == 920_000


def test_a_long_line_read_late_in_its_run_is_not_a_miss() -> None:
    timeline = anchored_at(600_000)
    # A six-second line, read weakly again four seconds in: outside the
    # two-second agreement window from its start, but the clock is inside it.
    for second in (2.0, 3.0, 4.0, 5.0):
        timeline.saw_new_cue(now=second)
        assert timeline.accepts(600_000, 10, score=70.0, now=second, line_end_ms=606_000)
    assert timeline.anchored
    assert timeline.predicted_ms(now=5.0) == 605_000


def test_a_line_kept_after_a_stall_is_kept_when_read_again() -> None:
    timeline = anchored_at(600_000)
    captured(timeline, 0.0, 0.25, 0.5, 0.75, 1.0, 3.0)
    timeline.saw_new_cue(now=3.0)
    assert timeline.accepts(602_000, 11, score=95.0, now=3.0, line_end_ms=605_000)
    # A cleaner read of the same line, still on screen.
    timeline.saw_new_cue(now=3.5)
    assert timeline.accepts(602_000, 11, score=95.0, now=3.5, line_end_ms=605_000)
    assert timeline.predicted_ms(now=3.5) == 603_500


def test_a_stalled_read_of_a_line_that_already_ended_moves_the_clock() -> None:
    timeline = anchored_at(600_000)
    captured(timeline, 0.0, 0.25, 0.5, 0.75, 1.0, 3.0)
    timeline.saw_new_cue(now=3.0)
    # The clock says 603 000, but the line it matched ended at 602 500.
    assert timeline.accepts(602_000, 11, score=95.0, now=3.0, line_end_ms=602_500)
    assert timeline.predicted_ms(now=3.0) == 602_000


def test_a_repeat_of_a_line_kept_after_a_stall_holds_the_kept_position(monkeypatch) -> None:
    import meocosub2.timeline as module

    now = 0.0
    monkeypatch.setattr(module, "monotonic", lambda: now)
    timeline = anchored_at(600_000)
    captured(timeline, 0.0, 0.25, 0.5, 0.75, 1.0, 3.0)
    now = 3.0
    timeline.saw_new_cue(now=now)
    assert timeline.accepts(602_000, 11, score=95.0, now=now, line_end_ms=605_000)
    # No motion has been seen, so a repeat of the line holds the clock where the
    # late read confirmed it, not at the previous line's start.
    now = 3.25
    timeline.observe_playback(PlaybackState.UNCERTAIN, now)
    timeline.saw_same_cue(now)
    timeline.confirm_visible_cue(605_000, now)
    assert timeline.position_ms(now) == 603_000
