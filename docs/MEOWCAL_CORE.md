# Meowcal Core

Meowcal Core supplies Windows OCR, PP-OCRv6 and managed HY-MT inference through a
versioned process API. Canonical source and Windows ARM64/x64 runtime releases
live in [Meowcal-Sub](https://github.com/PeterShanxin/Meowcal-Sub/tree/main/core).
Sub 2 consumes a runtime artifact; it does not import Rust source or launch the
Sub 1 application. Change Core in that repository, not here. The
[Core README](https://github.com/PeterShanxin/Meowcal-Sub/blob/main/core/README.md#api-1)
owns the API 1 protocol; this document covers how Sub 2 uses it.

## Versions and capabilities

These are independent:

| Item | Where it is set | What it means |
| --- | --- | --- |
| App version | The app manifests (see the [developer guide](developer-guide.md#build-a-windows-distribution)) | The Sub 2 release |
| Core release version | `coreVersion` and `tag` in [`config/meowcal-core.lock.json`](../config/meowcal-core.lock.json) | The Core package every build of this checkout bundles |
| API major | `apiVersion` in the lock | The protocol generation; the handshake rejects another major |
| Capabilities | The Core handshake at run time | The optional features this Core process offers |

The lock decides which Core a build contains. The handshake decides what the
running Core can do. A Core upgrade does not enable a new capability by itself:
Sub 2 uses a capability only where its own code requests it, after the
handshake reports it. For example, PP-OCRv6 needs the `ocrPpOcrV6`
capability, which Core 0.2.2 offers; the published App v0.2.2 bundles Core
0.1.4 and has no PP-OCRv6 support.

## Ownership

Core owns the HY-MT manifest, artifact verification, installation/recovery, GPU
policy, managed inference process, and raw recognition. Sub 2 owns screen capture,
OCR preprocessing and pass selection, subtitle search/matching, BGE embeddings,
gap filling, prompts and output acceptance, the playback timeline, and UI.

OCR has its own Core process, separate from translation. A model request cannot
occupy the recognition transport. The raw OCR boundary returns recognized lines
and geometry. Sharing native recognition does not establish that one product's
preprocessing is better for the other's workload.

## Subtitle languages

At startup Sub 2 reads `languages {}` from the bundled Core after its handshake
advertises `languageCatalog`. It closes that process after the read and keeps
the language facts in memory until exit. This read needs no translation model.
If discovery fails, the studio opens with the saved pair and empty language
menus. Restoring Core and restarting the app reloads the catalog.

The studio offers each entry with `translation: true` as a target. A source
requires a shipping or admitted Windows, embedded or pack reader. Windows pack
discovery checks the reader's Windows tag. The elevated installer keeps its own
allowlist. Pack metadata alone does not enable an OCR source: the language's
`readers` must name the pack. A reader of an unknown `kind` is ignored.

Sub 2 resolves aliases without regard to case and keeps its `zh` and `zht`
codes for settings and provider searches. Loading a config does not write it.
Sub 2 uses Core's English or Chinese prompt name with its own subtitle
templates. Custom provider codes retain their configured OCR tag and use the
code itself as the prompt label when Core has no entry.

## OCR engine selection

`capture.ocr_engine` is `auto`, `windows`, or `ppOcrV6` (**Settings →
Translation → Subtitle recognition**). The OCR language follows the source language. The backend
resolves the engine when a session starts and records the requested and
resolved engine in the `ocr.engine.ready` event. A changed setting applies to
the next start.

| Setting | Session with a source file | Session without a source file |
| --- | --- | --- |
| Automatic | The first usable reader in the registry's order (below); otherwise Windows OCR with a compatible pack | Windows OCR with the exact or a compatible pack; otherwise the first usable reader in the registry's order |
| Windows OCR | Windows OCR with the exact or a compatible pack | Same |
| PP-OCRv6 | The embedded recognizer or an installed recognizer pack for a supported language; otherwise Windows OCR | Same |

- Automatic reads each language's `readers` from the Core catalog in order and
  uses the first one that works: an installed exact Windows language, the
  embedded PP-OCRv6 recognizer when Core offers `ocrPpOcrV6`, or a recognizer
  pack that is installed and needs `ocrRecognizerPacks`. Readers of any other
  kind are skipped.
- English, Chinese, Japanese, Spanish, French and German list the embedded
  reader first, but Automatic keeps trying an installed exact Windows reader
  before it. Registry order replaces that for a language only after the
  multilingual OCR gate admits the swap. Until then those six read as in
  earlier releases. Czech, Dutch, Filipino, Indonesian, Italian, Malay, Polish
  and Portuguese read with the embedded recognizer, and Kazakh, Mongolian,
  Russian, Tamil, Thai and Ukrainian with a recognizer pack.
- Core 0.3.3 and later list the admitted `korean` pack before Windows `ko-KR`. With a
  source file, Automatic tries the installed pack first. Without a source file
  it tries Windows first, even when a target file is present. Explicit
  PP-OCRv6 tries the pack in either mode. If the pack is missing or fails to
  start, an installed Windows reader can take over. For a missing pack,
  Check & Repair uses the configured language `ko-KR` to confirm the request
  and passes the pack ID `korean` to `ocrPackInstall`. An explicit Windows OCR
  choice only offers the Windows language capability.
- Compatible Windows packs are Simplified and Traditional Chinese for each other,
  and English (United Kingdom) for English (United States). The session records
  a warning that names the substitution.
- Sessions without a source file prefer Windows OCR because PP-OCRv6 reads more
  scene text, and no source track can reject it (see
  [OCR measurements](OCR_BENCHMARK.md)).
- A pack that is listed but not installed is skipped; a session never installs
  one. The session starts with the next reader and shows "The recognizer pack
  for {language} is not installed. Using Windows OCR." When no other reader can
  read the language, start stops with "The recognizer pack for {language} is
  not installed. Install it in Check & Repair." Check & Repair then offers the
  install, which calls `ocrPackInstall`. Core packs live in per-client
  partitions, so a pack that Meowcal Sub installed is not listed for Sub 2
  until this call. Core then links Sub 1's verified copy without a network
  request and downloads only when no local copy exists. A pack that fails to start gives
  "The recognizer pack for {language} could not start." with the same
  fallback. Sub 2 records the reason code, the language and the reader in the
  application log when a session starts, never subtitle text:
  `pack-not-installed:<id>`, `ppocr-unavailable`, `ppocr-unsupported-language`
  or `reader-start-failed`.
- When Core lacks `ocrPpOcrV6`, the session uses Windows OCR with the warning
  "PP-OCRv6 is unavailable. Using Windows OCR." When initialization fails, the
  warning is "PP-OCRv6 could not start. Using Windows OCR." An explicit PP-OCRv6
  setting with an unsupported language gives "PP-OCRv6 does not support this
  language. Using Windows OCR."
- When Windows OCR is the result and no usable pack is installed, start fails with
  a message that names the missing language pack.

The warnings above become the session warning when the session starts. The live
controls show it during the session, and it remains after the session stops until
a later search, preparation, subtitle save, start, or error replaces it. `ocr.engine.ready` records
the requested and resolved engine.

Packs are installed, imported, verified and removed by Core. Sub 2 does not send
`ocrPackInstall` or `ocrPackRemove`, so it never downloads a pack. At each
session start it reads `packs` from the `languages` reply of its own OCR Core
process and uses the packs marked `installed` in Sub 2's partition. Core
carries a pack forward when Sub 2's own partition moves to a new Core version.
It adopts a copy verified in a sibling partition, such as Meowcal Sub's, only
while it handles an install request for that pack, which Sub 2 does not make
today.

PP-OCRv6 reads the original image once with two threads. Sub 2 removes lines
shorter than 60% of the tallest detected line before matching.

Windows OCR compares the original image, an equalized image, and a neutral-white
text mask. The mask can recover rows hidden by scene texture only when it retains
at least 80% of the ordered letters from a whole-scene read with at least three
letters. This preserves colored or dim subtitles when white scenery produces
unrelated text. Sub 2 ranks the eligible reads by recognized letters. In a CJK
read, three or more different, separately spaced marks between letters count
against that read. Scene edges can produce that pattern along with extra false
letters. A spaced ellipsis or punctuation at the margin keeps its original
weight. Each pass waits at most one second. A timeout returns the best prior read
and terminates the owned OCR Core process; a new process handles later frames.
Recognition never queues behind model inference.

BGE retains its own model and process implementation and a separate runtime
directory. It must not execute files from a Core installation without a lifetime
lease. No BGE code uses Sub 1's cache as its primary runtime location.

BGE and Core pin the same llama.cpp archive. The Core executable embeds it, so
the BGE installer copies it from there into its own directory, checks the size
and SHA-256 in `engine/manifest.json`, and downloads only when the bytes are
missing or differ. The Windows package check fails when a new Core carries
another archive than the manifest names: change both pins together.

## Compatibility and coexistence

Sub 2 pins an exact Core version, API major, architecture, and artifact digest.
The process handshake verifies version and required capabilities before any
recognition, installation, or inference. Missing or incompatible runtimes are
reported explicitly. There is no automatic selection of a global latest Core.

Core's managed port is a preference, not its bound address. Translation stays
on the Core RPC channel; Sub 2 does not publish that preference as a live HTTP
endpoint. Readiness is cached only for the Core process generation that confirmed it.

Cancelling an active subtitle translation discards the answer while the client
drains its response within the original deadline, keeping the model loaded.
Transport failures terminate the owned Core process; the next translation
re-establishes readiness for the replacement process.

Core data defaults to
`%LOCALAPPDATA%/Meowcal/Core/<client>/<profile>/<version>/<architecture>`, and
Sub 2's client is `sub2`. The profile separates development from production.
Custom storage keeps the same partitions below its base. Each application owns
its processes and shutdown does not stop another application's engine.

An install imports a verified runtime archive or model from another partition of
the same profile and architecture as an NTFS hard link, including Sub 1's and
the unpartitioned layout Core 0.1.0 to 0.1.3 wrote, and copies only where the
volume cannot link. Once its engine is ready, Core removes Sub 2's other
versions except the newest complete one, kept for rollback, and replaces
matching models in the remaining partitions with links to its own.

Running engines retain shared installation leases; install/repair requires an
exclusive lease with a bounded wait. A busy installation reports that conflict
instead of replacing files in use, and reclaim skips partitions another process
holds. Upgrading Sub 1 cannot change Sub 2's pin or remove Sub 2's partition.
Rollback reinstates the prior application and pin; a version whose partition
was removed imports the model again as a link.

OCR uses `ocrRecognizeBgra`: a UTF-8 JSON header ending in a newline, followed
by exactly `payloadBytes` raw BGRA bytes without a trailing delimiter. Control
requests carry zero payload bytes. All JSON headers and responses are limited to
256 KiB; packed OCR frames are limited to 4096 pixels per dimension and 64 MiB.
The header carries dimensions, packed stride, and a 1–30000 ms timeout. Windows
requests carry `language` and omit `engine` and `maxThreads`. PP-OCRv6 requests
require the additive `ocrPpOcrV6` capability, set `engine: "ppOcrV6"` and
`maxThreads: 2`, and omit `language`; the client rejects a request that mixes
the two forms. A pack read adds `recognizer` with the pack id to those
PP-OCRv6 frames and to `ocrInitialize`, and sends it on every frame; the
client rejects `recognizer` on Windows requests and empty or non-string ids.
Before capture, `ocrInitialize` loads the PP-OCRv6 model with its
own cancellable budget, separate from the one-second frame deadline. The
response must name `ppOcrV6` and no resolved language. Process replacement
invalidates that initialization.
The client deadline includes writing the complete header and pixels. Cancellation,
a stalled write, or malformed framing terminates the owned OCR process before
a later request starts a replacement. The handshake requires the binary OCR
capability; incompatible runtimes cannot fall back to Base64.

Async OCR uses its existing event-loop deadline to abort the process and drain
the worker, avoiding a new timer thread for every recognition pass. This requires
the event loop to remain responsive; Core separately enforces its native OCR
deadline. Synchronous calls and translations retain an independent timer because
a cancelled translation may keep draining after its caller has left.

Language discovery is cached across captured frames. Initial discovery runs off
the event loop; explicit language-list refresh replaces the cache, and OCR
shutdown clears it. The launcher reuses prepared Core resources only when the
release lock and executable, metadata, and license hashes match the preparation
receipt. File timestamps do not determine whether Core needs downloading.

## Check and repair

The authenticated studio route `POST /api/engine/repair` calls Core's `checkRepair` with `allowDownload` false for the first pass. `requireTranslation` is set for a prepared session that needs translation or when the viewer requests translation setup. Core verifies its translation and acceleration files and reports each result independently. A follow-up download requires a separate click. Core reuses a healthy calibration and retests after replacing damaged acceleration files.

Sub 2 verifies the selected OCR path by recognizing a small generated blank image. An explicit language-pack action refreshes Windows recognition languages and repeats recognition. The independent BGE verifier checks the GGUF, executable and runtime DLLs against the shipped manifest. It can extract the runtime archive offline, from its cache or the bundled Core. A never-installed matcher stays optional. Repair runs while sync, session preparation and background subtitle translation are idle.

The studio supplies a new `operationId` to each repair or optional acceleration download. While the request is running, `GET /api/engine/repair/progress?operationId=…` reads the local setup job and returns its current worker message and completed findings. Unknown or finished operations return JSON `null`. Core model verification reports its own byte percentage, Automatic trials report the current trial, and the BGE verifier reports counted manifest files. The studio stops polling after the result and starts an explicit retry with a fresh ID.

When translation is verified and acceleration is uninstalled, the result reads the Automatic profile. An eligible `canDownload` result supplies the component size even after the one-time offer was skipped. An explicit click calls `configureAutomatic` with `action: "download"`, then reruns the offline check. A setup failure retains the other findings and permits a retry.

## HY-MT download progress

Settings renders Core's model percentage, saved size, and optional ETA from the
install progress message. During a stall, reconnection, source change, or
verification it displays the stage reported by Core. An older pinned Core
continues to show percentage only.

Core also reports the bytes it has just written or verified
(`CORE_INSTALL_BYTES: 16384`). The Core client consumes these reports; they
never reach the interface. Each one keeps the running request alive for another
330 seconds, which covers the engine start, sample translation and performance
check after the last byte. A slow download can therefore run past the request's
original limit (1,810 seconds for `install`, 3,800 seconds for `checkRepair`),
and stops when bytes stop arriving. Retry and stage messages do not extend a
request. Core keeps the partial model, so a retry continues it. Core itself
limits an acceleration download to 3,600 seconds.

During repair, the independent BGE installer reports its own transfer percentage and estimates remaining time from bytes received. It keeps an interrupted file as `<file>.part`, or `<file>.mirror.part` for the [mirror](developer-guide.md#download-mirror), and a later attempt continues it. The transfer has no overall limit; a connection that stays silent for 30 seconds is resumed.

## Automatic translation profile

Core advertises the optional `automaticProfile` capability. The studio reads it
with `automaticProfile` and uses `configureAutomatic` with `claim`, `skip`,
`download`, or `calibrate`. Core owns the profile, the saved calibration, and
the one-time offer for each component. A short-lived control process handles
status, claims, and skips so they can finish while the translation process is
answering a subtitle.

The download and recalibration actions run on the owned translation process after
prefill stops. The studio starts the prepared session after the opted-in operation
settles. If optional download fails while Start is pending, Sub 2 restores
the verified base engine before OCR starts. The live controls show the
warning, and the studio shows the full warning after Stop. The download
request allows up to 3,800
seconds for transfer and calibration. Recalibration without a download
keeps its 330-second client deadline. An intervening Stop cancels the pending
start while leaving the prepared subtitles available. Settings shares the model installer’s
progress display for acceleration downloads and performance checks. Core builds
without the capability bypass the offer and omit the settings controls.
When the translation process reports a CPU safety lock, Settings explains that
the app needs to be restarted before another calibration can run.

## Existing installations

Legacy roots are import candidates, not live dependencies. Core verifies a
candidate archive and model against its embedded manifest, copies them, verifies
the copies, and re-extracts the runtime. It never trusts an adjacent DLL merely
because the old executable has the right size or hash. It does not delete or
hard-link the old files. Missing or invalid artifacts use the normal Settings
install/repair flow.

Earlier Sub 2 installers deleted the runtime archive after installation. Those
installations can reuse the verified 1.13 GB model, but Settings Install must
download the missing runtime archive (about 13 MB on ARM64 or 34 MB on x64).
Readiness never starts a network download. Installations retaining both verified
artifacts can migrate offline.

Application configuration, subtitle files, matching state, and BGE data remain
owned by Sub 2. Importing an engine does not rewrite those files or change their
schemas.

## Verification

The [native Automatic acceptance record](AUTOMATIC_PROFILE_EVIDENCE.md)
includes the upgrade journeys and subtitle file matching on Windows ARM64.

The normal verifier includes consumer contract tests. Release acceptance also
requires running both consumers against the actual pinned Core binary, native
OCR with known images, real HY-MT inference, concurrent application use, interrupted
installation, and rollback. Windows ARM64 evidence does not prove x64 behavior;
hosted tests do not replace the real-device gate.
