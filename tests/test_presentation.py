from dataclasses import asdict

import pytest

from meocosub2.models import SubtitleLine
from meocosub2.presentation import PresentationTrack


def line(
    index: int, start: int, end: int, text: str, translated: str = "", source: str = "human"
) -> SubtitleLine:
    cue = SubtitleLine(index=index, start_ms=start, end_ms=end, text=text, translated=translated)
    cue.translation_source = source
    return cue


def test_target_segmentation_preserves_each_active_target_cue() -> None:
    source = [line(0, 0, 4000, "source")]
    target = [line(3, 0, 2000, "first"), line(4, 2000, 4000, "second")]

    track = PresentationTrack(source, target)

    assert track.resolve_at(1000).text == "first"
    assert track.resolve_at(2500).text == "second"
    assert [asdict(cue) for cue in track.resolve_at(2500).cues] == [
        {"index": 4, "start_ms": 2000, "end_ms": 4000, "kind": "target"}
    ]


def test_adjacent_target_cues_are_half_open() -> None:
    track = PresentationTrack(
        [line(0, 0, 2000, "source")],
        [line(0, 0, 1000, "left"), line(1, 1000, 2000, "right")],
    )

    assert track.resolve_at(999).text == "left"
    assert track.resolve_at(1000).text == "right"


def test_true_target_overlap_keeps_both_cues_in_target_start_order() -> None:
    track = PresentationTrack(
        [line(0, 0, 3000, "source")],
        [line(3, 500, 2500, "late\nwrap"), line(4, 0, 1500, "early\nwrap")],
    )

    frame = track.resolve_at(1000)

    assert frame.text == "early wrap\nlate wrap"
    assert track.answer(track.source_lines[0]) == "early wrap\nlate wrap"
    assert [cue.index for cue in frame.cues] == [4, 3]


def test_target_coverage_keeps_silence_between_target_intervals() -> None:
    source = [line(0, 0, 5000, "source", "own")]
    target = [line(0, 1000, 2000, "target")]
    track = PresentationTrack(source, target)

    assert track.answer(source[0]) == "target"
    assert track.resolve_at(500).text == ""
    assert track.resolve_at(1000).text == "target"
    assert track.resolve_at(2000).text == ""


def test_next_change_uses_short_projected_target_boundaries() -> None:
    source = [line(0, 0, 5000, "source")]
    target = [line(0, 1000, 1100, "brief")]
    track = PresentationTrack(source, target)

    assert track.next_change_ms(999) == 1000
    assert track.next_change_ms(1000) == 1100


def test_uncovered_source_uses_current_human_then_model_translation() -> None:
    source = [line(0, 0, 2000, "source", "human answer")]
    track = PresentationTrack(source, [])

    assert track.resolve_at(1000).cues[0].kind == "human"
    source[0].translated = "model answer"
    source[0].translation_source = "model"

    frame = track.resolve_at(1000)
    assert frame.text == "model answer"
    assert frame.cues[0].kind == "model"


@pytest.mark.parametrize("texts", [[], [" \t"], ["甲\n乙"], ["- One\n- Two"], ["", "second"]])
def test_coverage_agrees_with_the_current_playback_answer(texts: list[str]) -> None:
    cue = line(0, 0, 1000, "source")
    targets = [line(i, 0, 1000, text) for i, text in enumerate(texts)]
    track = PresentationTrack([cue], targets)

    for translation in ("", "new answer"):
        cue.translated = translation
        assert track.has_answer(cue) == bool(track.answer(cue))
    if targets:
        targets[0].text = "updated target"
        assert track.has_answer(cue) == bool(track.answer(cue))


def test_overlapping_source_fallbacks_keep_each_cue_formatting_and_a_row_between_cues() -> None:
    source = [
        line(0, 0, 2000, "first", "first\nwrapped"),
        line(1, 0, 2000, "second", "second\nwrapped"),
    ]

    frame = PresentationTrack(source, []).resolve_at(1000)

    assert frame.text == "first wrapped\nsecond wrapped"
    assert [cue.index for cue in frame.cues] == [0, 1]


def test_partial_target_overlap_never_becomes_source_fallback() -> None:
    source = [line(0, 0, 4000, "source", "own")]
    target = [line(0, 1000, 2000, "target")]
    track = PresentationTrack(source, target)

    assert track.resolve_at(0).text == ""
    assert track.resolve_at(3000).text == ""


def test_ordered_unique_anchors_choose_robust_offset_and_ignore_repeats() -> None:
    source = [
        line(index, index * 2000, index * 2000 + 1000, f"s{index}", f"anchor {index}")
        for index in range(10)
    ]
    target = [
        line(
            index,
            index * 2000 + (1300 if index == 9 else 900),
            index * 2000 + (2300 if index == 9 else 1900),
            f"anchor {index}",
        )
        for index in range(10)
    ]
    source.extend(
        [
            line(10, 20_000, 21_000, "s10", "repeated"),
            line(11, 22_000, 23_000, "s11", "repeated"),
        ]
    )
    target.extend(
        [
            line(10, 20_900, 21_900, "repeated"),
            line(11, 22_900, 23_900, "repeated"),
        ]
    )

    track = PresentationTrack(source, target)

    assert track.anchor_count == 10
    assert track.offset_ms == 900


def test_model_translation_does_not_anchor_and_no_anchors_defaults_to_zero() -> None:
    source = [line(0, 1000, 2000, "source", "same", "model")]
    target = [line(0, 1900, 2900, "same")]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 0
    assert track.offset_ms == 0
    assert track.offset_corroborated is False


@pytest.mark.parametrize(
    "target_starts",
    [
        (10_000, 30_000, 50_000),  # Same-release clocks.
        (12_000, 32_000, 52_000),  # A constant two-second delay.
        (10_100, 30_300, 50_500),  # A one-percent rate difference.
        (10_000, 30_000, 65_000),  # An edit before the last cue.
    ],
)
def test_monolingual_tracks_without_shared_text_leave_offset_uncorroborated(
    target_starts: tuple[int, int, int],
) -> None:
    source = [
        line(index, start, start + 1000, f"源字幕{index}")
        for index, start in enumerate((10_000, 30_000, 50_000))
    ]
    target = [
        line(index, start, start + 1000, f"English {index}")
        for index, start in enumerate(target_starts)
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 0
    assert track.offset_corroborated is False


def test_shared_human_cues_can_corroborate_zero_offset() -> None:
    source = [
        line(0, 0, 1000, "source one", "first"),
        line(1, 2000, 3000, "source two", "second"),
    ]
    target = [line(0, 0, 1000, "first"), line(1, 2000, 3000, "second")]

    track = PresentationTrack(source, target)

    assert track.offset_ms == 0
    assert track.offset_corroborated is True


def test_single_unique_phrase_does_not_set_global_offset() -> None:
    source = [line(0, 0, 1000, "source", "okay")]
    target = [line(0, 60_000, 61_000, "okay")]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 1
    assert track.offset_ms == 0
    assert track.offset_corroborated is False


def test_two_inconsistent_anchors_default_to_zero_offset() -> None:
    source = [
        line(0, 0, 1000, "source one", "first"),
        line(1, 2000, 3000, "source two", "second"),
    ]
    target = [
        line(0, 60_000, 61_000, "first"),
        line(1, 122_000, 123_000, "second"),
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 2
    assert track.offset_ms == 0
    assert track.offset_corroborated is False


def test_agreeing_anchors_at_200_ms_p90_residual_set_global_offset() -> None:
    source = [
        line(0, 0, 1000, "source one", "first"),
        line(1, 2000, 3000, "source two", "second"),
    ]
    target = [
        line(0, 900, 1900, "first"),
        line(1, 3300, 4300, "second"),
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 2
    assert track.offset_ms == 1100


def test_anchor_p90_residual_above_200_ms_defaults_to_zero_offset() -> None:
    source = [
        line(0, 0, 1000, "source one", "first"),
        line(1, 2000, 3000, "source two", "second"),
    ]
    target = [
        line(0, 900, 1900, "first"),
        line(1, 3302, 4302, "second"),
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 2
    assert track.offset_ms == 0


def test_each_candidate_calculates_its_own_offset() -> None:
    target = [
        line(0, 1000, 2000, "shared first"),
        line(1, 3000, 4000, "shared second"),
    ]
    first = PresentationTrack(
        [
            line(0, 0, 1000, "a", "shared first"),
            line(1, 2000, 3000, "b", "shared second"),
        ],
        target,
    )
    second = PresentationTrack(
        [
            line(0, 500, 1500, "c", "shared first"),
            line(1, 2500, 3500, "d", "shared second"),
        ],
        target,
    )

    assert first.offset_ms == 1000
    assert second.offset_ms == 500


def test_a_long_target_cue_covers_source_cues_past_the_shorter_ones_after_it() -> None:
    source = [line(0, 3500, 3600, "during b"), line(1, 6000, 7000, "after b")]
    target = [
        line(0, 0, 10_000, "sign"),
        line(1, 1000, 2000, "a"),
        line(2, 3000, 4000, "b"),
    ]

    track = PresentationTrack(source, target)

    assert track.answer(source[0]) == "sign\nb"
    assert track.answer(source[1]) == "sign"


def test_equally_long_anchor_chains_prefer_the_earlier_target_position() -> None:
    # "first" crosses "second" in the target file. Both one-anchor chains can
    # lead to "third"; the one ending earlier in the target is taken, so the
    # offset comes from "second" and "third", which agree.
    source = [
        line(0, 0, 1000, "s0", "first"),
        line(1, 2000, 3000, "s1", "second"),
        line(2, 8000, 9000, "s2", "third"),
    ]
    target = [
        line(0, 3000, 4000, "second"),
        line(1, 5000, 6000, "first"),
        line(2, 9000, 10_000, "third"),
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 2
    assert track.offset_ms == 1000


def test_long_target_overlap_work_scales_with_actual_pairs() -> None:
    comparisons = 0

    class Timestamp(int):
        def __lt__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__lt__(other)

        def __le__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__le__(other)

        def __gt__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__gt__(other)

        def __ge__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__ge__(other)

    count = 1024
    source = [line(i, Timestamp(i * 10), Timestamp(i * 10 + 5), "source") for i in range(count)]
    target = [line(0, Timestamp(0), Timestamp(count * 10), "sign")]
    target += [
        line(i + 1, Timestamp(i * 10), Timestamp(i * 10 + 5), "dialogue") for i in range(count)
    ]
    track = PresentationTrack(source, target)

    assert all(track.answer(cue) == "sign\ndialogue" for cue in source)
    # Count comparisons, not wall time: one long cue must not trigger a scan
    # across all expired dialogue for every source. This allows sorting cost.
    assert comparisons < count * 100


def test_nested_intervals_and_backward_seeks_keep_every_active_cue():
    cues = [line(0, 10, 800, "long"), line(1, 20, 40, "short"), line(2, 50, 70, "next")]
    track = PresentationTrack([], cues)
    for ms, expected in [(55, "long\nnext"), (800, ""), (30, "long\nshort"), (40, "long"), (9, "")]:
        assert track.resolve_at(ms).text == expected


def irregular_dialogue(count: int = 60) -> list[tuple[int, int]]:
    """Cue times with uneven lengths and gaps, like real dialogue."""
    cues, at = [], 1_000
    for index in range(count):
        length = 900 + (index * 731) % 2_300
        cues.append((at, at + length))
        at += length + 150 + (index * 457) % 1_900
    return cues


def test_cue_edges_calibrate_an_offset_without_shared_text() -> None:
    timing = irregular_dialogue()
    source = [line(i, start, end, f"源{i}") for i, (start, end) in enumerate(timing)]
    target = [line(i, start + 2_400, end + 2_400, f"t{i}") for i, (start, end) in enumerate(timing)]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 0
    assert track.offset_ms == 2_400
    assert track.offset_corroborated is True
    assert track.resolve_at(timing[5][0] + 10).text == "t5"


def test_one_clock_stays_at_zero_offset() -> None:
    timing = irregular_dialogue()
    source = [line(i, start, end, f"源{i}") for i, (start, end) in enumerate(timing)]
    # Two translators break the same dialogue a little differently.
    target = [line(i, start + 40, end - 30, f"t{i}") for i, (start, end) in enumerate(timing)]

    track = PresentationTrack(source, target)

    assert track.offset_ms == 0
    assert track.offset_corroborated is True


def test_a_rate_difference_is_not_mistaken_for_an_offset() -> None:
    timing = irregular_dialogue(120)
    source = [line(i, start, end, f"源{i}") for i, (start, end) in enumerate(timing)]
    rate = 25 / 23.976
    target = [
        line(i, int(start / rate), int(end / rate), f"t{i}")
        for i, (start, end) in enumerate(timing)
    ]

    track = PresentationTrack(source, target)

    assert track.offset_ms == 0
    assert track.offset_corroborated is False


def test_unrelated_timing_leaves_the_clock_unverified() -> None:
    timing = irregular_dialogue()
    source = [line(i, start, end, f"源{i}") for i, (start, end) in enumerate(timing)]
    shifts = [(i * 389) % 1_700 for i in range(len(timing))]
    target = [
        line(i, start + shift, end + shift + (i * 613) % 900, f"t{i}")
        for i, ((start, end), shift) in enumerate(zip(timing, shifts, strict=True))
    ]

    track = PresentationTrack(source, target)

    assert track.offset_corroborated is False


def test_a_pair_shifted_only_in_part_keeps_one_clock() -> None:
    # Most cues moved by 2.4 s and the rest did not: no single offset fits.
    timing = irregular_dialogue(100)
    source = [line(i, start, end, f"源{i}") for i, (start, end) in enumerate(timing)]
    target = [
        line(i, start + shift, end + shift, f"t{i}")
        for i, (start, end) in enumerate(timing)
        for shift in [2_400 if i < 60 else 0]
    ]

    track = PresentationTrack(source, target)

    assert track.offset_ms == 0
    assert track.offset_corroborated is False


def test_shared_text_that_disagrees_is_not_overruled_by_cue_edges() -> None:
    timing = irregular_dialogue()
    shared = {3: 0, 20: 5_000, 40: -4_000}
    source = [
        line(i, start, end, f"源{i}", translated=f"t{i}" if i in shared else "")
        for i, (start, end) in enumerate(timing)
    ]
    target = [
        line(i, start + 2_400 + shared.get(i, 0), end + 2_400 + shared.get(i, 0), f"t{i}")
        for i, (start, end) in enumerate(timing)
    ]

    track = PresentationTrack(source, target)

    assert track.anchor_count == 3
    assert track.offset_ms == 0
    assert track.offset_corroborated is False
