"""The playback exam: it repeats exactly, and it can tell a wrong plate from a right one."""

from scripts.playback_exam import runner, scenarios, score, suite
from scripts.playback_exam.viewing import Frame, OcrNoise, Player, Segment, Timed, Viewing


def tiny(expected, pictures=None):
    return Viewing(
        kind="tiny",
        seed=0,
        duration_s=1.0,
        player=Player([Segment(0.0, 0)]),
        pictures={"main": pictures or []},
        source_lines=[],
        target_lines=[],
        expected=expected,
        noise=OcrNoise(),
    )


def at(media, paused=False):
    return Frame("main", media, 0.0 if paused else None)


def test_the_small_suite_repeats_exactly():
    first = suite.small()
    assert first == suite.small()
    assert {result["kind"] for result in first} == set(suite.SMALL_KINDS)


def test_semantic_stand_in_is_scored_separately():
    viewing = scenarios.build("clean", 2)
    text = score.score(viewing, runner.run(viewing, False), False)
    meaning = score.score(viewing, runner.run(viewing, True), True)
    assert (text.semantic, meaning.semantic) == (False, True)
    assert text.as_dict() != meaning.as_dict()


def test_the_exam_sees_a_target_file_on_the_wrong_clock():
    # Negative proof: the same session with every target cue shifted must score
    # far worse, or the scoring is blind to the failure it exists to measure.
    clean = scenarios.build("clean", 4)
    shifted = scenarios.build("target_offset", 4)
    assert (
        score.score(shifted, runner.run(shifted), False).wrong_s
        > score.score(clean, runner.run(clean), False).wrong_s + 30
    )


def test_boundary_slop_inside_the_tolerance_is_right():
    viewing = tiny([Timed(1_000, 2_000, "one"), Timed(2_000, 3_000, "two")])
    assert score.classify("one", viewing, at(2_100)) == score.RIGHT
    assert score.classify("one", viewing, at(2_400)) == score.WRONG
    assert score.classify("", viewing, at(1_200)) == score.RIGHT
    assert score.classify("", viewing, at(1_500)) == score.MISSING


def test_a_paused_plate_gets_the_same_slop():
    viewing = tiny([Timed(1_000, 2_000, "one"), Timed(2_000, 3_000, "two")])
    assert score.classify("one", viewing, at(2_100, paused=True)) == score.RIGHT
    assert score.classify("one", viewing, at(2_400, paused=True)) == score.WRONG


def test_rows_are_told_apart():
    viewing = tiny([Timed(1_000, 3_000, "one"), Timed(2_000, 3_000, "two")])
    assert score.classify("one\ntwo", viewing, at(2_500)) == score.RIGHT
    assert score.classify("two", viewing, at(2_500)) == score.MISSING_ROW
    assert score.classify("one\ntwo", viewing, at(1_500)) == score.EXTRA_ROW
    assert score.classify("one", viewing, at(5_000)) == score.EXTRA


def test_two_cues_with_the_same_text_are_two_rows():
    viewing = tiny([Timed(1_000, 3_000, "OK."), Timed(1_000, 3_000, "OK.")])
    assert score.classify("OK.\nOK.", viewing, at(2_000)) == score.RIGHT
    assert score.classify("OK.", viewing, at(2_000)) == score.MISSING_ROW


def test_a_stand_in_translation_counts_only_for_the_line_on_screen():
    viewing = tiny(
        [Timed(1_000, 2_000, "one"), Timed(3_000, 4_000, "two")],
        pictures=[Timed(1_000, 2_000, "第一句台词"), Timed(3_000, 4_000, "完全不同的话")],
    )
    assert score.classify(runner.MACHINE_MARK + "第一句台词", viewing, at(1_500)) == score.MACHINE
    assert score.classify(runner.MACHINE_MARK + "第一句台词", viewing, at(3_500)) == score.WRONG
    assert score.classify(runner.MACHINE_MARK + "第一句台词", viewing, at(2_500)) == score.EXTRA
    stale = runner.MACHINE_MARK + "第一句台词\n完全不同的话"
    assert score.classify(stale, viewing, at(1_500)) == score.WRONG


def test_a_stale_translation_of_a_similar_line_is_wrong():
    # The two lines are about 70% alike, so only where the text came from tells
    # the stale one apart.
    viewing = tiny(
        [Timed(1_000, 2_000, "one"), Timed(3_000, 4_000, "two")],
        pictures=[Timed(1_000, 2_000, "他烧掉了钢琴。"), Timed(3_000, 4_000, "我换掉了钢琴。")],
    )
    origins = {"他烧掉了钢琴。": {("main", frozenset({0}))}}
    stale = runner.MACHINE_MARK + "他烧掉了钢琴。"
    assert score.classify(stale, viewing, at(1_500), translated_from=origins) == score.MACHINE
    assert score.classify(stale, viewing, at(3_500), translated_from=origins) == score.WRONG
    # Display formatting drops the spaces a source line can carry.
    spaced = {runner.machine_key("他烧掉 了钢琴。"): {("main", frozenset({0}))}}
    assert score.classify(stale, viewing, at(3_500), translated_from=spaced) == score.WRONG


def test_another_episode_has_no_right_line():
    viewing = tiny([Timed(1_000, 2_000, "one")])
    assert score.classify("one", viewing, Frame("other", 1_500, None)) == score.EXTRA


def test_the_player_reports_seeks_and_switches():
    player = Player([Segment(0.0, 0), Segment(10.0, 60_000), Segment(20.0, 5_000, video="other")])
    assert player.changes == [(10.0, "seek"), (20.0, "switch")]
    assert player.at(15.0).media == 65_000
