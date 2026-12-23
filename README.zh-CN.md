<p align="center">
  <img src="docs/assets/banner.zh-CN.svg" alt="Meowcal Sub 2 · 妙影2：让字幕说你的语言。" width="100%">
</p>

<p align="center">
  <img alt="Windows，支持 x64 和 ARM64" src="https://img.shields.io/badge/Windows-x64%20%7C%20ARM64-85838a?labelColor=25272d">
  <a href="LICENSE"><img alt="许可证：AGPL-3.0-only" src="https://img.shields.io/badge/license-AGPL--3.0--only-85838a?labelColor=25272d"></a>
</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9NH782JNLWJP">Microsoft Store</a> ·
  <a href="https://github.com/PeterShanxin/Meowcal-Sub-2/releases/latest">GitHub 下载</a> ·
  <a href="https://petershanxin.github.io/Meowcal-Sub/zh-CN/sub-2/">官网</a> ·
  <a href="README.md">English</a> ·
  <a href="docs/user-guide.zh-CN.md">用户指南</a> ·
  <a href="docs/developer-guide.md">从源代码构建（英文）</a>
</p>

妙影2（Meowcal Sub 2）是一款 Windows 桌面字幕工作室。它读取屏幕上的字幕区域，对照字幕文件跟上播放进度，并在一条始终置顶的字幕条中显示译文。找不到合适的译文时，它可以通过 [Meowcal Core](docs/MEOWCAL_CORE.md)（英文）在本机翻译。

## 功能

- 在一个工作室里搜索 **OpenSubtitles、SubDL 和 ASSRT**。
- 用文字识别（OCR）匹配播放器中显示的字幕，确定播放位置。
- 按译文文件给的时间换字幕。两句同时出现就一起显示，两句之间没人说话就留空。缺少译文时，可以采用原文文件自带的翻译，也可以在本机翻译。
- 从 v0.4.0 起，只有译文文件也可以跟播。应用先翻译画面上的几句对白，确认播到了哪里，再按译文的时间往下显示。
- 部分字幕已有译文时，可以在播放前补译缺失的行。从 v0.4.0 起，只有原文也可以先看。应用边播边译，整份译好后会从当前位置自动跟播。观看时可通过实时控制栏调整字幕时间。
- 准备时自动给字幕排序并删除完全重复的行；原始文件保持不变。
- 同步前可以编辑 SRT/WebVTT 的文字和时间，预览偏移校正，并在已准备的会话中直接使用修正后的副本。
- 没有字幕文件时可直接翻译屏幕字幕。主分支按识别顺序显示已确认的字幕，积压过多时跳过旧句。
- 在应用内选择捕获区域，调整字幕外观。
- 界面可以使用英文或简体中文。默认跟随 Windows 显示语言，也可以在设置中选择。

文字识别和匹配效果取决于视频、字幕版本、语言和所选区域。这是早期版本，无法保证每个播放器和每部作品都能匹配成功。受保护的视频画面可能无法截取。

### 字幕语言（尚未发布）

本地翻译支持 36 种目标语言和变体。蒙古语和哈萨克语暂不提供，等模型能稳定输出西里尔字母后再开放。翻译质量随原文和译文的语言组合而异。

简体中文、繁体中文、粤语、英语、日语、韩语、西班牙语、法语、德语、葡萄牙语、意大利语、荷兰语、捷克语、波兰语、土耳其语、越南语、马来语、印尼语、菲律宾语、俄语、乌克兰语、哈萨克语、蒙古语、阿拉伯语、波斯语、乌尔都语、维吾尔语、希伯来语、泰语、印地语、马拉地语、孟加拉语、古吉拉特语、泰米尔语、泰卢固语、高棉语、缅甸语、藏语。

## 其他 Meow 项目

| 应用 | 工作方式 |
| --- | --- |
| [Meowcal Sub · 妙影](https://github.com/PeterShanxin/Meowcal-Sub) | 用本地 OCR 和推理直接翻译屏幕上的字幕；日常使用不需要字幕文件或字幕来源密钥。 |
| **Meowcal Sub 2 · 妙影2** | 搜索字幕来源，对照原文字幕跟上播放，显示译文文件中的字幕；缺失的部分由本地翻译补上。 |
| [MeowWatch](https://github.com/PeterShanxin/MeowWatch) | 和朋友一起看视频，播放同步，并有悬浮聊天。 |

## 开始使用

在 Windows 11 或 Windows 10 22H2 上，可以通过 [Microsoft Store](https://apps.microsoft.com/detail/9NH782JNLWJP) 安装。商店自动匹配处理器架构，并管理应用更新。

也可以从 [GitHub 发布页](https://github.com/PeterShanxin/Meowcal-Sub-2/releases/latest) 下载安装包。Windows on ARM 选择 `arm64`，Intel/AMD 处理器的 Windows 选择 `x64`：

- **安装版：**`meowcal-sub-2-v*-windows-{arm64,x64}-setup.exe`。
- **便携版：**`meowcal-sub-2-v*-windows-{arm64,x64}-portable.zip`。请完整解压，然后打开文件夹中的 **Meowcal Sub 2.exe**。

各版本均包含 Python 后台和 Meowcal Core 可执行文件。模型在设置中安装。GitHub 发布页提供 SHA-256 校验和。v0.1.0 和 v0.2.0 需要手动安装，才能升级到第一个已签名的版本。GitHub 已签名安装版之后可以在应用内更新；便携版需要手动更新。Microsoft Store 版独立保存设置和应用数据。首次启动的设置方法见[用户指南](docs/user-guide.zh-CN.md)。

你需要 Windows 11 或 Windows 10 22H2，以及 Microsoft WebView2。使用 Windows OCR 时，还需要屏幕上那种语言的 Windows OCR 语言包。从 v0.3.0 起，PP-OCRv6 无需 Windows OCR 语言包即可识别英语、中文、日语、西班牙语、法语和德语。搜索字幕至少需要一个字幕来源的凭据：OpenSubtitles API 密钥、SubDL API 密钥或 ASSRT 令牌。各来源的可用性和下载额度以其服务为准。

打开**设置**，配置一个字幕来源和语言组合。搜索片名，选择原文和译文字幕，然后选择**开始识别并同步**。拖动鼠标框住播放器的字幕，选择**确认**。看完后，在实时控制栏中选择**停止同步**。

本地翻译通过 Meowcal Core 使用腾讯混元翻译模型 HY-MT1.5。设置中提供一次性下载，约 **1.1 GB**，另加运行时。不需要安装 Sub 1。即使没有安装翻译模型，也可以使用已准备的译文字幕，只是缺失的行无法补译。

使用支持下载估时的 Core 时，设置中会显示模型下载的预计剩余时间。

## 数据和网络

文字识别和翻译推理都在本机运行。搜索和下载字幕会连接已启用的字幕来源；可选的 TMDb 元数据、Google Fonts 以及引擎和模型的安装也会使用网络。配置、字幕文件和日志均保存在本机。Microsoft Store 版使用独立的应用包数据目录。普通日志使用 INFO 级别；只有明确开启详细模式时，才会记录详细的文字识别和字幕跟踪信息。日志中仍可能出现片名、错误信息等敏感内容，分享前请先删除。

工作室在 `127.0.0.1` 上提供本地页面，每次运行都需要访问令牌。这并不能隔离同一 Windows 账户下有访问权限的其他软件。详见[安全策略](SECURITY.md)（英文）。

**防诈骗提醒：** 不要执行 Issue 评论或私信中的未经核实的脚本，也不要安装非官方修复工具。详见[安全政策](SECURITY.md)。

## 文档

- [用户指南](docs/user-guide.zh-CN.md)：设置、观看流程、各项设置和故障排除。
- [播放时序图](docs/developer-guide.md#end-to-end-sequence)和[四种观看方式的流程图](docs/subtitle-fallback-design.md)（英文）。
- [开发者指南](docs/developer-guide.md)（英文）：从源代码搭建、运行模式、运行时约定、存储、发布和验证。
- [Meowcal Core](docs/MEOWCAL_CORE.md)（英文）：文字识别引擎、Core 协议和安装兼容性。
- 测试记录（英文）：[OCR 测量结果](docs/OCR_BENCHMARK.md)、[播放证据](docs/PLAYBACK_EVIDENCE.md)和[播放置信度校准](docs/PLAYING_CONFIDENCE_CALIBRATION.md)。

## 开发

应用由 Python 后台、React 工作室和 Tauri 外壳组成。搭建、构建和运行细节见[开发者指南](docs/developer-guide.md)（英文）。仓库的审查检查是：

```powershell
.\scripts\verify.ps1
```

这项检查覆盖代码和本地页面。原生文字识别、WebView2 渲染、捕获区域选择和字幕浮层位置仍需要在真实的 Windows 上运行验证。

## 许可证和贡献

妙影2 使用 **AGPL-3.0-only** 许可证，见 [LICENSE](LICENSE)。第三方组件和下载的模型各自保留原有许可证。贡献请遵循 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）和基于提交的[贡献者许可协议](CLA.md)（英文）。
