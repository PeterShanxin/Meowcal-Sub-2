# Playback timing evidence

The subtitle timeline owns timing. Image motion and audio activity establish
playback activity, not subtitle identity. They cannot create an anchor or revive
one that expired, was contradicted, or belongs to a previous capture source.
The [playback exam](PLAYBACK_EXAM.md) scores the timeline against invented
sessions with known timing.

The capture adapter recognizes one visible desktop player client containing the
selected OCR rectangle. For other windows, including browsers, it obtains only
a geometrical image band above the selected rectangle. Both bands must belong
to the same unobscured root; desktop and lock backgrounds are rejected. The OCR
rectangle stays unchanged. Windows cannot attribute browser audio to a tab, so
it enters unattributed and has to earn weight (see
[browser evidence](#browser-evidence)).

Motion uses at most eight 96×48 grayscale thumbnails (36 KiB of pixel storage)
covering a one-second window plus the preceding sample when capture scheduling
slips. Comparisons with retained samples avoid aliasing periodic motion. Changes
must exceed six grayscale levels in three content patches spanning both rows and
three columns, on consecutive samples. Controls,
subtitle rows and cursor-sized changes do not establish motion. The one-second
comparison captures slower distributed motion than adjacent-frame differences.
The thresholds were checked against the authored FFplay reproduction and the
negative cursor/control/letterbox/cut/black-frame cases.

The subtitle strip and the live controls are not in the captured picture. When the
viewer shows them in recordings, `captured_windows` reports where they are, before
and after each capture, and the comparisons leave out what either thumbnail has
under them. A new line on the strip is then neither motion nor the end of a still
picture. A patch with less than a quarter of it in view does not count, and with too
few patches in view to show motion the picture is not called still either. The studio
that is opened during a session is a window like any other, and is not left out.

WASAPI reads session PID, stream state and peak levels, twice per second with a
250 ms caller deadline. Enumeration is bounded, COM references are worker-local
and released, and a timed-out reader cannot accumulate further workers. No
microphone, loopback recording, ASR, or retained audio buffer is used. Another
process's sound never establishes native-player attribution. No audio is recorded.

Actual selected-player audio energy above 0.001 supports playback even over a
static shot. Silence, mute, missing meters, device loss, or a stream simply
remaining active do not establish progression or pause by themselves. FFplay, for
example, can keep rendering zeros through its audio stream while paused. A
stream becoming stopped is also ambiguous. It never supplies a video pause
duration. Video motion can continue over silence or an inactive stream.

When a session starts on a paused caption, its first match places the strip at
that cue's start. Repeated reads hold that position while playback is uncertain.
This matters when the next translated line starts before the current source
cue ends. Observed progression releases the clock, and a new matching source
caption can independently correct the position.

## Browser evidence

Motion and sound each count toward playing. For a window that is not a
recognized desktop player, two more inputs settle what they leave open.

**The player's report.** Browsers publish one media session per app to Windows
(system media transport controls). The capture adapter reads its playing or
paused state twice per second, with a 250 ms caller deadline and no control
calls. A report counts only when the session belongs to the application that owns
the captured window and its whole media title stands as a separate part of that
window's caption. Another tab, another app, a private window (its title is
withheld), two matching sessions that disagree, or no answer all leave the
report unknown. Titles are compared in memory and never logged.

**Earned trust in sound.** Sound with no known owner earns weight while it runs
together with this picture's motion, up to full weight after five seconds. Changes
too small to prove progress, such as a moving mouth, count half. A picture that
stands still or goes dark under the sound spends that weight, which lasts at most
fifteen seconds; silent movement spends it too. Sound that outlasts a
confirmed pause belongs to something else and has no weight until it stops.

| Picture | Sound | Report | Result |
| --- | --- | --- | --- |
| Distributed motion | any | any | Playing |
| Still, dark or black | audible | playing | Playing |
| Dark or black, or small changes | silent | playing | Playing |
| Still | silent, though this video was heard before | playing | Two-second freeze policy |
| Still | silent, and this video was never heard | playing | Playing |
| No distributed motion | any | paused | Paused at once |
| No distributed motion | audible, with earned trust | unknown | Playing until the trust is spent |
| Still | audible, trust spent or never earned | unknown | Two-second freeze policy |
| Still | silent | unknown | Two-second freeze policy |
| Dark or black | silent | unknown | No evidence; the clock is dropped after its grace period |

When trust runs out, the pause is dated from the moment the picture stopped, so
music in another app costs up to fifteen seconds of wrong lines once, and the
clock then returns to the right position. When the sound ends instead, the pause
is dated from that moment.

A stalled browser video reports playing at rate zero, which counts as unknown.
Firefox can also keep reporting rate zero after a seek while the video plays; the
report then stays unknown until the next pause or rate change. A
page that publishes its own position hides the stall: Chrome and Edge then report
rate one. A frozen, silent picture therefore stays with the freeze policy when
the video had sound. These cases remain ambiguous:

- a still, silent scene of a video with sound, which looks like a stall;
- a stall in a muted video, or on a black picture, on a page that publishes its
  own position;
- a black, silent scene or a pause on black without a report, and a still scene of
  a muted video without one;
- a still picture that outlasts earned trust without a report;
- another tab whose media title equals a part of this window's caption.

## Fusion and pauses

Independent motion and confirmed OCR changes join sound/silence and repeated
text/stillness in a temporal playing-confidence index. A first confirmed cue is
not a text-change event. Strong evidence decays over one second, with separate
entry/exit thresholds. Still, unchanged text without attributable sound
withdraws progression evidence; changing overlays plus sound without earned trust
cannot certify browser progression. See [the measured calibration](PLAYING_CONFIDENCE_CALIBRATION.md).

Activity renews the existing clock's 90-second freshness lease, but does not
corroborate its subtitle-file identity. After five minutes of projected playback
without a fresh accepted subtitle match, the clock must reacquire from two strong
progressing cues. Confirmed stopped time does not spend this playback budget.
Conflicting matches still invalidate the clock through the existing miss/seek
rules. Capture failure, region changes and recognized-player changes invalidate
projection immediately. A late activity sample cannot resurrect an old anchor.

Without a report, a separate practical pause policy confirms two seconds of
reliable near-frozen video without distributed motion or trusted audible energy. It holds the existing source clock at the first unchanged sample
after progression stopped; the confirmation interval is not charged to playback.
The target scheduler keeps the cue or blank interval at that position. Naturally
static silent content can trigger the same heuristic. This accepted tradeoff is
not a calibrated pause probability or proof of media transport state.
Confirmation happens on an available sample after the two-second deadline. For
user-selected sparse intervals, reliable pending freeze samples extend the
uncertainty lease to the five-second supported sampling gap. The renderer keeps
the anchor while waiting; unreliable evidence withdraws this bounded lease.
Freeze support and freshness are separate. A confirmed stop requires continued
reliable still samples; non-still changes that cannot qualify as motion get the
existing three-second transition grace before invalidation. This includes muted
hard cuts, which must not leave a stop supported indefinitely. Qualified motion
still resumes through consecutive distributed changes.

Capture receipt renews the five-second freshness deadline for pending and
confirmed freezes. Capture start/onset remains the timing coordinate, so receipt
or OCR latency is not charged as media time. An explicitly in-flight capture that
started before expiry gets at most one second to deliver screenshot/audio across
the boundary. No delivery then invalidates the clock; a late start or result
cannot revive it. OCR processing never renews the capture receipt timestamp.

Two consecutive distributed image changes, attributable audible energy, or two
seconds of returning sound with earned trust resume the clock. A pause is never
dated before the last resume. Image resume credits the first qualifying change rather than the later
confirmation frame, so repeated pauses do not accumulate confirmation latency.
Unrelated sound and OCR changes neither postpone freeze confirmation nor release
a confirmed stop. Existing source
matches still correct a paused seek while keeping its new position frozen; normal
seeks and a constant video/source head offset continue to use existing reanchors.
Target-file scheduling and source/target mapping are unchanged.

Without a report, black or unreliable crops cannot establish a pause. Capture/source
loss, an unreported black frame during a confirmed stop or expired five-second capture freshness
invalidates it rather than charging an unobserved gap to paused time. The bounded
in-flight delivery margin above is the sole capture-boundary extension. Other
uncertain observations retain their three-second transition grace period before
projection is invalidated. On clock loss, the stale file plate and deduplication
cache are cleared; live OCR/fallback remains available until source evidence
reacquires timing. Target-only cues during unavailable captures cannot be timed
exactly. Do not report fallback as seamless target timing or full #70 acceptance.

Native controls in [OCR measurements](OCR_BENCHMARK.md#cue-continuity) covered
one 30-second freeze, resume, and forward and backward seeks on one ARM64
device. Native validation still needs long dialogue-free playback, muted moving
video, static content with audio, other-app sound, source changes and capture
loss. Unit/replay evidence does not replace those runs. Do not close #70 or #42
from the state-machine tests alone.
