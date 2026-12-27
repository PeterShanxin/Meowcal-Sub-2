# Security policy

## Reporting a vulnerability

Report privately through
[GitHub private vulnerability reporting](https://github.com/PeterShanxin/Meowcal-Sub-2/security/advisories/new).
If the form is unavailable, email the maintainer at **shanxin@u.nus.edu**.
Do not open a public issue for an undisclosed vulnerability.

Include the affected version, Windows architecture, reproduction steps, and
the impact you observed. Use synthetic text and images. Do not include source
credentials, the studio access token, captured dialogue, viewing screenshots,
or unredacted logs. There is no bug bounty or guaranteed response time.

## Sensitive data and boundaries

- Screen captures, OCR results, translations, and downloaded subtitle files
  may contain private or copyrighted material.
- Provider credentials are stored in plaintext TOML in the user's application
  profile. The per-run studio token is also stored there. Normal logs use INFO;
  explicit verbose mode adds OCR/subtitle traces. Titles, errors, and sensitive
  details can remain in normal logs.
- Runtime and model download URLs, hashes, release credentials, and build
  workflows are part of the supply chain.

The studio binds to loopback and checks a per-run token and request origin.
These controls restrict unauthenticated requests and foreign web pages; they
do not isolate the app from software running with access to the same Windows
user profile. Do not expose the studio port through a proxy or port forward.

Translation inference runs locally. Subtitle searches, downloads, optional
TMDb metadata, Google Fonts, and model/runtime installation use network services.

## Support impersonation and scams / 假冒技术支持与诈骗

Issue comments and private messages can impersonate maintainers. Do not run
scripts or commands from unverified support links, install unofficial repair
tools, disable security protections, or share passwords, API keys, access
tokens, or unredacted diagnostics. Verify support instructions in the official
repository before acting. Get application downloads from the official website,
this repository's Releases, or its Microsoft Store listing, where available.
Normal bug reports and feature requests are welcome in Issues. If you see a
suspicious comment, use its GitHub **Report content** menu when available, or
[contact GitHub Support](https://support.github.com/contact). If you already ran
an unknown script, stop using the affected device for sensitive activity and
seek security assistance.

Issue 评论和私信可能假冒维护者。不要执行未经核实的技术支持链接中的脚本或命令、
安装非官方修复工具、关闭安全防护，或提供密码、API Key、访问令牌和未脱敏诊断信息。
操作前请通过官方仓库核实支持说明。应用请从官网、本仓库 Releases 或可用的微软商店
页面获取。普通故障和功能建议仍欢迎通过 Issue 反馈。如遇可疑评论，请使用该评论的
GitHub **Report content（举报内容）** 菜单（如可用），或联系
[GitHub Support](https://support.github.com/contact)。如果已经执行未知脚本，
请停止在受影响设备上进行敏感操作，并寻求安全协助。

## Supported versions

Security fixes target the latest
[release](https://github.com/PeterShanxin/Meowcal-Sub-2/releases) and `main`.
Older packaged versions are not separately maintained.
