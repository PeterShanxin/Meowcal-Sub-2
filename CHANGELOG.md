# Changelog

## 0.5.0

- Local translation into 36 languages, and more languages to read from the screen: Czech, Dutch, Filipino, Indonesian, Italian, Malay, Polish and Portuguese with the built-in reader, and Kazakh, Mongolian, Russian, Tamil, Thai and Ukrainian with a small recognizer pack that **Check & Repair** installs. Korean uses its pack when you have a source subtitle file and Windows OCR otherwise.
- Runs on Windows 10 22H2 as well as Windows 11.
- **Settings → Check & Repair** checks translation, acceleration, subtitle recognition and subtitle matching, and fixes what it can from files already on the PC before it offers a download.
- Local translation measures the PC and chooses between CPU, GPU and a supported NPU. **Start OCR and sync** offers a missing acceleration component once.
- While a session runs, only the subtitle strip stays on screen. Move the pointer over the strip to open the timing, region, settings and stop controls beside it. The tray's **Open App** and Alt+Tab open them too.
- A short status beside the strip says when the subtitle file matches the video, with the title and episode, and when there is no match yet and AI translates the screen. The live controls keep showing it.
- The strip no longer carries a **SUB** or **AI** mark. Lines from the local model stay in italics and slightly dimmer.
- The capture selector keeps **Confirm** and **Cancel** on screen when the box is near an edge, and the studio window no longer grows a little each time a session stops.
- When you watch in a browser with a subtitle file, subtitles keep time through a still picture with sound and through black scenes, and stop as soon as you pause, even on a black screen.
- The translation model keeps downloading on a slow connection as long as data arrives, and can switch to a backup source. Settings shows the size and the time left.
- Without a subtitle file, a caption that appears in two steps is treated as one line, and its full translation replaces the first half at once.
- Without a subtitle file, translation between Chinese and English keeps the names of people and places the same from line to line. A name settles after it has appeared once or twice, so its first lines can still differ.
- Without a subtitle file, a channel logo or watermark next to the captions is no longer translated again in every pause. It can still appear during the first few lines.
- When the screen reader gets several characters of a line wrong, live translation no longer stays blank for that line and the ones after it, and it no longer shows part of the instructions sent to the translation model.
- Opening credits inside a bilingual subtitle file, such as the subtitle group's name, notices and website, no longer appear on the strip as dialogue.
- App updates and the subtitle matching model continue after a dropped connection instead of starting over, and can use a backup source when GitHub or Hugging Face is unreachable. A progress bar shows how much of an update has arrived. This applies to updates installed from 0.5.0 onwards.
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
- 会话进行时，屏幕上只留字幕条。把鼠标移到字幕条上，旁边会出现时间调整、选区、设置和停止；托盘菜单的**打开应用**或 Alt+Tab 也能打开。
- 字幕匹配上视频时，字幕条旁边会短暂显示片名和集数；暂时没匹配上、先由 AI 翻译屏幕文字时也会说明。之后在控制栏里随时能看到。
- 字幕条上不再有“字幕”或“AI”角标。本地模型翻译的行仍然是斜体，颜色稍暗。
- 框选靠近屏幕边缘时，**确认**和**取消**会留在屏幕内；停止同步后，工作室窗口也不会再每次变大一点。
- 在浏览器里跟着字幕文件看片时，画面静止但有声音，或者整段黑屏，字幕都会继续按时间走；一按暂停就停住，黑屏时暂停也一样。
- 网速慢时，只要还在收到数据，翻译模型就会继续下载，也能改用备用下载源。设置里会显示大小和剩余时间。
- 没有字幕文件时，分两步出现的字幕会当成一句来翻译，整句译好后立刻换掉前半句。
- 没有字幕文件时，中英互译会让人名、地名前后译得一致。名字出现一两次后译名才定下来，所以头一两句仍可能不同。
- 没有字幕文件时，字幕旁边的台标或水印不会再在每次停顿时反复翻译，只在开头几句可能出现。
- 屏幕文字认错几个字时，实时翻译不会再让这一句和后面几句一直空着，也不会再把发给翻译模型的说明文字显示出来。
- 双语字幕文件里字幕组的署名、声明和网址，不再当成台词显示在字幕条上。
- 应用更新和字幕匹配模型下载中断后会接着下，不用从头再来；连不上 GitHub 或 Hugging Face 时，可以改用备用下载源。更新时用进度条显示下载了多少。从 0.5.0 往后的更新开始生效。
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
