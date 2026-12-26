# Changelog

## Unreleased

The next app release candidate bundles Meowcal Core 0.3.7. This entry describes
the candidate. The currently published Sub 2 release is v0.4.3.

- The start screen lists what you watched last. Choose a title to prepare the same episode with the same subtitle files, or **Next episode** to go straight to the next one. After **Stop sync**, **Next episode** is beside **Start OCR and sync**. The list stays on this PC, and you can remove a title from it.
- An episode without any subtitle file can now be chosen and watched with on-screen OCR.
- While a session runs, only the subtitle strip stays on screen. The dot in the corner is gone: move the pointer to the capture region or over the strip to open the timing, region, style, language and stop controls. They also show for a few seconds when a session starts. The tray's **Open App** and Alt+Tab open them too.
- Move and resize the capture region while you watch: drag the frame that appears around it with the controls. Clicks inside it still reach the player.
- Drag the subtitle strip to where you want to read it. The app remembers the place. A double-click, or **Reset position** under **Style**, puts it back beside the region.
- Change the subtitle style and the target language on the live controls, without going back to the app. The strip shows each style as you choose it. Another language keeps the place in the film, and uses a subtitle file for the title when there is one.
- The subtitle strip and the live controls stay out of screenshots, recordings and streams, wherever you put them. To show them there, turn on **Settings → Subtitle style → Show overlay in recordings and streams**.
- **Stop sync** on the live controls leaves the app in the taskbar instead of opening it over the video.
- A short status beside the strip says when the subtitle file matches the video, with the title and episode, and when there is no match yet and AI translates the screen. It goes away by itself, and the live controls keep showing it.
- The strip no longer carries a **SUB** or **AI** mark. Lines from the local model stay in italics and slightly dimmer.
- Stopping a session gives the studio window back at the size it had, instead of slightly larger each time.
- Highlighted rows in the result lists and Settings are marked as a whole instead of by a stripe on their left edge, and the status line at the top has no dots.
- The capture selector keeps **Confirm** and **Cancel** on screen when the box is near the right edge, and off the box when it is near the top.
- With a target subtitle file, a session is ready soon after you pick the file. The translation model starts, and the recommended target files download, while you read the target list. A suggestion of a better target file appears on the card a moment later.
- Meowcal Sub 2 now runs on Windows 10 22H2 (build 19045) as well as Windows 11, including local translation setup and the Microsoft Store edition.
- A power cut or a full disk while settings are being saved no longer loses your subtitle provider keys. The app keeps a backup of the settings and restores it if the file is damaged.
- The translation model keeps downloading on a slow connection as long as data arrives, and can switch to a backup source. Settings shows the downloaded size.
- App updates and the subtitle matching model continue after a dropped connection instead of starting over, and can use a backup source when GitHub or Hugging Face is unreachable. An update no longer stops after 10 minutes on a slow connection, and a progress bar shows how much has arrived.
- When you watch in a browser with a subtitle file, subtitles keep time through a still picture with sound and through black scenes, and stop as soon as you pause, even on a black screen. Before, a still picture with sound counted as a pause, and a few seconds of black lost the position.
- Local translation on the CPU uses less processor time between subtitles.
- The source menu now includes the languages Core can read: Czech, Dutch, Filipino, Indonesian, Italian, Malay, Polish and Portuguese with the built-in reader, and Kazakh, Mongolian, Russian, Tamil, Thai and Ukrainian with a recognizer pack. **Automatic** uses an installed pack and never downloads one; without it, the session uses Windows OCR where that can read the language and otherwise asks you to install the pack in Meowcal Sub. English, Chinese, Japanese, Spanish, French and German keep their current default reader. Korean reads with Windows OCR.
- Opening credits inside a bilingual subtitle file, such as the subtitle group's name, notices and website, no longer appear on the strip as dialogue.
- Without a subtitle file, a caption that appears in two steps is translated as one line. The strip no longer shows the first half on its own and then the full line.
- Without a subtitle file, a channel logo or watermark next to the captions is no longer translated again in every pause. It can still appear during the first few lines.
- Without a subtitle file, translation between Chinese and English keeps the names of people and places the same from line to line. A name settles after it has appeared once or twice, so its first lines can still differ. These sessions also no longer leave out an occasional line or show part of the instructions sent to the translation model.
- Settings are shorter. **Matching**, **Capture** and the raw overlay values are gone; what remains is **General**, **Subtitle sources**, **Translation**, **Subtitle style**, **Check & Repair**, **Updates** and **Diagnostics**. The app uses its own values for the capture interval, matching and time limits. If you changed one of them, your value stays in use until you choose **Restore defaults** under **Translation**.
- **Settings → Subtitle style** shows a preview and has the same choices as the live controls: text size, text color, background and opacity.
- **Settings → Translation → Subtitle recognition** replaces **OCR engine**: **Automatic**, **Lighter (Windows OCR)** or **More accurate (PP-OCRv6)**.
- Choose from 38 local translation targets in the studio or Translation settings. Search by language name or code. Changing the source selects its subtitle reader. Translation quality varies by pair.
- **Settings → Check & Repair** checks translation, acceleration, subtitle recognition and subtitle matching. It shows live progress, restores available local copies first, and offers downloads for remaining issues. On supported devices you can also install acceleration here after skipping the first offer.
- When the screen reader gets several characters of a line wrong, live translation no longer stays blank for that line and the ones after it.
- Local translation measures performance and chooses between CPU, GPU, and a
  supported NPU. Among those fast enough for subtitles, it picks the one that
  uses the least CPU and memory. When an existing installation needs an optional
  acceleration component, **Start OCR and sync** offers it once after you select
  the capture region. **Skip and start** uses the current setup.
- Under **Settings → Translation → Translation acceleration**, you can get the
  component or recalibrate while sync is stopped. If the download fails during
  Start, the app restores local translation and shows a warning beside the strip.
  If Settings asks you to restart while using CPU, restart the app before
  recalibrating.

### 简体中文

下一次妙影 2 发行的候选版本将附带 Meowcal Core 0.3.7。以下是候选版本的变化。当前已发布的妙影 2 版本为 v0.4.3。

- 会话进行时，屏幕上只留字幕条，角落里的小圆点没有了。把鼠标移到捕获区域或字幕条上，会出现时间调整、选区、样式、语言和停止；会话开始时也会显示几秒。托盘菜单的**打开应用**或 Alt+Tab 也能打开。
- 看片时可以直接调整捕获区域：控制栏打开时，拖动区域的边框就能移动或改变大小。框内的点击仍然交给播放器。
- 可以把字幕条拖到你喜欢的位置，应用会记住。双击字幕条，或在**样式**里选择**恢复位置**，就能放回捕获区域旁边。
- 字幕样式和译文语言可以直接在实时控制栏上改，不用回到应用。改样式时字幕条会马上变样。换语言后，字幕仍跟着影片当前的位置；这部作品有对应语言的字幕文件就用文件，没有就由 AI 翻译。
- 字幕条和实时控制栏放在哪里，都不会出现在截图、录屏和串流里。想录进去，请打开**设置 → 字幕样式 → 在录屏和串流中显示浮窗**。
- 在实时控制栏上停止同步后，应用留在任务栏，不会弹出来挡住画面。
- 字幕匹配上视频时，字幕条旁边会短暂显示片名和集数；暂时没匹配上、先由 AI 翻译屏幕文字时也会说明。提示自己消失，之后在控制栏里随时能看到。
- 字幕条上不再有“字幕”或“AI”角标。本地模型翻译的行仍然是斜体，颜色稍暗。
- 停止同步后，工作室窗口会恢复原来的大小，不再每次变大一点。
- 结果列表和设置中，选中的行改为整行标示，不再只在左侧加竖条；顶部状态文字旁的小圆点也去掉了。
- 框选靠近屏幕右边时，**确认**和**取消**会留在屏幕内；靠近顶部时，也不会挡住选框。
- 选好译文字幕后，很快就能开始同步。你在看译文列表时，应用已经在启动翻译模型，并下载推荐的译文字幕。如果有更合适的译文，稍后会在卡片上提示。
- 妙影 2 现在支持 Windows 10 22H2（build 19045），本地翻译设置和 Microsoft Store 版同样可用；Windows 11 照常支持。
- 保存设置时断电或磁盘写满，不会再丢失字幕来源的密钥。应用会保留一份设置备份，文件损坏时自动恢复。
- 网速慢时，只要还在收到数据，翻译模型就会继续下载，也能改用备用下载源。设置里会显示已下载的大小。
- 应用更新和字幕匹配模型下载中断后会接着下，不用从头再来；连不上 GitHub 或 Hugging Face 时，可以改用备用下载源。网速慢时，更新不会再在 10 分钟后中止，并用进度条显示下载了多少。
- 在浏览器里跟着字幕文件看片时，画面静止但有声音，或者整段黑屏，字幕都会继续按时间走；一按暂停就停住，黑屏时暂停也一样。以前画面静止会被当成暂停，黑屏几秒就会丢掉位置。
- 用 CPU 翻译时，两句字幕之间占用的处理器更少。
- 原文菜单新增 Core 能识别的语言：捷克语、荷兰语、菲律宾语、印度尼西亚语、意大利语、马来语、波兰语和葡萄牙语使用内置识别器，哈萨克语、蒙古语、俄语、泰米尔语、泰语和乌克兰语使用识别包。**自动**会使用已安装的识别包，从不自行下载；缺少识别包时，如果 Windows OCR 能识别该语言就改用它，否则提示在妙影（Meowcal Sub）中安装识别包。英语、中文、日语、西班牙语、法语和德语的默认识别器不变。韩语使用 Windows OCR。
- 双语字幕文件里字幕组的署名、声明和网址，不再当成台词显示在字幕条上。
- 没有字幕文件时，分两步出现的字幕会当成一句来翻译，不再先单独显示半句、再出整句。
- 没有字幕文件时，字幕旁边的台标或水印不会再在每次停顿时反复翻译，只在开头几句可能出现。
- 没有字幕文件时，中英互译会让人名、地名前后译得一致。名字出现一两次后译名才定下来，所以头一两句仍可能不同。同时修复偶尔漏掉一句，或把发给翻译模型的说明文字显示出来的问题。
- 设置精简了。**匹配**、**画面捕获**和一长串浮层数值不再出现，现在只有**通用**、**字幕来源**、**翻译**、**字幕样式**、**检查与修复**、**更新**和**诊断**。截图间隔、匹配和时限由应用自己决定。你以前改过的数值会继续生效，想还原就在**翻译**里点**恢复默认**。
- **设置 → 字幕样式**带预览，选项和实时控制栏一样：字号、文字颜色、背景和不透明度。
- **设置 → 翻译 → 字幕识别**取代了**文字识别引擎**，可选**自动**、**更省资源（Windows OCR）**或**更准确（PP-OCRv6）**。
- 工作室和翻译设置可选择 38 种本地翻译目标语言和变体，支持按名称或代码搜索。更改原文语言会选用对应的字幕识别器。翻译质量随语言组合而异。
- **设置 → 检查与修复**可检查翻译、翻译加速、字幕识别和字幕匹配。界面显示实时进度，优先使用本机副本修复，仍缺文件时再询问是否下载。支持加速的设备此前若跳过安装，也能在这里补装。
- 屏幕文字认错几个字时，实时翻译不会再让这一句和后面几句一直空着。
- 本地翻译会实测性能，在 CPU、GPU 和受支持的 NPU 之间选择。在速度够用的选项中，优先选占用 CPU 和内存最少的。旧版升级后，如果设备可用的加速组件尚未安装，点**开始识别并同步**并确认选区后，应用会对该组件提示一次。点**跳过并开始**即可用现有配置继续。
- 停止同步后，可在**设置 → 翻译 → 翻译加速**下载组件或重新校准。开始时如果可选组件下载失败，应用会恢复本地翻译，并在控制栏提示。如果设置页提示当前使用 CPU、需要重启，请重启应用后再重新校准。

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
