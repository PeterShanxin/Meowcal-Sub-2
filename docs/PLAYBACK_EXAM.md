# Playback exam

The playback exam measures when the plate shows the wrong line. It runs the
shipping capture loop against invented viewing sessions whose correct answer is
known at every moment, then scores the plate the way a viewer experiences it.
It complements real-device evidence in [playback evidence](PLAYBACK_EVIDENCE.md);
it does not replace it.

## What runs and what is replaced

| Part | In the exam |
| --- | --- |
| `sync.run_session_loop`, `CandidateSession`, `SubtitleGate`, `SubtitleMatcher`, `PlaybackTimeline`, `PresentationTrack`, the renderer and gap fill | Unchanged shipping code |
| Time | A virtual-time event loop. A four-minute session runs in under a second and repeats exactly |
| Screen capture and OCR | Reads of the simulated picture, with recognition errors seeded by the frame and latency seeded by the moment, so two versions of the app see the same errors |
| Playback evidence | An idealized observer: advancing while the video plays, uncertain for the first two seconds of a pause, then stopped. Pauses and resumes are dated to the moment they happened |
| Translation engine | A stand-in that marks its output, so the score can tell machine text apart |
| Embedding engine | Off, or a seeded stand-in. Results with the stand-in are reported separately. Like the real index, it cannot tell identical lines apart |
| Display lag | `DISPLAY_LEAD_MS` is set to 0. The 650 ms lag compensates real-player latency that the exam does not simulate |

## The invented episode

[`scripts/playback_exam/episode.py`](../scripts/playback_exam/episode.py)
generates a 22-minute episode of about 340 lines from a phrase bank written for
the exam. No real subtitle is used. Each line exists three times:

- the picture burns in one translator's Chinese;
- the source file carries another translator's Chinese for the same dialogue,
  identical for 15% of lines, one word different for 25%, reworded for the rest;
- the target file carries English cut at its own boundaries.

Short replies such as 好的 and 什么 recur through the episode. Two speakers
sometimes overlap. The files split and merge lines differently and move each
boundary by up to 150 ms (source) or 200 ms (target).

## Situations

Each situation changes one thing about an ordinary four-minute session.
[`scenarios.py`](../scripts/playback_exam/scenarios.py) holds the exact values.

| Situation | What changes |
| --- | --- |
| `clean` | Nothing: 2% character errors, occasional blank reads and dropped rows |
| `ocr_typos` | 12% character errors |
| `missed_reads` | A quarter of reads come back blank; two-row cues often lose a row |
| `half_reads` | Reads within 400 ms of a cue's first or last frame catch it half drawn |
| `slow_ocr` | Recognition takes 0.2–0.9 s, with frequent 1.5–4 s stalls |
| `pauses` | Three pauses of 3–20 s |
| `seek_forward`, `seek_back` | Two jumps of 30–300 s forward, or 20–200 s back |
| `fast_playback` | 1.25×, 1.5× or 2× speed |
| `next_episode` | Halfway through, the viewer moves to another episode while the session keeps the first file |
| `target_offset` | The target file is 1.5–4 s early or late, and the source carries no English to calibrate it |
| `target_offset_shared` | The same, but the source carries English that matches the target |
| `target_rate` | The target file was timed for a 25 fps release |
| `target_edit` | The target file was cut from a release missing 20 s of the scene. The truth keeps that scene's lines |
| `ad_intro` | The stream plays a 30 s ad before the episode the files were cut for |
| `long_silence` | The session crosses the episode's longest silence (30–90 s) |
| `crosstalk` | A quarter of lines overlap the previous one |

## Scores

The plate is sampled every 10 ms against the target cues that belong on screen
at the video's position. A plate that matches within 300 ms of the true
boundaries is right. Otherwise the sample counts as one of these:

| Score | Meaning |
| --- | --- |
| Wrong | Another line's translation, or the right line with one that does not belong. These are the seconds a viewer reads a wrong subtitle |
| Should be empty | Text where no line belongs |
| Missing | No text, or one of two rows, where a line belongs. Two cues with the same text are two rows |
| Machine | Stand-in translation whose input came only from lines on screen within the tolerance. The stand-in records which picture rows each input was read from, so a stale line that resembles the current one still counts as wrong. Not counted as wrong otherwise |
| First right line | Seconds from the first line that should show until the plate first shows a right line |
| Recovery after a jump | The same, counted from each seek. After a switch to another episode, the seconds until the plate stops showing the first episode's lines |
| Clock wrong | Seconds the clock was anchored more than 1 s from the video |

The JSON output also splits wrong seconds by where the clock stood: not
anchored, late by more than 300 ms, early by more than 300 ms, or on time.
Wrong seconds with the clock on time come from presentation, not timing.

Each situation reports the median and the 90th percentile over its seeds, not
only an average.

## Running it

The everyday check is [`tests/test_playback_exam.py`](../tests/test_playback_exam.py).
It runs one session per situation in a small set and finishes in under a minute.

The full exam runs by hand:

```bash
python -m scripts.playback_exam --seeds tuning --out exam.json
python -m scripts.playback_exam --kinds seek_back --seeds 1:20 --matching text
python -m scripts.playback_exam --trace seek_back 5 --matching text
```

`--trace` prints every stretch where the plate was not right, with the clock
error beside it. The same seed always gives the same numbers.

Tune fixes on the `tuning` seeds (1–100). Run the `holdout` seeds (1001–1100)
only to confirm a finished fix, so the result is not fitted to the seeds it was
tuned on.

## What it cannot prove

- Real OCR on real video, real players, and real playback evidence. The
  stand-in observer is better than a real one: capture takes no time, and the
  real observer dates a pause from the first still capture.
- How often each situation happens to real viewers. A situation's score says
  what it costs when it happens.
- The embedding model's accuracy. The stand-in knows which picture rows a read
  came from and makes seeded mistakes.
- Real file pairs. Real translators may differ more than the invented ones.
- The display lag, which the exam sets to zero.
- Target-only sessions (Path 2) and Latin-script source languages, which the
  exam does not simulate yet.
