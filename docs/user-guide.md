# User guide

[简体中文](user-guide.zh-CN.md)

Meowcal Sub 2 reads subtitles visible in a selected screen region and shows
the target language in an always-on-top subtitle strip. A source subtitle file
helps it follow playback; a target file supplies human translations and their
own presentation timings. When a cue has no human translation, the local
translation engine can fill it. Without a matching source, OCR reads can be
translated directly.

This guide covers v0.4.3. See the [release notes](releases/v0.4.3.md) for downloads and upgrade instructions.

## Install and first launch

Install from the [Microsoft Store](https://apps.microsoft.com/detail/9NH782JNLWJP)
on Windows 11 or Windows 10 22H2. The Store
selects the matching architecture and manages app updates.

Alternatively, get the Windows package matching your architecture from
[GitHub Releases](https://github.com/PeterShanxin/Meowcal-Sub-2/releases/latest). Choose `arm64`
for Windows on ARM, or `x64` for Intel/AMD Windows. Windows **Settings → System →
About → System type** identifies your architecture.

Run `meowcal-sub-2-v*-windows-{arm64,x64}-setup.exe` for a per-user
installation. Alternatively, extract the complete
`meowcal-sub-2-v*-windows-{arm64,x64}-portable.zip` and open
**Meowcal Sub 2.exe** inside the extracted folder. Keep the `backend` and `core`
folders beside the executable. All editions include Python and the Core
executable; translation models are installed separately through Settings.

All editions check at most once a day when you open the app. To check
again, go to **Settings → Updates → Check for updates**. The Store edition
checks Microsoft Store and opens its listing for available updates. Signed
GitHub installer releases offer **Install update** in the app. A progress
bar replaces the buttons during the download. If the download stops, choose **Install update** again
without closing the app to continue it. Portable copies
open the GitHub release page when a newer ZIP for your PC is available.
Download and extract that ZIP yourself; the app does not replace any files. GitHub releases v0.1.0 and v0.2.0 need a one-time
manual update to v0.2.1 or later.

For GitHub downloads, each architecture has a `meowcal-sub-2-v*-windows-{arm64,x64}-SHA256SUMS.txt`
file; the release also provides an aggregate checksum list. To check a downloaded
package in PowerShell, compare its result with the matching entry:

```powershell
Get-FileHash .\meowcal-sub-2-v*-windows-arm64-portable.zip -Algorithm SHA256
```

Source-checkout setup is in the [developer guide](developer-guide.md).

The desktop app needs Windows 11 or Windows 10 22H2, and Microsoft WebView2. Windows OCR needs the Windows language
pack for the language on screen. To add one, add the language in Windows
**Settings → Time & language → Language & region**; Windows may ask for
administrator permission or a restart. Restart Meowcal Sub 2 after the pack is
installed.

### Interface language

The interface is in English or Simplified Chinese. By default it follows the
Windows display language: a Chinese display language shows Simplified Chinese,
and any other language shows English. To choose, open **Settings → General →
Interface language** and select **System**, **English**, or **简体中文**. The
change applies immediately and is kept after a restart. With **System**, the tray
menu shows English until the studio window has loaded.

Subtitles, titles, and file names are never translated. A provider or system
error that the app does not recognize is shown in its original wording.

### Subtitle sources

To search for subtitle files, open **Settings → Subtitle sources** and turn on at least one source:

| Source | Credential |
| --- | --- |
| OpenSubtitles | **API key** |
| SubDL | **API key** |
| ASSRT | **Token** |

Use **Get API key** (or **Get token** for ASSRT) beside the field to open the provider’s account page. Paste your own credential, enable that source, and save. You do not need to configure all three.

Each source has an **Enabled**/**Disabled** switch. A source that is enabled but
has no credential is skipped, and the search screen shows a notice such as
"OpenSubtitles key missing". Disable sources you do not use. Coverage, service
access, and download allowances depend on the provider. OpenSubtitles limits
downloads per day; the app does not spend the last two remaining downloads on
comparing alternative target files.

**Combine the same title across languages** with a **TMDb API key** lists a title once
when the sources name it differently. TMDb is not a subtitle source.

### Languages

The two language buttons beside the search field show the source and target
codes, for example `ZH → EN`. The source language is the one in the subtitles
visible in the player; the target language is the one you want to read. Chinese
has two choices: **Simplified Chinese** (`zh`) and **Traditional Chinese**
(`zht`). Choosing the language already used on the other side
swaps the pair if the new source has a subtitle reader. Changing a language
clears the current selection and runs the last search again. Titles and episodes
you looked up in the last 30 minutes open from those results without another
online search. Older results show at once while the app looks for new ones, and
a subtitle file you chose in the last 30 days needs no second download.

The OCR language follows the source language. With **Simplified Chinese** chosen
and a Traditional Chinese subtitle file, the screen is read as Traditional
Chinese for that session.

#### Translation targets (unreleased)

Local translation offers 36 targets. Mongolian and Kazakh are held back until the model answers them in Cyrillic. Quality varies by language pair.

Arabic, Bengali, Burmese, Cantonese, Chinese (Simplified), Chinese (Traditional), Czech, Dutch, English, Filipino, French, German, Gujarati, Hebrew, Hindi, Indonesian, Italian, Japanese, Kazakh, Khmer, Korean, Malay, Marathi, Mongolian, Persian, Polish, Portuguese, Russian, Spanish, Tamil, Telugu, Thai, Tibetan, Turkish, Ukrainian, Urdu, Uyghur, Vietnamese.

In either language menu, search by name or code. The source menu offers the languages
Core can read: English, Simplified and Traditional Chinese, Japanese, Korean,
Spanish, French, German, Czech, Dutch, Filipino, Indonesian, Italian, Malay,
Polish, Portuguese, Kazakh, Mongolian, Russian, Tamil, Thai and Ukrainian.
Choosing a source selects its reader. A translation target needs no OCR pack.
For a custom subtitle-provider code, open **Settings → Translation**, open a language
menu, enter the code and choose **Use custom code**. For a custom source, also enter its
language tag, such as `en-US`, under **On-screen text language**. If Core is unavailable when
the app starts, the studio keeps your saved pair. Restore the bundled Core and
restart the app to reload the choices.

### Check & Repair (unreleased)

Open **Settings → Check & Repair**, then select **Check & Repair**. A translation or OCR setup error in the studio also has a **Check & Repair** button that starts the check immediately.

During the check, the current stage and elapsed time stay visible. Model verification reports bytes checked as a percentage. Subtitle matching counts verified files. Performance tests show the current trial, and downloads show an estimate when available. Completed component results appear while the remaining checks continue.

The results cover local translation, translation acceleration, subtitle recognition, and subtitle matching. The first pass verifies files and uses available local copies. Choose **Download and repair** for files that still need a download, or **Install … OCR pack** for the indicated Windows language. Windows may ask for administrator approval. A failed component has its own result, so you can see which others are ready. After reconnecting, use **Check again** or **Retry download**.

On supported devices, **Download acceleration** appears beside the optional translation acceleration result, even if you skipped the earlier offer. Its size is shown before you choose. Downloading runs the device performance test and then verifies the installed files. If it fails, retry from the same result.

Translation can remain optional for human subtitle tracks. Choose **Set up local translation** to add it. The check leaves an unused subtitle matching model uninstalled and reuses valid acceleration calibration.

[See the native installation and recovery workflow](evidence/2026-12-check-repair/README.md).

### Local translation

Open **Settings → Translation** and choose **Download engine**. This downloads
about 1.1 GB of model data plus the runtime. If the download fails, choose
**Retry download**. Meowcal Core verifies and stores the translation engine
separately from the app. In the GitHub edition, matching verified artifacts from an earlier Meowcal
installation can be imported. Sub 1 is not required.

The model download shows the downloaded size, the percentage, and the
approximate time remaining once enough data has arrived. The status shows
waiting, reconnecting, a backup source, or verification as those stages happen.
On a slow connection, the download continues as long as data arrives. If no more
data arrives, setup stops; **Retry download** continues from the saved part.

When Core supports automatic calibration and a compatible acceleration component
is available, the studio can offer the download as you start a prepared session,
after you select the capture region.
The offer appears once for each component. **Download and start** downloads the
component, measures translation performance, and starts the prepared session.
**Skip and start** starts with the current setup. After stopping sync, open
**Settings → Check & Repair**, run the check, and choose **Download acceleration**
in the results. You can also recalibrate under **Settings → Translation → Translation acceleration**. If Settings reports a CPU safety lock, restart Sub 2
before recalibrating.

Without the translation engine, these sessions work:

- a source file with a target file;
- a source file that carries its own translation.

The studio then shows the notice "Local translation is not installed. Human
subtitles remain available after a match, but untranslated gaps cannot be
filled." These choices need the engine: **Local translation**, **OCR fallback only**, and
**Use on-screen OCR**.

On main, **Local translation** lets you start watching as soon as the session
is ready. With a monolingual source, the app translates the current line first
and works on other lines in the background. When every line is ready, playback
uses their saved times automatically, even if you have paused or skipped
ahead. Stopping and restarting the same prepared session keeps its answers.

## Watch with subtitles

1. Start your video in its player and open Meowcal Sub 2.
2. Search for the title. Choose the movie, or the series, season, and episode.
   Choosing an episode runs one exact search for that episode, which can add
   subtitle versions; the results from the title search stay available.
3. Open **Select source subtitle**, then **Select target subtitle**. Choose
   according to the [available files](#choose-by-available-files). The source
   language must match the subtitles visible in the player, even if the audio
   is in another language. A Simplified Chinese file also follows Traditional
   Chinese subtitles, and the other way round.
4. Wait while the studio shows **Preparing**. When **Session ready** appears,
   check the **Source**, **Target**, **Lines**, and **Coverage** rows. A different
   release can use different timings. Open **Subtitles checked automatically** to
   see what preparation changed.
5. Choose **Start OCR and sync** (or press Ctrl+Enter). The capture selector
   opens on the screen. Drag a box around the player's subtitle area and choose
   **Confirm**. Choose **Switch display** if the player is on another screen, or
   **Cancel** to return without starting.
6. The studio becomes the subtitle strip. For a few seconds the live controls show
   beside it, with a frame around the capture region. Use your player to
   play, pause, or seek. The app uses visible captions to check the position when
   following a file. With no files, the next readable cue triggers translation.
7. When finished, move the pointer over the strip and choose **Stop sync**. The prepared session stays
   available to start again.

Each start asks for the capture region. Include the complete visible subtitle
lines and exclude player controls and other text. Keep the Meowcal strip and its
controls outside the region so OCR does not read the app's own translation.

### Continue a title you watched (unreleased)

The start screen lists the titles you watched under **Recently watched**, newest
first, with the last episode of each.

- **Next episode** finds that episode and opens its source subtitles. The button
  crosses into the next season. A film, or the last listed episode, has none.
- Choosing the title itself prepares the same episode with the same subtitle
  files. If a file is no longer offered, choose another one.
- After **Stop sync**, **Next episode** is also beside **Start OCR and sync**.
- When an episode has no subtitle files, choose **Use on-screen OCR**.
- **Recently watched** above the search results brings the list back.
- **×** removes a title. The list holds the last 30 titles and stays on this PC.

A title is added when a session starts. A session without a chosen title is not
added.

Closing the studio window stops the session and exits the app. The tray's
**Exit** action does the same.

For keyboard selection, use arrows and Enter from the search field, or Tab to
a title, season, episode or subtitle result and press Enter or Space. Arrows
move focus between result buttons. Expanded and selected results expose their
state to assistive technology, and activating a result returns focus to search
for the next step. Arrow keys outside the palette keep their usual behavior.

### Choosing subtitle files

On main, changing your subtitle choice during preparation keeps the newer choice.
Checking a source and preparing it share the same download for that search.

- **Release.** Prefer a file named for the same release as your video (for
  example the same streaming source or disc). Files for a different cut can
  drift or skip.
- **Language tags.** A file's row shows its language and format. A package that
  contains several files lists each file separately. A file marked with two
  languages, for example Chinese and English, is bilingual and appears in both
  lists. A file without a language tag in a mixed package can appear in both
  lists; open its name to check.
- **Bilingual sources.** When the chosen source carries a translation, the Target
  list puts **Translation inside the source file** first. It has exact timing and
  needs no download. The app skips credit lines from the file's makers, such as staff names and
  website addresses.
- **Better targets.** A moment after preparation, the card can suggest another
  target file that answers more lines. Choose **Use it** to prepare with that file.
- **Target timing is unverified.** This note means that no shared human
  subtitle text confirmed that the source and target files use the same clock.
  Watch the first minutes and correct the target file in the editor if needed.

### Choose by available files

These choices appear after you select a movie or an episode.

| Path | Source file | Target file | What to choose | What appears during playback |
| --- | --- | --- | --- | --- |
| Path 1 · Dual-track playback | Yes | Yes | Choose both files, preferably for the same cut. | After the screen text matches the source, the strip follows the target file's start and end times. One source line can span two successive target cues with a blank interval between them. |
| Path 2 · Target-track playback | No | Yes | Choose **Use on-screen OCR**, then the target file. | The strip translates what you see while it looks for your place. Once several different lines agree on where you are, it plays the target file from that point. For example, the next line can appear even if the screen reader misses it. After a jump it checks the new scene and shows live answers until it finds your place again. |
| Path 3 · Source-track translation | Yes | No | For a bilingual source, choose **Translation inside the source file**. For a monolingual source, choose **Local translation**. | Carried translations use source timings. You can watch immediately with live translations while the app translates the remaining lines. The finished target follows Path 1 from your current position. |
| Path 4 · Live screen translation | No | No | Choose **Use on-screen OCR**, then **OCR fallback only**. | The local engine translates readable text in the selected region. On main, confirmed captions appear in order, with time to read late translations. A large backlog skips old captions to catch up. After a seek, the strip needs text from the new scene. Between Chinese and English, a name that the app recognizes keeps one translation until you stop. The first lines with a name can differ, and a name that appears only once is translated on its own. |

Both modes without a source file need the local translation engine. Signs and
title cards inside the region can also be translated. With no files at all, a watermark that
stays beside the captions is translated for the first few lines and then left out. If no subtitle source is
configured or a search returns no title, choose **Translate on-screen subtitles**
in the search panel, then **Start OCR and sync**.

### Empty results and source failures

| What you see | Meaning | What to do |
| --- | --- | --- |
| `No titles found for "…"` | The search finished, and the enabled sources returned nothing | Try another spelling, the original title, or the other language. An empty answer does not prove that no subtitle exists. |
| `No results — the search did not finish` with a notice | Every source that ran failed | Read the notice. It names each source's error. |
| "Every subtitle source is switched off. Turn one on in Settings." | No source is enabled | Enable a source in **Settings → Subtitle sources**. |
| A notice such as "SubDL key missing" or "ASSRT is disabled, so Chinese subtitle coverage may be thin." | A source was skipped | Add the credential or enable the source if you need it. |
| Results with a notice | Some sources failed and others answered | Results from the working sources are usable. |
| `No subtitles for this episode` | The open Source or Target list has no file for this episode | Choose another episode, check the language pair, or use the fallback choices in the list. |

## Subtitle recognition

**Settings → Translation → Subtitle recognition** has three choices. The choice applies
when a session starts.

- **Automatic** uses Windows OCR for English, Chinese, Japanese, Spanish,
  French, and German when the exact Windows language pack is installed.
  Otherwise, it uses PP-OCRv6. The other languages use the first reader Core
  lists for them that is available: PP-OCRv6 for Czech, Dutch, Filipino,
  Indonesian, Italian, Malay, Polish, and Portuguese, or a recognizer pack for
  Kazakh, Mongolian, Russian, Tamil, Thai, and Ukrainian. For Korean, the next
  release tries the installed Korean recognizer pack first when you have a
  source subtitle file. Without a source file, Automatic prefers Windows OCR
  even if you have a target file. It also accepts a compatible Windows pack,
  such as Simplified Chinese for Traditional Chinese text, because PP-OCRv6
  reads more scene text.
- **Lighter (Windows OCR)** always uses Windows OCR and its language packs.
- **More accurate (PP-OCRv6)** uses PP-OCRv6 or an installed recognizer pack for the languages
  above. In the next release it tries the Korean pack even without a source file.
  If the pack is missing or fails to start, it tries Windows OCR.

PP-OCRv6 is included in Core and needs no Windows language pack. In the
recorded tests it read text more accurately than Windows OCR, but it did not
display more cues, and each frame took longer and used more CPU (see
[OCR measurements](OCR_BENCHMARK.md)).

A recognizer pack is a small download of a few megabytes. When the pack for
your source language is missing, the session uses Windows OCR if it can read
the language and otherwise stops with a message that says to install the pack.
Open **Settings → Check & Repair**, choose **Check & Repair**, then choose the
install button on the Subtitle recognition row. If Meowcal Sub already installed
the pack on this PC, Meowcal Sub 2 reuses that copy without downloading.
Otherwise it downloads the pack. A session never installs a pack by itself.

When PP-OCRv6 or the pack is not available in Core, cannot start, or does not
support the language, the session uses Windows OCR and shows a warning that
says so. A
substituted Windows language pack also gives a warning. The event log records
which engine was used (`ocr.engine.ready`), and the application log records why
a preferred reader was skipped. When Windows OCR has no usable
language pack either, start stops with a message that names the missing pack.

## Repair a subtitle before sync

At **Session ready**, choose **Edit subtitles**. The workspace opens the prepared
source and target files, including source candidates in automatic selection mode.
Stop a running session before editing.

- Select a track, then a subtitle. Edit its text or start/end time and choose
  **Keep edit**. Times use whole milliseconds: 1000 ms is one second.
- **Shift all subtitles** fixes a constant delay. A negative shift makes the file
  earlier; a positive shift makes it later.
- **Match two points** fixes gradual drift. Enter the subtitle and video times
  for one early and one late cue. Both pairs must advance in time.
- Choose **Preview timing**, inspect the before/after columns, then **Apply timing**.
  Paging and subtitle-number jumps also work during preview. Each track retains
  its own timing fields and up to 50 undo steps while the workspace is open.
- **Import replacement** loads a local UTF-8 SRT or WebVTT into the selected track.
  **Export copy** downloads the current corrected file without changing the session.
- **Save & use** saves changed tracks as new files and rebuilds the prepared session.
  The playback offset returns to 0 ms; start sync to use the corrected tracks.

Errors such as empty bodies, invalid intervals or text that cannot be encoded
safely block saving. Overlaps, duplicates and out-of-order cues are warnings,
because some are intentional. Unsupported WebVTT structures, including STYLE
and REGION blocks, are rejected instead of discarded. Supported notes, cue
identifiers, settings and text are preserved; output uses LF line endings and
consecutive SRT numbering. Files must be UTF-8 and at most 4 MiB.

If saving fails, the new copies are removed and the previous prepared session
stays unchanged. Correct the reported problem and save again. Original files stay
untouched. Corrected session copies live under
`%APPDATA%\meowcal-sub-2\subtitles\corrected` in the GitHub edition, or under `meowcal-sub-2\subtitles\corrected` in the Store data directory described below. Export a copy to keep it somewhere
else or import it into another session.

## Adjust while watching

While a session runs, only the subtitle strip stays on screen. Move the pointer
to the capture region or over the strip to open the live controls. They close a
moment after the pointer moves away. You can also choose **Open App** in the tray
menu, or switch to Meowcal Sub 2 with Alt+Tab. The controls then stay open until
you go back to the player, and Tab and Enter work in them.

While the controls are open, a frame shows around the region. You can drag both the
region and the strip:

- Drag the **frame around the region** to move it. Its corners and the thicker
  marks in the middle of each side resize it. Clicks inside the frame still go to
  the player.
- Drag the **strip** to where you want to read it. It cannot cover the region. The
  app remembers the place for later sessions and other screens. To put the strip
  back beside the region, choose **Style** and then **Reset position**, or double-click the strip.

Both stay on the screen they are on. To change screens, use **Region**.

The strip, the live controls and the frame do not appear in screenshots, screen
recordings and streams, wherever you put them. To show the strip and the controls
there, turn on **Settings → Subtitle style → Show overlay in recordings and streams**.
The frame stays out.

While **Matched** applies, lines are upright. Before that, lines are in italics and
slightly dimmer: the local model translated them, or the app is not yet sure that
the line it found belongs to this video.

When you use a subtitle file, the live controls show how the match is going. When
that changes while they are closed, a short status beside the strip says so, then
goes away:

- **Matching subtitles**: the app is looking for its place in the file.
- **Matched**, with the title and episode: a longer line on screen, or two different
  short ones, agree with the file.
- **No match yet, AI translating**: several lines in a row were not in the file, so
  the app translates what is on screen. It keeps looking and tells you when it matches.

A session without a subtitle file shows **AI translating**.

The live controls are:

- **Region** draws a new capture box without ending the session. Use it after you
  change monitors. For a small correction, drag the frame instead.
- **Style** opens a panel with the text size, text color, background and opacity of
  the strip. The strip shows each change at once, with a sample line when it is
  empty. A strip you moved also has **Reset position** here. **More settings** opens
  the app's Settings; the session keeps running. **Settings → Subtitle style** has the
  same choices with a preview, and **Restore default style**.
- **The language name** changes what the subtitles are translated into. The app
  looks for a subtitle file in that language for the same title, and lets AI
  translate if there is none. The old language stays until the new one is ready.
  The app keeps its place in the source subtitles. A session without a source
  subtitle file starts matching again in the new language. To change the source
  language, stop sync and choose it in the app.
- **+** shows subtitles earlier and **−** shows them later. Use small steps and
  watch the next few cues. The timing control cannot repair a file from a
  different cut of the video.
- **Stop sync** ends the session. The app stays in the taskbar, so nothing covers the
  video.

A panel closes when you click the player, press Esc or select its button again.

**Unreleased — idle model release.** After you stop sync, the translation model stays ready for a quick restart. Five minutes without translation activity releases its inference resources. Active background translation can finish first. The next session loads the model from your saved downloads and Automatic calibration.

When the session has a warning, for example an OCR engine fallback, the live
controls open by themselves for a few seconds and show it. After that, they have
a **!** button. The button replaces the controls with the warning text; select it
again to return to the controls. After **Stop sync**, the warning stays on the prepared-session screen
until a later search, preparation, subtitle save, start, or error replaces it.

When following a file, the app uses picture changes, sound, and the playing or
paused state that your browser reports to Windows to tell whether playback
continues. Subtitles therefore keep time through a still picture with sound or a
black scene, and stop when you pause. A pause holds the current subtitle or blank
interval. A private or InPrivate window hides the video's name, so the app has
only picture and sound there: music from another app can keep subtitles moving
for up to 15 seconds after the first pause, and then they return to the right line. After a seek, the app may need
two different cues in sequence to confirm the new position. If it loses the
position, it clears the old line. With the local engine installed, live OCR
translations can appear while the app finds its place again.

Some films put a caption at the top of the picture. If you selected the bottom
row, Sub 2 may read nothing there. Once it knows your place in a timed file,
it can still show the next English line while the picture keeps moving. In Edge,
sound can help confirm visible movement. Sound from another tab alone cannot
keep the subtitles running. With no subtitle files, live translation needs
readable text inside the selected area.

## Stored data and connections

In the GitHub edition, configuration lives at `%APPDATA%\meowcal-sub-2\config.toml`.
[config.example.toml](../config.example.toml) shows the configuration format;
Settings is the usual way to edit it. Changing the studio port requires a restart.
The file also holds technical values that Settings does not list, such as the capture
interval, the matching values and the time limit for one translated line. A value you
changed stays in use. **Settings → Translation** then says that technical values you
changed are still in use, and **Restore defaults** puts the defaults back.
The app keeps a backup, `config.bak.toml`, in the same folder and restores it if
the settings file is damaged. To reset the app, close it and delete `config.toml`.
Both files, and `config.corrupt.toml` if it exists, can hold your provider
credentials.
Downloaded subtitles are cached under `%USERPROFILE%\.cache\meowcal-sub-2`.

The Store edition keeps separate settings, credentials, subtitle cache, models
and WebView data under
`%LOCALAPPDATA%\Packages\ShanxinLi.MeowcalSub2_hs4jcn39rmtjt\LocalState`.
Enter provider credentials again when switching from the GitHub edition. The
Store edition uses port 8766 by default; the GitHub edition uses 8765.

OCR and local translation inference run on the machine. Enabled subtitle
providers receive searches and download requests. Optional TMDb lookups, studio
fonts from Google Fonts, and runtime/model installation also use the network.

## Logs and diagnostics

Logs are in `%APPDATA%\meowcal-sub-2\logs` in the GitHub edition, or `meowcal-sub-2\logs` inside the Store data directory:

- `meowcal-sub-2.log` records the app at INFO level. A new file starts each day,
  and seven previous files are kept.
- `meowcal-sub-2.events.jsonl` records app events, one per line. At 5 MiB it is
  renamed to `meowcal-sub-2.events.jsonl.1`, which replaces the previous one.

A separate session report records Windows and app versions, the language pair,
the readers and translation hardware used, error counts and timings. It contains
no subtitle text, translations, screenshots, titles, paths or device identifiers.
Reports stay on this device for seven days. If the app is closed when one expires,
it removes the file the next time it starts.

The event log removes credential-like values and URL query values, but both logs
can contain titles, search queries, file names, and error text. Detailed OCR and
subtitle traces, which contain recognized text and subtitle lines, are written
only when a developer runs the backend in verbose mode.

**Settings → Diagnostics → Developer options → Send per-capture OCR diagnostics, including recognized
text, to developer tools** sends timing and match data for each capture over the
studio connection. The studio does not display it, and it does not add detail
to the log files.

Do not share raw logs, provider credentials, the token-bearing studio URL, or
screenshots of private viewing content.

## Uninstall

Uninstall the Store edition from Windows **Settings → Apps**. Windows removes
its local package data. Export any corrected subtitles you want to keep first.

Uninstall the GitHub installed app from Windows **Settings → Apps**. Check **Delete
the application data** to also remove the folders below. Earlier versions kept
the translation engine in `%LOCALAPPDATA%\Meowcal\Core\production`, which
Meowcal Sub shares; the uninstaller removes it only when Meowcal Sub has never
run on the machine.

The portable package has no uninstaller. Close the app, delete the extracted
folder, then delete these folders:

| Folder | Contents |
| --- | --- |
| `%APPDATA%\meowcal-sub-2` | Configuration, watched titles, logs, corrected subtitles |
| `%USERPROFILE%\.cache\meowcal-sub-2` | Downloaded subtitles |
| `%LOCALAPPDATA%\com.meowcal.sub2` | Embedding model, WebView data |
| `%LOCALAPPDATA%\Meowcal\Core\sub2` | Translation engine |

Delete `%LOCALAPPDATA%\Meowcal\Core\production` as well if you do not use
Meowcal Sub.

## Troubleshooting

### Search is empty or a source fails

Use the table in [Empty results and source failures](#empty-results-and-source-failures).
Check the source's switch and credentials, the title and language pair, your
connection, and the provider's download allowance.

### A download fails

If ASSRT reports "ASSRT no longer provides the selected file. Search again.",
run the search again and choose the file again. If a provider reports that the
download allowance is used up, choose a file from another source or wait for the
allowance to renew.

### Preparation stops with an error

A file-specific error, for example "cue 12 has invalid timing", means that the
file cannot be played safely. Choose another file, or fix the file and import it
with the subtitle editor. If the error is about the translation engine, install
it under **Settings → Translation**, or choose a target file.

### No line appears or OCR reads the wrong text

Choose **Region** and check that the box contains the full player subtitle.
Check the source language and the **Subtitle recognition** setting. For Windows OCR,
confirm that Windows lists the language pack as installed. Avoid capturing
player controls or the Meowcal strip. Protected playback surfaces may not be
capturable; OCR cannot read a blank or black capture.

### Subtitles drift or the wrong line appears

Check the selected episode and release. Try a small timing adjustment for a
constant delay. For a different video cut, choose another source/target file.
Do not lower the matching threshold to force unrelated dialogue to match.

### Translation is unavailable

Check **Settings → Translation** for installation progress or an error. Retry
the engine download if it failed. Translation speed depends on the machine;
an answer that times out or fails validation is not shown.

### The app does not start or shows an old screen

Close the app from the tray's **Exit** action and open it again. If the problem
remains, restart Windows before reporting it.

## Report a problem

After reproducing a problem, stop the translation and choose **Settings → Diagnostics →
Copy report**. Review the report before pasting it into an issue. This copies
the most recent completed session. Leave the developer option off. The app
never uploads the report.

For a reproducible app problem, [open an issue](https://github.com/PeterShanxin/Meowcal-Sub-2/issues).
Include:

- the app version, from **Settings → Updates** or the release you installed;
- whether you use Microsoft Store, the GitHub installer, the portable package, or a source build;
- the Windows version and architecture;
- the steps, the **Subtitle recognition** setting, and which sources were enabled;
- the exact error text, with titles and personal details removed.

Do not attach private subtitle dialogue, viewing screenshots, raw logs,
credentials, or tokens. If a log excerpt is needed, copy only the relevant lines
and remove titles, file names, recognized text, and paths that contain your
user name.
