from PIL import Image, ImageChops, ImageDraw

from meocosub2.playback_observation import PlaybackObserver
from meocosub2.timeline import PlaybackState

REGION = (0, 0, 640, 240)


def video_frame() -> Image.Image:
    pixels = bytes(64 + ((x // 7 + y // 7) % 2) * 48 for y in range(240) for x in range(640))
    return Image.frombytes("L", (640, 240), pixels)


def test_distributed_motion_needs_consecutive_frames() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    assert observer.observe(frame, REGION, 0) is PlaybackState.UNCERTAIN
    assert observer.observe(ImageChops.offset(frame, 5, 0), REGION, 0.25) is PlaybackState.UNCERTAIN
    assert observer.observe(ImageChops.offset(frame, 10, 0), REGION, 0.5) is PlaybackState.ADVANCING


def test_slow_motion_survives_half_second_capture_jitter_and_stillness_does_not() -> None:
    observer = PlaybackObserver()
    frame = Image.frombytes(
        "L", (640, 240), bytes(64 + x // 4 for _ in range(240) for x in range(640))
    )
    states = [
        observer.observe(ImageChops.offset(frame, int(now * 32), 0), REGION, now)
        for now in (0, 0.51, 1.02, 1.53, 2.04, 2.55)
    ]
    assert states[-3:] == [PlaybackState.ADVANCING] * 3
    paused = ImageChops.offset(frame, int(2.55 * 32), 0)
    # Hysteresis retains a brief motion observation, then releases it.
    observer.observe(paused, REGION, 3.06)
    for now in (3.57, 4.08):
        assert observer.observe(paused, REGION, now) is PlaybackState.UNCERTAIN


def test_motion_window_does_not_bridge_a_capture_outage() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    observer.observe(frame, REGION, 0)
    observer.observe(ImageChops.offset(frame, 5, 0), REGION, 0.25)
    assert observer.observe(ImageChops.offset(frame, 10, 0), REGION, 10) is PlaybackState.UNCERTAIN
    assert (
        observer.observe(ImageChops.offset(frame, 15, 0), REGION, 10.25) is PlaybackState.UNCERTAIN
    )


def test_periodic_motion_does_not_alias_the_one_second_baseline() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    states = [
        observer.observe(ImageChops.offset(frame, (index % 4) * 5, 0), REGION, index * 0.25)
        for index in range(12)
    ]
    assert states[-4:] == [PlaybackState.ADVANCING] * 4


def test_stillness_black_frames_and_local_cursor_changes_do_not_claim_motion() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    cursor = frame.copy()
    ImageDraw.Draw(cursor).ellipse((120, 55, 145, 80), fill=255)
    observer.observe(frame, REGION, 0)
    assert observer.observe(frame, REGION, 0.125) is PlaybackState.UNCERTAIN
    assert observer.observe(cursor, REGION, 0.25) is PlaybackState.UNCERTAIN
    assert observer.observe(frame, REGION, 0.5) is PlaybackState.UNCERTAIN
    black = Image.new("L", frame.size)
    assert observer.observe(black, REGION, 0.75) is PlaybackState.UNCERTAIN
    assert observer.observe(black, REGION, 1) is PlaybackState.UNCERTAIN


def test_subtitle_rows_and_controls_below_sample_do_not_claim_motion() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    with_controls = frame.copy()
    ImageDraw.Draw(with_controls).rectangle((0, 170, 639, 239), fill=255)
    observer.observe(frame, REGION, 0)
    assert observer.observe(with_controls, REGION, 0.25) is PlaybackState.UNCERTAIN
    assert observer.observe(frame, REGION, 0.5) is PlaybackState.UNCERTAIN


def test_a_scene_cut_does_not_provide_continuous_motion_evidence() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    cut = ImageChops.invert(frame)
    observer.observe(frame, REGION, 0)
    assert observer.observe(cut, REGION, 0.25) is PlaybackState.UNCERTAIN
    assert observer.observe(cut, REGION, 0.5) is PlaybackState.UNCERTAIN
    assert observer.observe(cut, REGION, 0.75) is PlaybackState.UNCERTAIN


def test_capture_region_change_or_long_gap_discards_old_sample() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    moving = ImageChops.offset(frame, 5, 0)
    observer.observe(frame, REGION, 0)
    assert observer.observe(moving, (10, 0, 640, 240), 0.25) is PlaybackState.INVALIDATED
    assert observer.observe(frame, (10, 0, 640, 240), 10) is PlaybackState.UNCERTAIN
    observer.reset()
    assert observer.observe(moving, (10, 0, 640, 240), 10.25) is PlaybackState.UNCERTAIN


def test_frame_from_a_different_region_size_is_discarded() -> None:
    observer = PlaybackObserver()
    frame = video_frame()
    assert observer.observe(frame, (0, 0, 640), 0) is PlaybackState.UNCERTAIN
    assert observer.observe(frame, (0, 0, 800, 240), 0) is PlaybackState.UNCERTAIN
    assert observer.observe(ImageChops.offset(frame, 5, 0), REGION, 0.25) is PlaybackState.UNCERTAIN


def test_subtitle_only_crop_stays_uncertain() -> None:
    observer = PlaybackObserver()
    frame = video_frame().crop((0, 160, 640, 240))
    assert observer.observe(frame, (0, 160, 640, 80), 0) is PlaybackState.UNCERTAIN
    assert (
        observer.observe(ImageChops.offset(frame, 5, 0), (0, 160, 640, 80), 0.25)
        is PlaybackState.UNCERTAIN
    )


def test_letterbox_with_changing_subtitles_stays_uncertain() -> None:
    observer = PlaybackObserver()
    frame = Image.new("L", (640, 240))
    for second, text in enumerate(("One line", "Two lines", "A third")):
        with_subtitle = frame.copy()
        draw = ImageDraw.Draw(with_subtitle)
        draw.text((190, 45), text * 4, fill=255)
        draw.text((190, 75), text * 4, fill=255)
        assert observer.observe(with_subtitle, REGION, second * 0.25) is PlaybackState.UNCERTAIN


# Where a strip with two rows can be over a 1280 by 720 picture, one row at a time.
STRIP = {1: (300, 200, 680, 60), 2: (240, 160, 800, 100)}


def watched_frame(offset: int, line: int) -> Image.Image:
    blocks = bytes(64 + (x + y) % 2 * 80 for y in range(18) for x in range(32))
    scene = Image.frombytes("L", (32, 18), blocks).resize((1280, 720), Image.Resampling.NEAREST)
    image = ImageChops.offset(scene, offset, 0)
    x, y, width, height = STRIP[line % 2 + 1]
    draw = ImageDraw.Draw(image)
    draw.rectangle((x, y, x + width - 1, y + height - 1), fill=20)
    for word in range(8):
        draw.rectangle(
            (x + 20 + word * 80, y + 10, x + 40 + word * 80 + line * 7 % 40, y + 50), fill=235
        )
    return image


def test_a_captured_strip_over_the_picture_does_not_hide_a_pause() -> None:
    region = (-1280, 40, 1280, 720)
    covered = {line: [(x - 1280, y + 40, w, h)] for line, (x, y, w, h) in STRIP.items()}

    def first_stop(masked: bool) -> float | None:
        observer = PlaybackObserver()
        for step in range(48):
            at, line = step * 0.25, step // 6
            frame = watched_frame(min(step, 6) * 16, line)
            boxes = covered[line % 2 + 1] if masked else ()
            state = observer.observe(frame, region, at, covered=boxes)
            if 1 < step < 6:
                assert state is PlaybackState.ADVANCING
            if state is PlaybackState.STOPPED:
                return at
        return None

    # The picture is still from 1.5 s, while the strip has a new line every 1.5 s.
    assert first_stop(masked=False) is None
    assert first_stop(masked=True) == 3.75


def test_a_picture_that_is_all_covered_is_no_evidence_of_a_pause() -> None:
    observer = PlaybackObserver()
    for step in range(20):
        state = observer.observe(video_frame(), REGION, step * 0.25, covered=[REGION])
        assert state is PlaybackState.UNCERTAIN


def test_too_little_in_view_beside_our_windows_is_no_evidence_of_a_pause() -> None:
    # The middle of the shot moves under the strip. What is left of it is a still wall.
    observer = PlaybackObserver()
    region, strip = (0, 0, 1280, 720), (240, 50, 800, 300)
    for step in range(24):
        image = watched_frame(0, 1)
        image.paste(ImageChops.offset(image, step * 16, 0).crop((240, 50, 1040, 350)), (240, 50))
        state = observer.observe(image, region, step * 0.25, covered=[strip])
        assert state is PlaybackState.UNCERTAIN


def test_controls_that_open_over_a_paused_picture_keep_the_pause() -> None:
    observer = PlaybackObserver()
    region, controls = (0, 0, 1280, 720), (240, 50, 800, 300)
    states = []
    for step in range(28):
        covered = [controls] if 14 <= step < 20 else ()
        image = watched_frame(min(step, 4) * 16, 1)
        states.append(observer.observe(image, region, step * 0.25, covered=covered))
    assert states[13] is PlaybackState.STOPPED
    assert set(states[14:21]) == {PlaybackState.UNCERTAIN}
    assert states[21:] == [PlaybackState.STOPPED] * 7
