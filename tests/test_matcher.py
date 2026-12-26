import sys

import pytest

from meocosub2.matcher import (
    BOTH,
    FOLLOW_GRACE_MS,
    PLATE_LINES,
    SEMANTIC,
    TEXT,
    SubtitleMatcher,
)
from meocosub2.models import SubtitleLine
from meocosub2.semantic import SemanticHit
from meocosub2.textnorm import to_simplified


def make_lines(count: int = 100) -> list[SubtitleLine]:
    return [
        SubtitleLine(
            index=i,
            start_ms=i * 1000,
            end_ms=(i + 1) * 1000,
            text=f"Line {i}",
            translated=f"译文 {i}",
        )
        for i in range(count)
    ]


def test_normalize_strips_tags_and_hi_markers() -> None:
    matcher = SubtitleMatcher(make_lines())
    normalized = matcher.normalize_text("<i>Hello</i> {\\an8} [Music] world!")
    assert normalized == "hello world"


def test_duplicate_frames_return_none() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there")])
    assert matcher.match("Hello there") is not None
    assert matcher.match("Hello there") is None


def test_temporal_tie_break_does_not_override_a_better_text_match() -> None:
    matcher = SubtitleMatcher(
        [
            SubtitleLine(0, 0, 2000, "Open the door"),
            SubtitleLine(1, 5000, 7000, "Open the gate"),
        ]
    )
    result = matcher.match("Open the door", window_ms=(-3000, 30000), position_ms=5000)
    assert result is not None and result.line_index == 0


def test_short_noise_returns_none() -> None:
    matcher = SubtitleMatcher(make_lines())
    assert matcher.match("hi") is None


def test_match_returns_translated_text() -> None:
    matcher = SubtitleMatcher(
        [SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there", translated="你好")]
    )
    result = matcher.match("Hello there")
    assert result is not None
    assert result.target_text == "你好"


def test_is_repeated_frame_reports_duplicate_normalized_ocr() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there")])

    assert matcher.is_repeated_frame("Hello there") is False
    assert matcher.match("Hello there") is not None
    assert matcher.is_repeated_frame("Hello there!") is True


def test_match_falls_back_to_source_text() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there")])
    result = matcher.match("Hello there")
    assert result is not None
    assert result.target_text == "Hello there"


def test_windowed_search_advances_forward() -> None:
    matcher = SubtitleMatcher(make_lines())
    matcher._last_match_position = 10
    assert list(matcher._search_indices()) == list(range(5, 41))


def test_first_search_uses_initial_window_cap() -> None:
    matcher = SubtitleMatcher(make_lines())
    assert list(matcher._search_indices()) == list(range(35))


def test_first_search_respects_configured_forward_window() -> None:
    matcher = SubtitleMatcher(make_lines(200), window_forward=100, window_backward=10)
    assert list(matcher._search_indices()) == list(range(110))


def test_short_cjk_line_matches() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="好的。")])
    result = matcher.match("好的")
    assert result is not None
    assert result.line_index == 0


def test_single_cjk_char_can_match() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="是。")])
    result = matcher.match("是")
    assert result is not None
    assert result.line_index == 0


def test_cjk_match_tolerates_ocr_char_drop() -> None:
    matcher = SubtitleMatcher(
        [SubtitleLine(index=0, start_ms=0, end_ms=1000, text="我今天很开心")],
        fuzzy_threshold=80,
    )
    result = matcher.match("我今很开心")
    assert result is not None
    assert result.line_index == 0


def _unique_lines(count: int = 100) -> list[SubtitleLine]:
    import hashlib

    out: list[SubtitleLine] = []
    for i in range(count):
        digest = hashlib.sha1(f"line-{i}".encode()).hexdigest()
        text = f"{digest[:8]} {digest[8:16]} {digest[16:24]} {digest[24:32]}"
        out.append(SubtitleLine(index=i, start_ms=i * 1000, end_ms=(i + 1) * 1000, text=text))
    return out


def test_reset_clears_window_anchor() -> None:
    lines = _unique_lines()
    matcher = SubtitleMatcher(lines)
    target = lines[90].text
    result = matcher.match(target)
    assert result is not None and result.line_index == 90
    matcher.reset()
    assert matcher._last_match_position is None
    assert matcher._last_frame_hash is None
    assert list(matcher._search_indices()) == list(range(35))


def test_seek_back_self_heals_via_full_scan() -> None:
    lines = _unique_lines()
    matcher = SubtitleMatcher(lines)
    matcher._last_match_position = 90
    result = matcher.match(lines[5].text)
    assert result is not None
    assert result.line_index == 5
    assert matcher._last_match_position == 5


def test_window_backward_is_configurable() -> None:
    matcher = SubtitleMatcher(make_lines(), window_forward=10, window_backward=20)
    matcher._last_match_position = 30
    assert list(matcher._search_indices()) == list(range(10, 41))


def test_fallback_full_scan_when_window_misses() -> None:
    lines = make_lines()
    for index, line in enumerate(lines):
        line.text = f"placeholder {index}"
    lines[80].text = "distant zebra quartz line"
    matcher = SubtitleMatcher(lines)
    matcher._last_match_position = 2
    result = matcher.match("distant zebra quartz line")
    assert result is not None
    assert result.line_index == 80


def test_threshold_blocks_weak_matches() -> None:
    matcher = SubtitleMatcher(make_lines(), fuzzy_threshold=100)
    assert matcher.match("completely unrelated phrase") is None


def test_match_handles_spaced_cjk_and_script_variants() -> None:
    matcher = SubtitleMatcher(
        [
            SubtitleLine(
                index=0,
                start_ms=0,
                end_ms=1000,
                text="之前拿到的资料，我都看过了",
                translated="I already read it.",
            )
        ]
    )
    result = matcher.match("之 前 拿 到 的 資 料 ， 我 都 看 過 了")
    assert result is not None
    assert result.target_text == "I already read it."


def test_is_repeated_frame_recognizes_short_cjk_repeat() -> None:
    matcher = SubtitleMatcher([SubtitleLine(index=0, start_ms=0, end_ms=1000, text="是。")])
    # First call seeds the hash via match().
    assert matcher.match("是") is not None
    # Same 1-char CJK frame must be flagged as a repeat, mirroring match()'s
    # min-length rule — otherwise the auto-candidate loop counts the duplicate
    # as a miss and unlocks the locked subtitle prematurely.
    assert matcher.is_repeated_frame("是") is True


def test_is_repeated_frame_rejects_short_ascii() -> None:
    matcher = SubtitleMatcher(make_lines())
    matcher._last_frame_hash = matcher._hash_text("hi")
    assert matcher.is_repeated_frame("hi") is False


def test_stray_edge_marks_beside_chinese_dialogue_are_dropped() -> None:
    from meocosub2.textnorm import clean_cjk_text

    assert clean_cjk_text("0 = 很自然 我们甚至不会察觉") == "很自然我们甚至不会察觉"
    assert clean_cjk_text("很自然 0") == "很自然"


def test_numbers_beside_latin_text_are_kept() -> None:
    from meocosub2.textnorm import clean_cjk_text

    assert clean_cjk_text("Chapter 7") == "Chapter 7"
    assert clean_cjk_text("- Can you do it?") == "- Can you do it?"


def bilingual_lines() -> list[SubtitleLine]:
    """A source file that carries the dialogue and its translation in one cue."""
    rows = [
        "我们就跳进那缸酸\nwe jump into the vat of acid,",
        "你不是个发明家么\nAren't you an inventor?",
        "你带的是假水晶 还带了枪\nYou brought fake crystals and a gun",
        "慢慢来 老大\nTake your time, boss.",
    ]
    return [
        SubtitleLine(index=i, start_ms=i * 2000, end_ms=i * 2000 + 1500, text=text)
        for i, text in enumerate(rows)
    ]


def test_a_read_is_scored_against_its_own_half_of_a_bilingual_cue() -> None:
    matcher = SubtitleMatcher(bilingual_lines())
    result = matcher.match("慢慢来老大")
    assert result is not None
    assert result.line_index == 3
    # Against the whole cue, its English half included, the same read scored 90.
    assert result.score == 100.0


def test_a_read_of_something_that_is_not_a_subtitle_matches_nothing() -> None:
    matcher = SubtitleMatcher(bilingual_lines())
    # A stray read of a terminal. Scored against whole bilingual cues it used to
    # come back at 85.5, because a long line rewards a good match on a fragment.
    assert matcher.match("o ps c formerd repos meowcal sub 2 src tauri") is None


def test_a_read_far_shorter_than_the_line_is_not_that_line() -> None:
    matcher = SubtitleMatcher(bilingual_lines())
    assert matcher.match("你不是说") is None


def episode_lines() -> list[SubtitleLine]:
    return [
        SubtitleLine(index=0, start_ms=0, end_ms=2000, text="Hello there", translated="你好"),
        SubtitleLine(
            index=1, start_ms=10_000, end_ms=12_000, text="Goodbye now", translated="再见"
        ),
    ]


def test_the_file_line_at_a_point_in_the_video() -> None:
    matcher = SubtitleMatcher(episode_lines())
    found = matcher.line_at(11_000)
    assert found is not None and found.line_index == 1
    assert found.target_text == "再见"


def test_the_file_has_no_line_in_the_silence_between_its_cues() -> None:
    matcher = SubtitleMatcher(episode_lines())
    assert matcher.line_at(6_000) is None
    assert matcher.line_at(-1) is None


def test_a_line_still_counts_just_past_its_own_end() -> None:
    # Two translations of one scene rarely break their cues in the same places,
    # so the file's line often ends a beat before the burned-in one does.
    matcher = SubtitleMatcher(episode_lines())
    assert matcher.line_at(13_000) is not None
    assert matcher.line_at(14_000) is None


def spaced_lines() -> list[SubtitleLine]:
    """Three cues with real gaps between them, so the grace period is reachable."""
    return [
        SubtitleLine(index=0, start_ms=0, end_ms=2000, text="Hello there", translated="你好"),
        SubtitleLine(
            index=1, start_ms=10_000, end_ms=12_000, text="Goodbye now", translated="再见"
        ),
        SubtitleLine(index=2, start_ms=20_000, end_ms=22_000, text="See you", translated="回见"),
    ]


def test_a_line_on_screen_changes_when_its_grace_runs_out() -> None:
    matcher = SubtitleMatcher(spaced_lines())
    # The next cue is ten seconds off, so this line expiring is what changes first.
    assert matcher.next_change_ms(500) == 2000 + 1500 + 1


def test_a_clock_in_a_gap_waits_for_the_next_cue() -> None:
    matcher = SubtitleMatcher(spaced_lines())
    assert matcher.line_at(5000) is None
    assert matcher.next_change_ms(5000) == 10_000


def test_a_cue_that_ends_after_the_next_one_starts_changes_at_the_next_one() -> None:
    overlapping = [
        SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there", translated="你好"),
        SubtitleLine(index=1, start_ms=1200, end_ms=2000, text="Goodbye now", translated="再见"),
    ]
    matcher = SubtitleMatcher(overlapping)
    # The first line's grace would carry it to 2501, past where the second begins.
    assert matcher.next_change_ms(500) == 1200


def test_nothing_changes_after_the_last_line_has_gone() -> None:
    matcher = SubtitleMatcher(spaced_lines())
    assert matcher.next_change_ms(25_000) is None


def test_the_first_cue_is_scheduled_from_before_the_file_starts() -> None:
    matcher = SubtitleMatcher(spaced_lines()[1:])
    assert matcher.next_change_ms(0) == 10_000


def two_speakers() -> list[SubtitleLine]:
    """An exchange where the second speaker starts before the first has finished."""
    return [
        SubtitleLine(index=0, start_ms=0, end_ms=4_000, text="Hello there", translated="你好"),
        SubtitleLine(index=1, start_ms=2_000, end_ms=6_000, text="Goodbye now", translated="再见"),
    ]


def test_two_cues_running_at_once_are_both_on_the_plate() -> None:
    """The bug this covers reads as a line the app failed to translate."""
    found = SubtitleMatcher(two_speakers()).line_at(3_000)
    assert found is not None
    assert found.target_text == "你好\n再见"
    assert found.span == 2


def test_cues_sharing_a_start_are_both_on_the_plate() -> None:
    """A file can give two rows the same timestamp; only one of them was drawn."""
    together = [
        SubtitleLine(index=0, start_ms=1_000, end_ms=3_000, text="Hello there", translated="你好"),
        SubtitleLine(index=1, start_ms=1_000, end_ms=3_000, text="Goodbye now", translated="再见"),
    ]
    found = SubtitleMatcher(together).line_at(2_000)
    assert found is not None and found.target_text == "你好\n再见"


def test_a_cue_that_has_ended_does_not_ride_along_with_the_one_that_follows() -> None:
    found = SubtitleMatcher(two_speakers()).line_at(5_000)
    assert found is not None and found.target_text == "再见"


def test_no_more_than_the_plate_holds() -> None:
    stacked = [
        SubtitleLine(index=i, start_ms=i * 100, end_ms=9_000, text=f"row {i}", translated=f"行{i}")
        for i in range(4)
    ]
    found = SubtitleMatcher(stacked).line_at(500)
    assert found is not None and found.span == PLATE_LINES


def test_the_plate_changes_when_the_first_of_two_cues_runs_out() -> None:
    """Waking only at the next start would leave the finished line on screen."""
    assert SubtitleMatcher(two_speakers()).next_change_ms(3_000) == 4_001


def test_a_cue_ending_where_the_next_begins_is_not_two_speakers() -> None:
    """Most files are cut this way, so pairing them doubles up the whole episode."""
    consecutive = [
        SubtitleLine(index=0, start_ms=0, end_ms=2_000, text="Hello there", translated="你好"),
        SubtitleLine(index=1, start_ms=2_000, end_ms=4_000, text="Goodbye now", translated="再见"),
    ]
    found = SubtitleMatcher(consecutive).line_at(2_000)
    assert found is not None and found.target_text == "再见"


def test_a_cue_still_running_under_a_finished_one_keeps_the_plate() -> None:
    """Cue ends are not ordered with their starts.

    A sign, or one speaker holding a line, outlasts the shorter cues under it.
    Reading only the newest cue drops the one actually still on screen.
    """
    nested = [
        SubtitleLine(index=0, start_ms=0, end_ms=10_000, text="On air", translated="直播中"),
        SubtitleLine(index=1, start_ms=1_000, end_ms=2_000, text="Hello there", translated="你好"),
    ]
    found = SubtitleMatcher(nested).line_at(3_000)
    assert found is not None and found.target_text == "直播中"


def test_the_schedule_follows_the_cue_that_is_actually_showing() -> None:
    """Waking on the finished cue's grace would redraw at the wrong moment."""
    nested = [
        SubtitleLine(index=0, start_ms=0, end_ms=10_000, text="On air", translated="直播中"),
        SubtitleLine(index=1, start_ms=1_000, end_ms=2_000, text="Hello there", translated="你好"),
    ]
    assert SubtitleMatcher(nested).next_change_ms(3_000) == 10_000 + FOLLOW_GRACE_MS + 1


def test_a_long_sign_survives_a_run_of_short_cues_under_it() -> None:
    """The scan is bounded by cue end times, not by a count of cues.

    A fixed look-back drops a cue once enough later ones have started, which is
    exactly the case a long sign is: it outlasts many short lines.
    """
    lines = [SubtitleLine(index=0, start_ms=0, end_ms=60_000, text="On air", translated="直播中")]
    lines += [
        SubtitleLine(
            index=i,
            start_ms=i * 1_000,
            end_ms=i * 1_000 + 500,
            text=f"Line {i}",
            translated=f"第{i}句",
        )
        for i in range(1, 21)
    ]
    # Twenty cues have started and finished since the sign did.
    found = SubtitleMatcher(lines).line_at(20_800)
    assert found is not None and found.target_text == "直播中"


def test_a_line_with_no_translation_does_not_take_its_partner_off_the_plate() -> None:
    """The plate can answer for one of them, and going blank answers for neither."""
    half_paired = [
        SubtitleLine(index=0, start_ms=0, end_ms=4_000, text="Hello there", translated="你好"),
        SubtitleLine(index=1, start_ms=2_000, end_ms=6_000, text="Goodbye now"),
    ]
    found = SubtitleMatcher(half_paired).line_at(3_000)
    assert found is not None and found.translated
    assert found.target_text == "你好"


class FakeSemantic:
    """The embedding engine, reduced to the one answer the matcher acts on.

    What is under test is which signal the matcher believes, so the engine is
    replaced by its verdict rather than by a fake HTTP server.
    """

    def __init__(self, hit: SemanticHit | None, ready: bool = True) -> None:
        self._hit = hit
        self.ready = ready
        self.calls = 0

    async def best(self, text: str, indices=None) -> SemanticHit | None:
        self.calls += 1
        return self._hit


def dialogue() -> list[SubtitleLine]:
    """Lines that share no wording, so text scores are unambiguous."""
    return [
        SubtitleLine(
            index=0, start_ms=0, end_ms=2000, text="We should go", translated="我们该走了"
        ),
        SubtitleLine(
            index=1, start_ms=3000, end_ms=5000, text="Before it gets dark", translated="趁天还没黑"
        ),
        SubtitleLine(
            index=2, start_ms=6000, end_ms=8000, text="Nobody is coming", translated="没人会来"
        ),
    ]


async def test_a_near_exact_read_never_troubles_the_embedding_engine() -> None:
    """The reads that need meaning least are the ones text answers instantly."""
    semantic = FakeSemantic(SemanticHit(index=2, score=0.99))
    matcher = SubtitleMatcher(dialogue())

    result = await matcher.match_best("Before it gets dark", semantic=semantic)

    assert result is not None and result.target_text == "趁天还没黑"
    assert result.confidence == TEXT
    assert semantic.calls == 0


async def test_a_read_text_cannot_place_is_placed_by_meaning() -> None:
    """The ordinary case: a different translation of the same line."""
    semantic = FakeSemantic(SemanticHit(index=1, score=0.81))
    matcher = SubtitleMatcher(dialogue())

    result = await matcher.match_best("while there is still light", semantic=semantic)

    assert result is not None and result.target_text == "趁天还没黑"
    assert result.confidence == SEMANTIC


async def test_both_signals_landing_on_one_line_is_the_strongest_answer() -> None:
    """A read text places without conviction - it scores 84.6 here - and meaning
    agrees with. Together they are what the playback clock will anchor on."""
    semantic = FakeSemantic(SemanticHit(index=1, score=0.88))
    matcher = SubtitleMatcher(dialogue())

    result = await matcher.match_best("Before dark now", semantic=semantic)

    assert result is not None and result.target_text == "趁天还没黑"
    assert result.confidence == BOTH
    assert semantic.calls == 1


async def test_a_confident_read_takes_precedence_over_a_different_meaning() -> None:
    """A text answer at all means the read cleared the threshold - 75.0 here -
    so it is real evidence rather than the 20-40 noise most reads score."""
    semantic = FakeSemantic(SemanticHit(index=2, score=0.90))
    matcher = SubtitleMatcher(dialogue())

    result = await matcher.match_best("Ws shauld ga", semantic=semantic)

    assert result is not None and result.target_text == "我们该走了"
    assert result.confidence == TEXT
    assert semantic.calls == 1


async def test_a_meaning_below_the_bar_is_not_an_answer() -> None:
    """Reads too damaged to be anything scored 0.47-0.55 on a real session."""
    semantic = FakeSemantic(SemanticHit(index=1, score=0.52))
    matcher = SubtitleMatcher(dialogue())

    assert await matcher.match_best("一了岔子一虽然可能", semantic=semantic) is None


async def test_without_the_matching_model_a_session_still_matches_on_text() -> None:
    matcher = SubtitleMatcher(dialogue())

    result = await matcher.match_best("Before it gets dark", semantic=None)

    assert result is not None and result.confidence == TEXT
    assert await matcher.match_best("while there is still light", semantic=None) is None


async def test_an_index_that_never_built_is_not_consulted() -> None:
    semantic = FakeSemantic(SemanticHit(index=1, score=0.99), ready=False)
    matcher = SubtitleMatcher(dialogue())

    assert await matcher.match_best("while there is still light", semantic=semantic) is None
    assert semantic.calls == 0


def test_a_cue_the_file_wrote_across_two_rows_reaches_the_plate_as_one() -> None:
    # Files wrap a sentence to suit a narrower plate than this one. Kept, the
    # wrap reads as a second speaker.
    matcher = SubtitleMatcher(
        [
            SubtitleLine(
                index=0,
                start_ms=0,
                end_ms=2000,
                text="Hello there",
                translated="Goodbye now\nand good luck",
            )
        ]
    )
    found = matcher.line_at(1000)
    assert found is not None
    assert found.target_text == "Goodbye now and good luck"


def test_a_wrapped_chinese_cue_is_rejoined_without_a_space() -> None:
    matcher = SubtitleMatcher(
        [
            SubtitleLine(
                index=0, start_ms=0, end_ms=2000, text="Hello", translated="再见了\n祝你好运"
            )
        ]
    )
    found = matcher.line_at(1000)
    assert found is not None
    assert found.target_text == "再见了祝你好运"


def test_two_cues_genuinely_running_at_once_still_get_a_row_each() -> None:
    matcher = SubtitleMatcher(
        [
            SubtitleLine(index=0, start_ms=0, end_ms=2000, text="Hello there", translated="你好"),
            SubtitleLine(
                index=1, start_ms=1000, end_ms=3000, text="Goodbye now", translated="再见"
            ),
        ]
    )
    found = matcher.line_at(1500)
    assert found is not None
    assert found.target_text == "你好\n再见"


def test_one_cue_holding_two_speakers_keeps_a_row_each() -> None:
    """A dash opening every row is the file marking a change of speaker.

    Flattened it would read as one person, and across the subtitle files this
    repo has cached these are up to 92% of a file's multi-row cues.
    """
    matcher = SubtitleMatcher(
        [
            SubtitleLine(
                index=0,
                start_ms=0,
                end_ms=2000,
                text="Hello there",
                translated="- Where were you?\n- Out.",
            )
        ]
    )
    found = matcher.line_at(1000)
    assert found is not None
    assert found.target_text == "- Where were you?\n- Out."


def test_a_dash_opening_only_the_second_row_is_still_a_wrapped_sentence() -> None:
    """One speaker whose sentence happens to wrap onto a dashed aside.

    The rows are a speaker split only when every one of them is marked, so a
    single dash does not buy a cue a second row.
    """
    matcher = SubtitleMatcher(
        [
            SubtitleLine(
                index=0,
                start_ms=0,
                end_ms=2000,
                text="Hello there",
                translated="I went to the shops\n- the ones on the corner.",
            )
        ]
    )
    found = matcher.line_at(1000)
    assert found is not None
    assert found.target_text == "I went to the shops - the ones on the corner."


def korean_bilingual_lines() -> list[SubtitleLine]:
    """The same shape as `bilingual_lines`, in the script that used to defeat it."""
    rows = [
        "우리는 그 산성 통에 뛰어들어\nwe jump into the vat of acid,",
        "당신은 발명가 아니에요?\nAren't you an inventor?",
        "가짜 수정과 총을 가져왔군요\nYou brought fake crystals and a gun",
        "천천히 하세요 보스\nTake your time, boss.",
    ]
    return [
        SubtitleLine(index=i, start_ms=i * 2000, end_ms=i * 2000 + 1500, text=text)
        for i, text in enumerate(rows)
    ]


def test_a_korean_read_is_scored_against_its_own_half_of_a_bilingual_cue() -> None:
    """Telling the rows apart is a question about script, not about spacing.

    The predicate that split them also decides whether whitespace is compacted,
    which Korean needs kept - so Hangul was excluded from it, both rows of a
    Korean cue classified alike, and the read was scored against the pair.
    """
    matcher = SubtitleMatcher(korean_bilingual_lines())
    result = matcher.match("천천히 하세요 보스")
    assert result is not None
    assert result.line_index == 3
    assert result.score == 100.0


def test_the_position_reached_is_answered_between_cues_too() -> None:
    """`line_at` returns nothing in a gap between cues; filling still needs a place."""
    matcher = SubtitleMatcher(
        [
            SubtitleLine(index=0, start_ms=0, end_ms=1000, text="Hello there"),
            SubtitleLine(index=1, start_ms=10_000, end_ms=11_000, text="Goodbye now"),
        ]
    )

    assert matcher.line_at(5_000) is None
    assert matcher.position_at(5_000) == 0
    assert matcher.position_at(10_500) == 1


def test_nothing_has_started_before_the_first_cue() -> None:
    matcher = SubtitleMatcher(make_lines())

    assert matcher.position_at(-5_000) == 0


@pytest.mark.parametrize(
    ("line", "read", "telling"),
    [
        ("Nobody told me the last ferry was cancelled", None, True),
        ("Nobody told me the last ferry was cancelled", "Nobody told me the last fery was", False),
        ("What are you doing?", None, False),
        ("末班船取消了没人告诉我", None, True),
        ("末班船取消了没人告诉我\nNobody told me", "末班船取消了没人告诉我", True),
        ("你怎么来了", None, False),
    ],
    ids=["long", "part of a long line", "stock", "Chinese", "bilingual cue", "Chinese stock"],
)
def test_only_a_long_line_read_whole_tells_the_file(line, read, telling) -> None:
    result = SubtitleMatcher([SubtitleLine(0, 0, 1000, line)]).match(read or line)
    assert result is not None and result.telling is telling


SIMPLIFIED = [
    "我还以为你早就已经走了",
    "你听见楼上的声音了吗",
    "他为什么不愿意见我们",
    "这件事发生在你来之后",
]
TRADITIONAL = [
    "我還以為你早就已經走了",
    "你聽見樓上的聲音了嗎",
    "他為什麼不願意見我們",
    "這件事發生在你來之後",
]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows converts the script")
@pytest.mark.parametrize(
    ("in_file", "on_screen"), [(SIMPLIFIED, TRADITIONAL), (TRADITIONAL, SIMPLIFIED)]
)
def test_a_file_follows_a_screen_in_the_other_chinese_script(in_file, on_screen) -> None:
    lines = [
        SubtitleLine(index=i, start_ms=i * 1000, end_ms=(i + 1) * 1000, text=text)
        for i, text in enumerate(in_file)
    ]
    matcher = SubtitleMatcher(lines)
    for index, text in enumerate(on_screen):
        result = matcher.match(text)
        assert result is not None
        assert (result.line_index, result.score) == (index, 100)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows converts the script")
def test_simplifying_keeps_everything_that_is_not_traditional() -> None:
    kept = "𠮷野家 🎬 Hello ありがとう 안녕, 7"
    assert to_simplified(kept) == kept
