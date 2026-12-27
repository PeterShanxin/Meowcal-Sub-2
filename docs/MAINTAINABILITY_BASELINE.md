# Maintainability Baseline

This document owns what the numbers in `config/maintainability-baseline.json`
mean. The machine-readable file is what `scripts/check_maintainability.py`
enforces; this is why each value is what it is.

Everything here was measured on the repository as it stood on **2026-09-06**,
before any threshold was chosen. Nothing below is aspirational.

Line counts are measured **after** the formatters were adopted, because that is
now how the repository writes a line. Adopting `cargo fmt` grew `main.rs` from
998 lines to 1,033 and `overlay_window.rs` from 465 to 467 without adding a
thing — counting from before would have spent the ratchet's whole budget on the
formatter.

## What was measured

| Area | Files | Lines |
| --- | ---: | ---: |
| Python (`src/meocosub2`, excluding the studio UI) | 47 | 12,090 |
| TypeScript and CSS (`overlay/ui/src`) | 20 | 7,232 |
| Hand-maintained browser sources (`overlay/static`) | 4 | 502 |
| Rust (`src-tauri/src`) | 3 | 1,620 |
| Scripts | 2 | 189 |

Tests are not counted or capped. A long test file is usually a thorough one, and
a limit on them rewards thin tests.

## File size ratchet

**400 lines** for a new production file. Fifteen existing files are above it and
carry their own measured ceiling instead. The ceiling for each is exactly its
line count on the measurement date, and the checker enforces the ratchet in both
directions:

- a file that grows past its ceiling fails;
- a file that falls **below** its ceiling also fails, naming the new number to
  record.

The second rule is what makes this a ratchet rather than a ceiling nobody ever
lowers. Ground gained has to be written down in the same change, or it is given
straight back.

A ceiling may be raised, but only in the change that needs it and only with the
reason in that change's commit message. The rule exists because the alternative
is worse: a file pinned at its ceiling either blocks a fix or gets split to
satisfy a number, and a module split for arithmetic is harder to maintain than
the long one it replaced. What the ratchet buys is that the raise is visible in
the diff and has to be argued for, not that it can never happen.

Recorded ceiling changes and their reasons:

| File | From | To | Why |
| --- | ---: | ---: | --- |
| `overlay/controller.py` | 2082 | 2091 | Keep what was prepared or started while an episode lookup ran. |
| `sync.py` | 1009 | 1013 | Match a caption again after a language change, because it can hold two lines of the file. |
| `overlay/controller.py` | 2081 | 2082 | List a file that a language change found only once. |
| `config.py` | 566 | 576 | Store whether the overlay is shown in recordings and streams. |
| `overlay/ui/src/app.tsx` | 1767 | 1771 | Tell the shell whether to show the overlay in recordings when a session starts. |
| `src-tauri/src/main.rs` | 977 | 953 | Move finding a running backend and waiting for a new one to `backend_probe.rs`. |
| `src-tauri/src/main.rs` | 975 | 977 | Take that setting with the start of a session. |
| `overlay/ui/src/components/variants/settings.tsx` | 1355 | 444 | Give each section its own file, and drop the controls for technical values. What is shared between them is in `settings-controls.tsx`. |
| `overlay/controller.py` | 2080 | 2081 | Prepare a session without waiting for the engine or for the comparison of target files, and end an early engine start when setup begins. The comparison is in `target_comparison.py` and the start in `translation_warmup.py`. |
| `subtitle_sources/aggregator.py` | 1481 | 1485 | Say which providers have too small a daily allowance for early downloads. |
| `opensubtitles/client.py` | 932 | 930 | Move the download allowance to `allowance.py`, so that downloads at the same time share one count. |
| `overlay/ui/src/app.tsx` | 1740 | 1767 | Give the search, selection and keyboard paths to the watch history. Its state is in `hooks/use-watch-history.ts`. |
| `overlay/ui/src/components/palette.tsx` | 1484 | 1480 | Move the poster to `work-poster.tsx` and list the watched titles from `watch-history.tsx`. |
| `overlay/controller.py` | 2081 | 2080 | Keep an episode without subtitles selectable, and record the title of a session that starts. |
| `src-tauri/src/main.rs` | 1001 | 975 | Move turning the studio window into the live controls and back to `live_controls/studio.rs`. |
| `overlay/controller.py` | 2123 | 2081 | Move the running session to `live_session.py` and title identity to `title_identity.py`, and change the target language of a running session. How that language is prepared is in `target_language.py`. |
| `sync.py` | 991 | 1009 | Swap a session's answers under its own lock, clock and matching index when the target language changes. |
| `overlay/ui/src/app.tsx` | 1733 | 1740 | Tell the shell when a session was stopped next to the video, and name the language on the live controls. |
| `src-tauri/src/main.rs` | 1051 | 1001 | Move changing the capture region to `capture_region.rs`. |
| `src-tauri/src/overlay_window.rs` | 334 | none | Move where the plate goes to `plate_placement.rs`. The file is under the limit for new files. |
| `config.py` | 557 | 566 | Keep where the viewer put the plate. Its checks are in `plate_position.py`. |
| `overlay/ui/src/app.tsx` | 1730 | 1733 | Hand that place to the shell and to the live controls. |
| `sync.py` | 984 | 991 | Report whether the subtitle file fits the video after each capture. The decision is in `match_status.py`. |
| `overlay/controller.py` | 2115 | 2123 | Publish that report with the session state. |
| `overlay/ui/src/app.tsx` | 1728 | 1730 | Hand it to the live controls. |
| `sync.py` | 979 | 984 | Give live screen translation one memory of the text standing in the capture area, and restart it when the area changes. |
| `sync.py` | 965 | 979 | Measure recognition and translation on each cue and sample only changed, nonempty overlay broadcasts. |
| `overlay/ui/src/components/variants/settings.tsx` | 1355 | 1358 | Place the session report in Debug, separate from per-capture tracing. |
| `overlay/controller.py` | 2111 | 2115 | Record the reader selected at session start and finish the report on Stop, cancellation or failure. |
| `overlay/controller.py` | 2107 | 2114 | Carry operation IDs through the shared setup guards for repair and optional acceleration. |
| `overlay/ui/src/app.tsx` | 1737 | 1745 | Keep one engine status request in flight and pause it during repair. |
| `overlay/controller.py` | 2169 | 2107 | Keep session ownership in the controller and move Windows OCR maintenance to its own module. |
| `overlay/ui/src/app.tsx` | 1802 | 1737 | Keep the repair result available across Settings and session errors; move the actionable source warning to its component. |
| `overlay/ui/src/components/palette.tsx` | 1610 | 1623 | Offer a direct component repair from a failed preparation or OCR start. |
| `overlay/ui/src/components/variants/settings.tsx` | 1347 | 1356 | Expose the repair section and share its result with the studio entry points. |
| `overlay/controller.py` | 2164 | 2169 | Guard the session owner through a cold restart and recheck the selected session before starting capture. The eviction policy stays in the engine module. |
| `overlay/controller.py` | 2179 | 2164 | Move session engine readiness to the live translation module. |
| `overlay/ui/src/app.tsx` | 1803 | 1802 | Render the failed-acceleration notice in the automatic translation component. |
| `main.rs` | 1181 | 1183 | Register the provider help command. |
| `app.tsx` | 1758 | 1766 | Route missing-credential notices to the subtitle source settings. |
| `overlay/controller.py` | 2139 | 2179 | guard live sessions and prepared-session ownership while changing the translation profile |
| `overlay/ui/src/app.tsx` | 1766 | 1803 | route both Start paths through the optional offer after capture selection and report failed acceleration setup |
| `overlay/ui/src/components/variants/settings.tsx` | 1330 | 1347 | place automatic translation controls beside the existing engine status |
| `settings.tsx` | 1314 | 1330 | Put provider account links next to their credential inputs. |
| `app.tsx` | 1747 | 1750 | distinguish a new work from catalog enrichment of the same prepared source and target files |
| `aggregator.py` | 1468 | 1481 | retain provider title aliases independently of movie identity, resolve missing IDs only from an unambiguous title/year identity, and preserve discovery of yearless ASSRT members |
| `sync.py` | 938 | 965 | route capture and overlay callbacks to the ordered OCR fallback only when no file track is present |
| `sync.py` | 941 | 983 | match changed rereads against the file, retain strong cue support, discard rejected-read caches, preserve the onset through a first failed read, and timestamp similar new cues from their own capture |
| `timeline.py` | 520 | 522 | Date a pause no earlier than the last resume, so one pause is never charged twice. |
| `timeline.py` | 455 | 524 | bound visible-cue support to its interval, settle it before motion resumes, preserve its onset, retain recent strong corroboration through brief ambiguity, distinguish initial lock from recovery, and withhold the old scene while confirming a seek |
| `timeline.py` | 399 | 407 | apply observed freeze/resume onset without accumulating confirmation delay, and retain a confirmed pause through source OCR reanchors |
| `timeline.py` | 407 | 418 | preserve a reliable pending freeze through supported sparse capture intervals with a five-second lease, withdrawing it on unavailable evidence and resetting it on reanchor |
| `timeline.py` | 418 | 455 | distinguish captured onset from frame receipt, bound an in-flight capture at the sampling deadline, and expire unsupported or stale confirmed pauses independently of subtitle identity |
| `sync.py` | 921 | 941 | mark capture start and forward one receipt timestamp through both image and OCR judgments without letting slow OCR renew capture freshness |
| `sync.py` | 917 | 921 | forward observed playback transition timestamps through the existing capture/session boundary |
| `sync.py` | 907 | 917 | combining confirmed OCR changes with captured progression evidence, reporting its score, and clearing stale plates and cue deduplication when a lost clock falls back to visible text |
| `matcher.py` | 405 | 492 | drawing the cues that genuinely run at once, and only those |
| `matcher.py` | 492 | 516 | flattening a cue the file wrapped, so a row on the plate means a second voice |
| `sync.py` | 614 | 634 | holding the plate behind the dialogue, and keeping stale answers off it |
| `engine/runtime.py` | 479 | 489 | stopping the engine a new one replaces, instead of dropping its handle |
| `overlay/controller.py` | 1664 | 1684 | opening the translator once however many reads ask at the same moment, and publishing a search catalog with the results it describes |
| `subtitle_sources/aggregator.py` | 1445 | 1446 | one import, for title-group ids that survive a provider answering out of order |
| `subtitle_sources/subdl.py` | 621 | 623 | asking SubDL for a whole season only when the title is a series, so movie lookups come back with subtitles |
| `engine/runtime.py` | 489 | 521 | running one throwaway completion, so the viewer's first subtitle does not pay the model's cold start |
| `overlay/controller.py` | 1684 | 1785 | starting the translation engine while preparing, reading the viewer's timing offset while the session runs, and weighing the target candidates against the source file |
| `config.py` | 502 | 535 | a timing offset the viewer sets, normalised on every way in |
| `sync.py` | 634 | 702 | the viewer's offset at the clock's single entry point, and the task that answers the cues the target file left unpaired |
| `overlay/ui/src/app.tsx` | 1494 | 1511 | handing the dock the offset, and the prep card a way to take a better-aligned target |
| `overlay/controller.py` | 1785 | 1809 | letting a session with a target file prepare when the translation engine is missing, and saying what that costs |
| `matcher.py` | 516 | 533 | keeping the rows of a cue that holds two speakers, which a dash opening every row is the file marking |
| `sync.py` | 702 | 720 | filling only where a target file left gaps, and following the candidate the session locks onto next |
| `overlay/ui/src/app.tsx` | 1511 | 1519 | queueing the timing presses, so two that overlap do not both send the same offset |
| `overlay/controller.py` | 1809 | 1812 | a warning that names the stale line the viewer will see rather than a blank plate |
| `sync.py` | 720 | 737 | remembering which files were filled all the way through, and bounding how long the renderer sleeps past a retime |
| `opensubtitles/client.py` | 877 | 885 | keeping the download allowance the provider reports on every download, instead of discarding it |
| `subtitle_sources/aggregator.py` | 1446 | 1458 | asking a provider what is left of its download allowance |
| `overlay/controller.py` | 1812 | 1840 | keeping back enough of a metered download allowance for the viewer to start a session with |
| `matcher.py` | 533 | 544 | telling the two rows of a Korean bilingual cue apart, which asks about script rather than about spacing |
| `overlay/controller.py` | 1840 | 1910 | reading a chosen source for the translation it carries, and preparing a session from it |
| `overlay/ui/src/app.tsx` | 1519 | 1566 | reading the chosen source at the target step, and holding what it found |
| `overlay/ui/src/components/palette.tsx` | 1478 | 1489 | the target step waiting on that read, and the row it can add |
| `overlay/controller.py` | 1906 | 1947 | reusing the source the target step fetched, and measuring candidates over what the file already answers |
| `overlay/controller.py` | 1947 | 2066 | answering the target file's gaps while the app is idle, before a session starts |
| `sync.py` | 742 | 760 | filling from the cue the video has reached, and wrapping to the ones behind |
| `matcher.py` | 544 | 553 | naming the position the video has reached, which `line_at` leaves blank between cues |
| `overlay/ui/src/app.tsx` | 1580 | 1581 | handing the prep card the count of gaps still to write |
| `overlay/ui/src/app.tsx` | 1566 | 1580 | keeping the target list unreachable by keyboard while that read is in flight |
| `sync.py` | 737 | 742 | judging a session by what has been answered rather than by whether a target file exists |
| `src-tauri/src/overlay_window.rs` | 467 | 469 | a dock wide enough for the timing control |
| `src-tauri/src/main.rs` | 964 | 1182 | let the selector switch displays, cancel on window close, keep the live dock on the capture display, and stop owned processes when closing or installing an update |
| `src-tauri/src/overlay_window.rs` | 469 | 464 | place the dock using the capture display anchor already used by the subtitle plate |
| `opensubtitles/client.py` | 885 | 932 | retry transient server failures and keep successful episode results when another feature lookup fails |
| `subtitle_sources/subdl.py` | 623 | 651 | search episodes with API season filters and inherit a season pack's number for unpacked files marked zero |

Later changes record these measured limits:

| File | From | To | Why |
| --- | ---: | ---: | --- |
| `overlay/ui/src/app.tsx` | 1731 | 1732 | synchronize the result cursor when a native result button receives keyboard focus |
| `overlay/ui/src/components/palette.tsx` | 1543 | 1592 | use native result buttons with selected/expanded states, preserve focus across tabs, keep unavailable rows non-activating, and return keyboard activation to search |
| `overlay/ui/src/styles/theme.css` | 705 | 719 | preserve result layout for native buttons and show keyboard focus outlines |
| `matcher.py` | 553 | 531 | share cue formatting with the target presentation owner |
| `overlay/controller.py` | 2066 | 2060 | retain target tracks and use their coverage for prefill |
| `sync.py` | 760 | 798 | resolve and schedule independent target cues while keeping source confirmation separate from plate changes |
| `sync.py` | 798 | 802 | distinguish unchanged OCR confirmation retries from failed candidate matches |
| `matcher.py` | 531 | 535 | allow a repeated phrase to match again after the capture region clears |
| `sync.py` | 802 | 824 | end cue holds during silence and clear expired playback without publishing stale translations |
| `matcher.py` | 535 | 550 | distinguish equally matching repeated phrases by their captured playback position |
| `sync.py` | 824 | 826 | pass the captured position to matching and clear direct-translation target cue memory |
| `overlay/ui/src/app.tsx` | 1581 | 1584 | pass the selected target language to the subtitle preview instead of displaying a fixed language |
| `sync.py` | 826 | 827 | require stable direct OCR reads before translation and break confirmation across empty frames |
  | `sync.py` | 827 | 909 | clear a prior cue as soon as an unanswered one begins, translate it once, ignore stale answers, release confirmed spans after their last cue, and pass frame motion evidence to the playback clock |
  | `sync.py` | 909 | 907 | keep player capture/audio ownership in the playback adapter and invalidate timing on capture failure |

| `overlay/controller.py` | 2060 | 2105 | own the guarded read/save boundary for prepared subtitle edits and reject stale starts; document IO and playback rebuilding live in the subtitle editor module |
| `overlay/controller.py` | 2105 | 2112 | report automatic playback checks from each preparation mode using the shared subtitle loader |
| `overlay/controller.py` | 2112 | 2138 | recheck engine readiness and session ownership before committing subtitle edits, persist the reset bias, and resume prefill only while the corrected session is idle |
| `overlay/ui/src/app.tsx` | 1584 | 1627 | a prepared session that stacks and scrolls in a small window, a title cursor that walks into an open card's seasons, and a first-launch screen that gives way to the palette it offers |
| `overlay/ui/src/app.tsx` | 1627 | 1630 | keep title-grid navigation from indexing title rows while moving through subtitle candidates |
| `overlay/ui/src/app.tsx` | 1630 | 1660 | look up an episode precisely when title search lacks either selected subtitle language |
| `overlay/ui/src/app.tsx` | 1660 | 1735 | queue exact lookup behind active title and season searches, keep the latest episode selection, and settle stale requests |
| `overlay/ui/src/app.tsx` | 1735 | 1728 | select each episode with one precise lookup instead of stopping when both subtitle languages already have a result |
| `overlay/ui/src/app.tsx` | 1728 | 1731 | mount the startup check for signed app updates |
| `overlay/ui/src/components/variants/settings.tsx` | 1229 | 1301 | show the installed app version and let viewers check and install a signed update |
| `overlay/controller.py` | 2138 | 2175 | keep late episode and season lookups from changing a newer search catalog |
| `overlay/controller.py` | 2175 | 2182 | report when source and target file clocks lack corroborating human subtitle anchors |
| `overlay/ui/src/components/palette.tsx` | 1489 | 1519 | language chips reachable by keyboard, a step button that wraps rather than leaving the window, and an empty search that says it found nothing |
| `overlay/ui/src/components/palette.tsx` | 1519 | 1525 | focus retries that leave alone a focus the viewer has already moved |
| `overlay/ui/src/components/palette.tsx` | 1525 | 1543 | send season and episode identity from an existing row and show its lookup progress |
| `overlay/ui/src/components/primitives.tsx` | 382 | 391 | top-bar details that a narrow window can drop |
| `overlay/ui/src/styles/theme.css` | 685 | 705 | the narrow-window rules for those, and a readable shortcut hint on the accent buttons |

The four largest are the ones worth naming, because they are where the work is:

| File | Lines | What it holds |
| --- | ---: | --- |
| `overlay/controller.py` | 2,182 | session lifecycle, search orchestration, config, engine startup |
| `overlay/ui/src/app.tsx` | 1,732 | the studio's whole screen state |
| `overlay/ui/src/components/palette.tsx` | 1,592 | the search palette |
| `subtitle_sources/aggregator.py` | 1,458 | provider-neutral search aggregation |

No module is to be split to satisfy a number. A cohesive exception is better
than fake decomposition; these are recorded because they are real, not because
they are scheduled.

Subtitle selection records these measured limits: `overlay/controller.py`
2182 → 2183 for the OCR source label; `overlay/ui/src/app.tsx` 1732 → 1747 for
explicit OCR selection, current language state and inspection resets;
`overlay/ui/src/components/palette.tsx` 1592 → 1598 for the OCR source choice and readable file variants;
`subtitle_sources/aggregator.py` 1458 → 1468 for unambiguous same-year movie
aliases; and `subtitle_sources/subdl.py` 651 → 649 after removing the unintended
hearing-impaired filter.

PP-OCRv6 integration records `config.py` 535 → 549 for the persisted recognizer
choice and validation; `overlay/controller.py` 2183 → 2201 for asynchronous
recognizer readiness, resolved session settings and startup guards; and
`overlay/ui/src/components/variants/settings.tsx` 1301 → 1328 for the
keyboard-accessible recognizer choice.

The interface localization records `src-tauri/src/main.rs` 1175 → 1184 for tray
labels in the saved language and the keys and language the splash and selector
show; `config.py` 549 → 567 for the persisted interface language;
`overlay/ui/src/app.tsx` 1746 → 1762 for following the saved language, relabelling
the tray and rebuilding mapped rows when the language changes;
`overlay/ui/src/components/palette.tsx` 1598 → 1613, `primitives.tsx` 391 → 394
and `variants/settings.tsx` 1328 → 1382 for translated copy and the language
control; and a ceiling of 404 for `components/subtitle-editor/workspace.tsx`,
which crossed the new-file limit by routing its labels and hints through the
catalog.

The shared preparation commit and typed catalog selections reduced
`overlay/controller.py` from 2,199 to 2,156 lines.

Source-track translation keeps file-generation state with its prepared pair and
uses the same live translator during setup and playback. This reduces the
controller from 2,156 to 2,144 lines and the capture loop from 983 to 950.

Reading and writing the settings file moved to `config_store.py`, which reduces
`config.py` from 567 lines to 557.

Drawing file lines in the look that the match status calls for raises `sync.py`
from 1,011 to 1,016 lines; `plate.py` owns the look.

Recognizer packs raise `overlay/controller.py` from 2,110 to 2,111 lines for
refreshing the installed pack list when a session starts.

Checking translation coverage directly reduces the controller ceiling from
2,141 lines to 2,139.

The shared language picker reduced the palette from 1,623 to 1,495 lines,
Settings from 1,356 to 1,355 and the studio app from 1,745 to 1,728. Using the
catalog when searching reduced the controller from 2,114 to 2,110 lines.

Moving the live controls to their own shell module reduced `main.rs` from 1,183
to 1,051 lines and `overlay_window.rs` from 443 to 334.

Moving backend startup and splash retry handling to `backend_boot.rs` reduced
`main.rs` from 953 to 904 lines.

## Lint budgets

| Tool | Budget | State |
| --- | ---: | --- |
| Ruff | 0 | clean |
| Clippy (`-D warnings`) | 0 | clean |
| Biome | 12 | debt, described below |

Ruff and Clippy are at zero and enforced at zero, so neither needs a budget so
much as a floor under it. Budgets ratchet the same way ceilings do: beating one
means lowering it in the same change.

Biome's 12 are pre-existing findings in the studio UI, deliberately not fixed
inside a formatting change:

| Rule | Count | Why it is held rather than fixed |
| --- | ---: | --- |
| `a11y/noStaticElementInteractions` | 1 | the Settings backdrop handles pointer dismissal |
| `correctness/useExhaustiveDependencies` | 3 | React hook dependency arrays; changing one blind risks a render loop |
| `suspicious/useIterableCallbackReturn` | 3 | `forEach` callbacks returning values |
| `complexity/noImportantStyles` | 3 | deliberate CSS overrides |
| `suspicious/noArrayIndexKey` | 1 | needs a stable identity to key on |
| `a11y/noAutofocus` | 1 | the palette focusing its own search field is the intent |

Sixteen findings of `a11y/useButtonType` were fixed rather than budgeted: the
studio has no forms today, so nothing submits by accident yet, but the HTML
default is `submit`, and the first form wrapped around any of those buttons
would turn it into one.

Native title, season, episode and subtitle result buttons removed six palette
interaction findings. Their keyboard model retains search-field arrows, adds
Tab/Enter/Space access, follows result arrows with actual focus, and returns
keyboard activation to the search field for the next selection step.

## Coverage

### Python — 79.87%, floored at 79%

5,843 statements, 1,176 uncovered, over `src/meocosub2`. The floor is the
measured figure rounded **down**, which matters: taking `pytest-cov`'s rounded
display of "80%" as the floor set it above the real number and failed the gate
on the first run. It is also honest about where the figure comes from — the
modules that drag it down are the ones that cannot be unit tested without a
machine.

| Module | Covered | Why |
| --- | ---: | --- |
| `engine/runtime.py` | 34% | spawns llama-server processes |
| `engine/install.py` | 34% | downloads and verifies gigabytes |
| `engine/orphans.py` | 40% | walks the real process table and terminates processes |
| `devtools/window_capture.py` | 31% | a developer tool that drives Win32 windows |

Their decision logic is covered where it was separable — `orphans()` is a pure
function over a process table for exactly this reason — and the rest is covered
by the manual Windows gate.

### Frontend — a named scope, not a percentage of everything

On pull requests, the x64 job also compares the proposed scope with its base commit. Modules still in the studio must stay covered, including detected renames. Removed files are reported by name. The local coverage check still works without Git history.

The named scope includes studio mapping, session authentication, subtitle editing
and UI state. Its floors remain 89% statements and lines, 78% branches and 71%
functions.

The scope is named in the baseline file rather than left implicit, because a
coverage percentage is meaningless without saying what it is a percentage *of*.
The checker enforces that the scope may **grow but never shrink**: dropping a
module raises the percentage without a line of new test code, which is the
cheapest way there is to make a coverage claim mean less than it says.

A repository-wide frontend floor would be about 3% and would say nothing. Every
module that gains tests joins the scope. The subtitle editor adds document IO,
diagnostics, timing transforms, history, and their shared error types to this scope.
The interface-language runtime (`src/i18n/index.ts`), the language name formatter (`src/i18n/language-names.ts`) and the translation coverage
gate (`src/i18n/coverage.ts`) also belong to it.

## Proving the gates can fail

`tests/test_maintainability.py` feeds each rule a baseline it must refuse — a
new file over the limit, a legacy file that grew, a legacy file that shrank, a
ceiling for a deleted file, a budget exceeded, a budget beaten, coverage under a
floor, and a scope with a module dropped from it. It also asserts that the
repository's real baseline passes, so no rule can be satisfied by being broken.
