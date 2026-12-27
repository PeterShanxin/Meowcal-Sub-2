# Changelog

## 0.5.0

- Local translation into 36 languages, and more languages to read from the screen: Czech, Dutch, Filipino, Indonesian, Italian, Malay, Polish and Portuguese with the built-in reader, and Kazakh, Mongolian, Russian, Tamil, Thai and Ukrainian with a small recognizer pack that **Check & Repair** installs. Korean uses its pack when you have a source subtitle file and Windows OCR otherwise.
- Runs on Windows 10 22H2 as well as Windows 11.
- The start screen lists what you watched last. Choose a title to prepare the same episode with the same subtitle files, or **Next episode** to go straight to the next one. After **Stop sync**, **Next episode** is beside **Start OCR and sync**. The list stays on this PC, and you can remove a title from it.
- An episode without any subtitle file can be chosen and watched with on-screen OCR.
- While a session runs, only the subtitle strip stays on screen. Move the pointer to the capture region or over the strip to open the timing, region, style, language and stop controls. They also show for a few seconds when a session starts. The tray's **Open App** and Alt+Tab open them too.
- Move and resize the capture region while you watch: drag the frame that appears around it with the controls. Clicks inside it still reach the player.
- Drag the subtitle strip to where you want to read it. The app remembers the place. A double-click, or **Reset position** under **Style**, puts it back beside the region.
- Change the subtitle style and the target language on the live controls, without going back to the app. Another language keeps the place in the film, and uses a subtitle file for the title when there is one.
- The subtitle strip and the live controls stay out of screenshots, recordings and streams, wherever you put them. To show them there, turn on **Settings → Subtitle style → Show overlay in recordings and streams**.
- **Stop sync** on the live controls leaves the app in the taskbar instead of opening it over the video.
- With a target subtitle file, a session is ready soon after you pick the file. The translation model starts, and the recommended target files download, while you read the target list. If you go on quickly, **Start** can still wait a few seconds for the model. A suggestion of a better target file appears on the card a moment later.
- Settings are shorter, with no technical values to fill in: **General**, **Subtitle sources**, **Translation**, **Subtitle style** with a preview, **Check & Repair**, **Updates** and **Diagnostics**. A technical value you changed before stays in use until you choose **Restore defaults** under **Translation**.
- **Settings → Translation → Subtitle recognition** replaces **OCR engine**: **Automatic**, **Lighter (Windows OCR)** or **More accurate (PP-OCRv6)**.
- **Settings → Check & Repair** checks translation, acceleration, subtitle recognition and subtitle matching, and fixes what it can from files already on the PC before it offers a download.
- Local translation measures the PC and chooses between CPU, GPU and a supported NPU. **Start OCR and sync** offers a missing acceleration component once.
- A short status beside the strip says when the subtitle file matches the video, with the title and episode, and when there is no match yet and AI translates the screen. The live controls keep showing it.
- The strip no longer carries a **SUB** or **AI** mark. Lines are in italics and slightly dimmer while the local model translates them or the app is not yet sure that the subtitle file fits. They turn upright together with **Matched**.
- The capture selector keeps **Confirm** and **Cancel** on screen when the box is near an edge, and the studio window no longer grows a little each time a session stops. It also keeps its size when the video is on a display with another scale.
- The app fits its window at every **Interface size**. At **Large**, the settings button and part of Settings were cut off. In a short window the start page and Settings now scroll, so the start button, every settings page and **Save changes** are always within reach.
- The app opens faster, because two waits no longer repeat at every start.
- Going back to a title takes less waiting. Titles and episodes you looked up in the last 30 minutes open from those results, older results show at once while the app looks for new ones, and a subtitle file you chose in the last 30 days needs no second download.
- A Simplified Chinese subtitle file follows Traditional Chinese subtitles on screen, and the other way round. With **Simplified Chinese** chosen and a Traditional file, the screen is read as Traditional for that session.
- **Matched** appears with the first line that is long enough to identify the file, instead of always waiting for a second one.
- The strip disappears together with its line. A short empty strip no longer stays on the video for a moment.
- When you watch in a browser with a subtitle file, subtitles keep time through a still picture with sound and through black scenes, and stop as soon as you pause, even on a black screen.
- The translation model keeps downloading on a slow connection as long as data arrives, and can switch to a faster or a backup source. Settings shows the size and the time left. If a later setup step fails, the downloaded model is kept.
- Without a subtitle file, a caption that appears in two steps is treated as one line. Its first half can show for a moment, and the full translation replaces it at once.
- Without a subtitle file, translation between Chinese and English keeps the names of people and places the same from line to line. A name settles after it has appeared once or twice, so its first lines can still differ.
- Without a subtitle file, a channel logo or watermark next to the captions is no longer translated again in every pause. It can still appear during the first few lines.
- When the screen reader gets several characters of a line wrong, live translation no longer stays blank for that line and the ones after it, and it no longer shows part of the instructions sent to the translation model.
- Opening credits inside a bilingual subtitle file, such as the subtitle group's name, notices and website, no longer appear on the strip as dialogue.
- A subtitle file whose site names no language is no longer taken for English. The lists still offer it.
- App updates and the subtitle matching model continue after a dropped connection instead of starting over. A progress bar shows how much of an update has arrived. This applies to updates installed from 0.5.0 onwards.
- Subtitle matching downloads one file instead of two, because its engine now comes with the app. When Hugging Face is unreachable, that file comes from a backup source.
- A power cut or a full disk while settings are being saved no longer loses your subtitle provider keys.
- The translation model is released after five idle minutes, and translation on the CPU uses less processor time between subtitles.
- **Settings → Diagnostics → Copy report** copies a report of the last session without any subtitle text.
- Bundles Meowcal Core 0.3.9.

See the [release notes](docs/releases/v0.5.0.md).

### 简体中文

- 本地翻译支持 36 种目标语言和变体，屏幕上能识别的语言也更多：捷克语、荷兰语、菲律宾语、印度尼西亚语、意大利语、马来语、波兰语和葡萄牙语使用内置识别器；哈萨克语、蒙古语、俄语、泰米尔语、泰语和乌克兰语需要一个小的识别包，可在**检查与修复**中安装。韩语在有原文字幕文件时使用识别包，否则使用 Windows OCR。
- 除 Windows 11 外，也支持 Windows 10 22H2。
- 首页会列出最近看过的片子。点片名就用同样的字幕文件准备好同一集，点**下一集**直接接着看。停止同步后，**开始识别并同步**旁边也有**下一集**。记录只存在这台电脑上，可以逐条移除。
- 没有字幕文件的剧集现在也能选，用屏幕识别来看。
- 会话进行时，屏幕上只留字幕条。把鼠标移到捕获区域或字幕条上，会出现时间调整、选区、样式、语言和停止；会话开始时也会显示几秒。托盘菜单的**打开应用**或 Alt+Tab 也能打开。
- 看片时可以直接调整捕获区域：控制栏打开时，拖动区域的边框就能移动或改变大小。框内的点击仍然交给播放器。
- 可以把字幕条拖到你喜欢的位置，应用会记住。双击字幕条，或在**样式**里选择**恢复位置**，就能放回捕获区域旁边。
- 字幕样式和译文语言可以直接在实时控制栏上改，不用回到应用。换语言后，字幕仍跟着影片当前的位置；有对应语言的字幕文件就用文件，没有就由 AI 翻译。
- 字幕条和实时控制栏放在哪里，都不会出现在截图、录屏和串流里。想录进去，请打开**设置 → 字幕样式 → 在录屏和串流中显示浮窗**。
- 在实时控制栏上停止同步后，应用留在任务栏，不会弹出来挡住画面。
- 选好译文字幕后，很快就能开始同步。你在看译文列表时，应用已经在启动翻译模型，并下载推荐的译文字幕。选得很快的话，点开始后可能还要等几秒，让模型加载完。如果有更合适的译文，稍后会在卡片上提示。
- 设置精简了，不再有要自己填的技术参数，现在是**通用**、**字幕来源**、**翻译**、带预览的**字幕样式**、**检查与修复**、**更新**和**诊断**。以前改过的参数会继续生效，想还原就在**翻译**里点**恢复默认**。
- **设置 → 翻译 → 字幕识别**取代了**文字识别引擎**，可选**自动**、**更省资源（Windows OCR）**或**更准确（PP-OCRv6）**。
- **设置 → 检查与修复**可检查翻译、翻译加速、字幕识别和字幕匹配，先用电脑上已有的文件修复，仍缺文件时才询问是否下载。
- 本地翻译会实测这台电脑，在 CPU、GPU 和受支持的 NPU 之间选择。缺少加速组件时，**开始识别并同步**会提示一次。
- 字幕匹配上视频时，字幕条旁边会短暂显示片名和集数；暂时没匹配上、先由 AI 翻译屏幕文字时也会说明。之后在控制栏里随时能看到。
- 字幕条上不再有“字幕”或“AI”角标。由本地模型翻译，或者还不确定字幕文件对不对得上时，字幕是斜体，颜色稍暗；显示**已匹配**的同时变成正体。
- 框选靠近屏幕边缘时，**确认**和**取消**会留在屏幕内；停止同步后，工作室窗口也不会再每次变大一点，视频在另一块缩放不同的屏幕上时也一样。
- 不管**界面大小**选哪一档，应用内容都会留在窗口里。以前选**大**，设置按钮和一部分设置会被挤出窗口。窗口较矮时，首页现在可以滚动，开始按钮总能点到。
- 打开应用更快了，不再每次启动都重复两段等待。
- 回头再看同一部片，等待更少。30 分钟内查过的影片和剧集直接用已有结果；更早查过的会先显示上次的结果，同时查找新的；30 天内选过的字幕文件不用重新下载。
- 简体字幕文件可以跟上画面上的繁体字幕，反过来也可以。原文选了**简体中文**、字幕文件是繁体时，这次会话会按繁体识别屏幕上的字。
- 第一句对白够长、足以认出是哪个文件时，马上显示**已匹配**，不用再等第二句。
- 一句结束时，字幕条和文字一起消失，不会再留下一小条空的停在画面上。
- 在浏览器里跟着字幕文件看片时，画面静止但有声音，或者整段黑屏，字幕都会继续按时间走；一按暂停就停住，黑屏时暂停也一样。
- 网速慢时，只要还在收到数据，翻译模型就会继续下载，也能换到更快的或备用的下载源。设置里会显示大小和剩余时间。后面的步骤失败时，已下载的模型会保留。
- 没有字幕文件时，分两步出现的字幕会当成一句来翻译。前半句可能会先闪一下，整句译好就立刻换上。
- 没有字幕文件时，中英互译会让人名、地名前后译得一致。名字出现一两次后译名才定下来，所以头一两句仍可能不同。
- 没有字幕文件时，字幕旁边的台标或水印不会再在每次停顿时反复翻译，只在开头几句可能出现。
- 屏幕文字认错几个字时，实时翻译不会再让这一句和后面几句一直空着，也不会再把发给翻译模型的说明文字显示出来。
- 双语字幕文件里字幕组的署名、声明和网址，不再当成台词显示在字幕条上。
- 网站没有标明语言的字幕文件，不会再被当成英语，仍可以在列表里自己选。
- 应用更新和字幕匹配模型下载中断后会接着下，不用从头再来。更新时用进度条显示下载了多少。从 0.5.0 往后的更新开始生效。
- 字幕匹配要下载的文件从两个减到一个，因为匹配引擎已经随应用安装。连不上 Hugging Face 时，这个文件会改从备用下载源下载。
- 保存设置时断电或磁盘写满，不会再丢失字幕来源的密钥。
- 空闲五分钟后会释放翻译模型；用 CPU 翻译时，两句字幕之间占用的处理器更少。
- **设置 → 诊断 → 复制报告**可以复制最近一次会话的报告，其中不含任何字幕文字。
- 附带 Meowcal Core 0.3.9。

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
