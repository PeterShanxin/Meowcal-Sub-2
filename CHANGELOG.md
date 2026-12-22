# Changelog

## 0.5.0

- Local translation into 36 languages, and more languages to read from the screen: Czech, Dutch, Filipino, Indonesian, Italian, Malay, Polish and Portuguese with the built-in reader, and Kazakh, Mongolian, Russian, Tamil, Thai and Ukrainian with a small recognizer pack that **Check & Repair** installs. Korean uses its pack when you have a source subtitle file and Windows OCR otherwise.
- Runs on Windows 10 22H2 as well as Windows 11.
- **Settings → Check & Repair** checks translation, acceleration, subtitle recognition and subtitle matching, and fixes what it can from files already on the PC before it offers a download.
- Local translation measures the PC and chooses between CPU, GPU and a supported NPU. **Start OCR and sync** offers a missing acceleration component once.
- The translation model keeps downloading on a slow connection as long as data arrives, and can switch to a backup source. Settings shows the size and the time left.
- Without a subtitle file, a caption that appears in two steps is treated as one line, and its full translation replaces the first half at once.
- A power cut or a full disk while settings are being saved no longer loses your subtitle provider keys.
- The translation model is released after five idle minutes, and translation on the CPU uses less processor time between subtitles.
- **Settings → Debug → Copy report** copies a report of the last session without any subtitle text.
- Bundles Meowcal Core 0.3.7.

See the [release notes](docs/releases/v0.5.0.md).

### 简体中文

- 本地翻译支持 36 种目标语言和变体，屏幕上能识别的语言也更多：捷克语、荷兰语、菲律宾语、印度尼西亚语、意大利语、马来语、波兰语和葡萄牙语使用内置识别器；哈萨克语、蒙古语、俄语、泰米尔语、泰语和乌克兰语需要一个小的识别包，可在**检查与修复**中安装。韩语在有原文字幕文件时使用识别包，否则使用 Windows OCR。
- 除 Windows 11 外，也支持 Windows 10 22H2。
- **设置 → 检查与修复**可检查翻译、翻译加速、字幕识别和字幕匹配，先用电脑上已有的文件修复，仍缺文件时才询问是否下载。
- 本地翻译会实测这台电脑，在 CPU、GPU 和受支持的 NPU 之间选择。缺少加速组件时，**开始识别并同步**会提示一次。
- 网速慢时，只要还在收到数据，翻译模型就会继续下载，也能改用备用下载源。设置里会显示大小和剩余时间。
- 没有字幕文件时，分两步出现的字幕会当成一句来翻译，整句译好后立刻换掉前半句。
- 保存设置时断电或磁盘写满，不会再丢失字幕来源的密钥。
- 空闲五分钟后会释放翻译模型；用 CPU 翻译时，两句字幕之间占用的处理器更少。
- **设置 → 调试 → 复制报告**可以复制最近一次会话的报告，其中不含任何字幕文字。
- 附带 Meowcal Core 0.3.7。

请看[版本说明](docs/releases/v0.5.0.zh-CN.md)。

## 0.4.3

- Link to subtitle-provider key and account pages from Settings.
- Remove the decorative dashed line inside the capture selection.

See the [release notes](docs/releases/v0.4.3.md).

## 0.4.1

- Check for updates at startup at most once per day, or manually in Settings.
- GitHub installations keep signed in-app updates. Portable copies open the GitHub release page for a matching ZIP without running an installer.
- Microsoft Store builds check for Store updates and open the Store to install them.

See the [release notes](docs/releases/v0.4.1.md).

## 0.4.0

- Start live screen translation when no subtitle provider is configured or no title matches.
- Follow a target subtitle file after several translated captions identify the scene.
- Start watching with only a source file while the local model translates the rest.
  The completed target track takes over at the current position.
- Keep the latest subtitle selection when preparations finish out of order, and
  restore the current caption when the floating strip reconnects.

See the [release notes](docs/releases/v0.4.0.md) for downloads and upgrade guidance.

## 0.3.0 — 2026-11-16

- Add a Simplified Chinese interface and the subtitle-card icon.
- Add PP-OCRv6 recognition with Meowcal Core v0.2.2.
- Improve subtitle selection, movie matching and playback continuity.
- Keep session warnings visible in the live dock.

See the [release notes](docs/releases/v0.3.0.md) for downloads and upgrade guidance.

## 0.2.1 — 2026-10-04

- Hold subtitles and playback timing during sustained pauses, including silent
  target gaps; resume from observed playback motion or sound.
- Enable signed automatic updates for installed copies. Versions 0.1.0 and 0.2.0
  require a manual first upgrade; portable copies remain manual.

Static, silent playback with an unchanged picture can resemble a pause. This
release uses observed playback activity and cannot distinguish those cases.

## 0.1.0 — 2026-09-15

First public release of Meowcal Sub 2 for Windows x64 and ARM64.

- Search subtitle sources and prepare source/target tracks in a desktop studio.
- Follow on-screen dialogue with Windows OCR and subtitle matching.
- Present target subtitles on a floating plate, with playback timing controls.
- Translate on device with Meowcal Core and HY-MT; fill gaps where subtitles are missing.
- Install with a per-user Windows installer or extract the portable package. Python and Core are included; translation models download separately.
- Introduce the dark, gold cat-and-subtitle identity and AGPL-3.0-only licensing.

This first release has no automatic updater or Windows code-signing certificate.
OCR quality depends on the capture area, installed language packs, and visible
text. Protected video can block capture. Subtitle providers need credentials and
network access; translation model downloads have separate upstream licenses.
