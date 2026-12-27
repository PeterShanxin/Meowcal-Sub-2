"""The situations the exam puts the app in, each built from a seed.

A situation changes one thing about an otherwise ordinary session, so its score
can be read against the clean one. Every number below is a choice for the exam,
not a measurement of real viewing.
"""

from __future__ import annotations

import random
from collections.abc import Callable

from scripts.playback_exam import episode as episodes
from scripts.playback_exam.viewing import OcrNoise, Player, Segment, Viewing, files, pictures

START_WALL = 1_000.0
DURATION_S = 240.0
# The ad a streaming service plays before the episode the files were cut for.
AD_MS = 30_000
# 25 fps releases run 4.1% faster than 23.976 fps ones.
PAL_RATE = 25 / 23.976
EDIT_CUT_MS = 20_000


def _start(rng: random.Random, episode: episodes.Episode, needed_s: float) -> int:
    latest = max(5_000, episode.end_ms - int(needed_s * 1000) - 5_000)
    return rng.randint(5_000, latest)


def _plain(rng: random.Random, episode, offset: int = 0) -> list[Segment]:
    return [Segment(START_WALL, _start(rng, episode, DURATION_S) + offset)]


def _viewing(kind: str, seed: int, episode, segments, **overrides) -> Viewing:
    source, target, expected = files(
        episode,
        target_map=overrides.pop("target_map", lambda ms: ms),
        bilingual=overrides.pop("bilingual", False),
        ad_ms=overrides.get("ad_ms", 0),
    )
    shown = {"main": pictures(episode, overrides.get("ad_ms", 0))}
    if "other" in overrides:
        shown["other"] = pictures(overrides.pop("other"))
    viewing = Viewing(
        kind=kind,
        seed=seed,
        duration_s=DURATION_S,
        player=Player(segments),
        pictures=shown,
        source_lines=source,
        target_lines=target,
        expected=expected,
        source_events=[cue.events for cue in episode.source],
        **overrides,
    )
    return viewing


def clean(seed: int, rng: random.Random, episode) -> Viewing:
    return _viewing("clean", seed, episode, _plain(rng, episode))


def ocr_typos(seed, rng, episode):
    noise = OcrNoise(char_error=0.12)
    return _viewing("ocr_typos", seed, episode, _plain(rng, episode), noise=noise)


def missed_reads(seed, rng, episode):
    noise = OcrNoise(blank=0.25, row_drop=0.4)
    return _viewing("missed_reads", seed, episode, _plain(rng, episode), noise=noise)


def half_reads(seed, rng, episode):
    noise = OcrNoise(fade_ms=400, partial=0.9)
    return _viewing("half_reads", seed, episode, _plain(rng, episode), noise=noise)


def slow_ocr(seed, rng, episode):
    noise = OcrNoise(latency_ms=(200, 900), spike=0.08, spike_ms=(1_500, 4_000))
    return _viewing("slow_ocr", seed, episode, _plain(rng, episode), noise=noise)


def pauses(seed, rng, episode):
    media = _start(rng, episode, DURATION_S)
    segments, wall = [Segment(START_WALL, media)], START_WALL
    for _ in range(3):
        wall += rng.uniform(30, 55)
        media += int((wall - segments[-1].wall) * 1000)
        segments.append(Segment(wall, media, rate=0))
        wall += rng.uniform(3, 20)
        segments.append(Segment(wall, media))
    return _viewing("pauses", seed, episode, segments)


def _seeks(seed, rng, episode, kind, low, high):
    # Leave room for both jumps inside the episode, whichever way they go.
    earliest = 5_000 + max(0, -2 * low)
    latest = episode.end_ms - int(DURATION_S * 1000) - max(0, 2 * high) - 5_000
    media = rng.randint(earliest, max(earliest, latest))
    segments = [Segment(START_WALL, media)]
    for wall in (START_WALL + rng.uniform(50, 80), START_WALL + rng.uniform(140, 170)):
        media += int((wall - segments[-1].wall) * 1000) + rng.randint(low, high)
        segments.append(Segment(wall, max(0, min(media, episode.end_ms - 10_000))))
        media = segments[-1].media
    return _viewing(kind, seed, episode, segments)


def seek_forward(seed, rng, episode):
    return _seeks(seed, rng, episode, "seek_forward", 30_000, 300_000)


def seek_back(seed, rng, episode):
    return _seeks(seed, rng, episode, "seek_back", -200_000, -20_000)


def fast_playback(seed, rng, episode):
    rate = rng.choice([1.25, 1.5, 2.0])
    media = _start(rng, episode, DURATION_S * rate)
    return _viewing("fast_playback", seed, episode, [Segment(START_WALL, media, rate)])


def next_episode(seed, rng, episode):
    other = episodes.build(seed + 1_000_000)
    media = _start(rng, episode, DURATION_S)
    switch = START_WALL + rng.uniform(90, 150)
    segments = [
        Segment(START_WALL, media),
        Segment(switch, rng.randint(5_000, other.end_ms // 2), video="other"),
    ]
    return _viewing("next_episode", seed, episode, segments, other=other)


def target_offset(seed, rng, episode):
    shift = rng.choice([-1, 1]) * rng.randint(1_500, 4_000)
    return _viewing(
        "target_offset", seed, episode, _plain(rng, episode), target_map=lambda ms: ms + shift
    )


def target_offset_shared(seed, rng, episode):
    shift = rng.choice([-1, 1]) * rng.randint(1_500, 4_000)
    return _viewing(
        "target_offset_shared",
        seed,
        episode,
        _plain(rng, episode),
        target_map=lambda ms: ms + shift,
        bilingual=True,
    )


def target_rate(seed, rng, episode):
    return _viewing(
        "target_rate",
        seed,
        episode,
        _plain(rng, episode),
        target_map=lambda ms: int(ms / PAL_RATE),
    )


def target_edit(seed, rng, episode):
    media = _start(rng, episode, DURATION_S)
    cut = media + rng.randint(40_000, 120_000)

    def to_file(ms: int) -> int | None:
        if ms < cut:
            return ms
        return ms - EDIT_CUT_MS if ms >= cut + EDIT_CUT_MS else None

    return _viewing("target_edit", seed, episode, [Segment(START_WALL, media)], target_map=to_file)


def ad_intro(seed, rng, episode):
    # The viewer starts the stream from the beginning, ad included.
    media = rng.randint(0, 10_000)
    return _viewing("ad_intro", seed, episode, [Segment(START_WALL, media)], ad_ms=AD_MS)


def long_silence(seed, rng, episode):
    quiet = _longest_gap(episode)
    media = max(0, quiet - rng.randint(40_000, 80_000))
    return _viewing("long_silence", seed, episode, [Segment(START_WALL, media)])


def _longest_gap(episode) -> int:
    """Where the longest silence starts, among those the session can play through."""
    room = episode.end_ms - int(DURATION_S * 1000)
    gaps = [
        (following.start - event.end, event.end)
        for event, following in zip(episode.events, episode.events[1:], strict=False)
        if event.end < room
    ]
    return max(gaps)[1]


def crosstalk(seed, rng, episode):
    return _viewing("crosstalk", seed, episode, _plain(rng, episode))


KINDS: dict[str, tuple[Callable, dict]] = {
    "clean": (clean, {}),
    "ocr_typos": (ocr_typos, {}),
    "missed_reads": (missed_reads, {}),
    "half_reads": (half_reads, {}),
    "slow_ocr": (slow_ocr, {}),
    "pauses": (pauses, {}),
    "seek_forward": (seek_forward, {}),
    "seek_back": (seek_back, {}),
    "fast_playback": (fast_playback, {}),
    "next_episode": (next_episode, {}),
    "target_offset": (target_offset, {}),
    "target_offset_shared": (target_offset_shared, {}),
    "target_rate": (target_rate, {}),
    "target_edit": (target_edit, {}),
    "ad_intro": (ad_intro, {}),
    "long_silence": (long_silence, {"silence_share": 0.02}),
    "crosstalk": (crosstalk, {"overlap_share": 0.25}),
}


def build(kind: str, seed: int) -> Viewing:
    make, episode_options = KINDS[kind]
    rng = random.Random(f"{kind}:{seed}")
    episode = episodes.build(seed, **episode_options)
    return make(seed, rng, episode)
