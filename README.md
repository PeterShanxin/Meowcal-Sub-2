<p align="center">
  <img src="docs/assets/banner.svg" alt="Meowcal Sub 2 — Subtitles, in your language." width="100%">
</p>

<p align="center">
  <img alt="Windows, x64 and ARM64" src="https://img.shields.io/badge/Windows-x64%20%7C%20ARM64-85838a?labelColor=25272d">
  <a href="LICENSE"><img alt="License: AGPL-3.0-only" src="https://img.shields.io/badge/license-AGPL--3.0--only-85838a?labelColor=25272d"></a>
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9NH782JNLWJP">Microsoft Store</a> ·
  <a href="https://github.com/PeterShanxin/Meowcal-Sub-2/releases/latest">GitHub Releases</a> ·
  <a href="https://petershanxin.github.io/Meowcal-Sub/sub-2/">Website</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="docs/user-guide.md">User guide</a> ·
  <a href="docs/developer-guide.md">Build from source</a>
</p>

Meowcal Sub 2 is a Windows desktop subtitle studio. It reads the subtitle area
of your screen, follows playback against subtitle files, and shows the target
language in an always-on-top strip. When a matching translation is unavailable,
it can translate locally through [Meowcal Core](docs/MEOWCAL_CORE.md).

## What it does

- Search **OpenSubtitles, SubDL, and ASSRT** from one studio.
- Use OCR to match the subtitles visible in your player and anchor playback.
- Present a target-language subtitle file with its own timings, overlaps, and
  silent gaps; use carried translations or local inference for uncovered cues.
- From v0.4.0, if you have only a target file, the app translates a few
  on-screen captions to find your place, then follows the file as you watch.
- Fill untranslated gaps in partially translated subtitles before playback.
  In v0.4.0, you can start watching with only a source file while the local
  engine translates the rest. The finished target follows the current playback position.
  Adjust subtitle timing from the live dock while watching.
- Automatically order subtitle cues and remove exact duplicates during preparation;
  original files stay intact.
- Edit SRT/WebVTT text and timing before sync, preview drift corrections, and use
  corrected copies directly in the prepared session.
- Without subtitle files, translate directly from the screen. The main branch
  displays confirmed captions in order, skipping stale cues if it falls far behind.
- Select a capture region and change subtitle appearance from the app.
- Use the interface in English or Simplified Chinese. It follows the
  Windows display language unless you choose one in Settings.

OCR and matching depend on the video, subtitle release, language, and selected
region. This is an early release; it does not guarantee a match for every
player or title. Protected video surfaces can prevent screen capture.

### Subtitle languages (unreleased)

Local translation offers 36 targets. Mongolian and Kazakh are held back until the model answers them in Cyrillic. Quality varies by language pair.

Arabic, Bengali, Burmese, Cantonese, Chinese (Simplified), Chinese (Traditional), Czech, Dutch, English, Filipino, French, German, Gujarati, Hebrew, Hindi, Indonesian, Italian, Japanese, Kazakh, Khmer, Korean, Malay, Marathi, Mongolian, Persian, Polish, Portuguese, Russian, Spanish, Tamil, Telugu, Thai, Tibetan, Turkish, Ukrainian, Urdu, Uyghur, Vietnamese.

## Related Meow projects

| App | Workflow |
| --- | --- |
| [Meowcal Sub](https://github.com/PeterShanxin/Meowcal-Sub) | Translate visible screen subtitles directly with local OCR and inference; normal use needs no subtitle file or provider key. |
| **Meowcal Sub 2** | Search subtitle providers, follow playback against source files, and present target-file cues; local translation fills missing answers. |
| [MeowWatch](https://github.com/PeterShanxin/MeowWatch) | Watch videos together with synchronized playback and floating chat. |

## Get started

Install from the [Microsoft Store](https://apps.microsoft.com/detail/9NH782JNLWJP)
on Windows 11 or Windows 10 22H2. The Store
selects the architecture and manages app updates.

Alternatively, download a package from
[GitHub Releases](https://github.com/PeterShanxin/Meowcal-Sub-2/releases/latest), choosing
`arm64` for Windows on ARM or `x64` for Intel/AMD Windows:

- **Installer:** `meowcal-sub-2-v*-windows-{arm64,x64}-setup.exe`.
- **Portable:** `meowcal-sub-2-v*-windows-{arm64,x64}-portable.zip`.
  Extract the complete archive, then open **Meowcal Sub 2.exe** inside its folder.

All editions include the Python backend and Meowcal Core executable. Models
are installed through Settings. SHA-256 checksums accompany GitHub releases.
Versions v0.1.0 and v0.2.0 need a manual install to upgrade to the first signed
release. Signed GitHub installer releases can receive later updates in the app;
portable copies are updated manually. The Store edition keeps its own settings
and app data.
See the [user guide](docs/user-guide.md) for first-launch setup.

You need Windows 11 or Windows 10 22H2, Microsoft WebView2, and a Windows OCR
language pack for the language on screen when using Windows OCR. From v0.3.0, PP-OCRv6 reads English,
Chinese, Japanese, Spanish, French, and German without Windows OCR language packs.
Subtitle search requires at least one provider credential: an
OpenSubtitles API key, SubDL API key, or ASSRT token. Provider availability and
download quotas apply.

Open **Settings** to configure a source and the language pair. Search for a
title, choose source and target subtitles, then choose **Start OCR and sync**.
Drag a box around the player's subtitles and choose **Confirm**. Choose
**Stop sync** in the live dock when you are done.

Local translation uses Tencent HY-MT1.5 through Meowcal Core. Settings offers a
one-time download of about **1.1 GB**, plus the runtime. Sub 1 does not need to
be installed. A prepared target subtitle can be used without installing the
translation model, but untranslated gaps then remain unavailable.

With a Core version that supports download estimates, Settings shows the model's approximate remaining download time.

## Data and network use

OCR and translation inference run on the machine. Subtitle search and download
contact enabled providers; optional TMDb metadata, Google Fonts, and engine/model
installation also use the network. Configuration, subtitle files, and logs are
stored locally. The Store edition uses its own package data directory. Normal logs use INFO; explicit verbose mode adds
detailed OCR and subtitle traces. Titles, errors, and other sensitive details
can still appear in logs. Redact them before sharing.

The studio serves a local page on `127.0.0.1` and requires a per-run access
token. This is not an isolation boundary against software with access to the
same Windows account. See the [security policy](SECURITY.md).

**Support safety:** Do not run unverified scripts or install unofficial repair
tools from Issue comments or private messages. See [SECURITY.md](SECURITY.md).

## Documentation

- [User guide](docs/user-guide.md): setup, the watch workflow, settings, and troubleshooting.
- [Playback sequence](docs/developer-guide.md#end-to-end-sequence) and
  [the four playback paths](docs/subtitle-fallback-design.md), including how the paths share timed playback.
- [Developer guide](docs/developer-guide.md): setup from source, run modes, runtime
  contracts, storage, releases, and verification.
- [Meowcal Core](docs/MEOWCAL_CORE.md): OCR engines, the Core protocol, and
  installation compatibility.
- Evidence: [OCR measurements](docs/OCR_BENCHMARK.md),
  [playback evidence](docs/PLAYBACK_EVIDENCE.md), and
  [playing-confidence calibration](docs/PLAYING_CONFIDENCE_CALIBRATION.md).

## Development

The app combines a Python backend, React studio, and Tauri shell. Setup, build,
and runtime details are in the [developer guide](docs/developer-guide.md).
The repository's review gate is:

```powershell
.\scripts\verify.ps1
```

The gate checks code and the served studio. Native OCR, WebView2 rendering,
capture selection, and overlay placement also need a real Windows run.

## License and contributions

Meowcal Sub 2 is licensed under **AGPL-3.0-only**; see [LICENSE](LICENSE).
Third-party components and downloaded models retain their own licenses.
Contributions follow [CONTRIBUTING.md](CONTRIBUTING.md) and the submission-based
[Contributor License Agreement](CLA.md).
