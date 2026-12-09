import { afterEach, describe, expect, it } from "vitest";
import { setUiLanguage } from "../i18n";
import { engineInstallProgress } from "./engine-install-progress";

afterEach(() => setUiLanguage("system"));

describe("HY-MT download progress", () => {
  it.each([
    ["Model: 42%", "Downloading model: 42%", "正在下载模型：42%"],
    [
      "Model: 42% (ETA: 168s)",
      "Downloading model: 42% · About 3 min left",
      "正在下载模型：42% · 预计剩余 3 分钟",
    ],
    [
      "Model: 98% (ETA: 8s)",
      "Downloading model: 98% · About 8 sec left",
      "正在下载模型：98% · 预计剩余 8 秒",
    ],
    [
      "Model: 10% (ETA: 3600s)",
      "Downloading model: 10% · About 1 hr left",
      "正在下载模型：10% · 预计剩余 1 小时",
    ],
    ["Model download waiting for data.", "Waiting for download data…", "正在等待下载数据…"],
    ["Model download reconnecting.", "Reconnecting…", "正在重新连接…"],
    ["Verifying the HY-MT model...", "Verifying the model…", "正在校验模型…"],
    ["Downloading Tencent HY-MT...", "Downloading model…", "正在下载模型…"],
    [
      "Matching runtime: 20% (ETA: 85s)",
      "Downloading matching runtime: 20% · About 2 min left",
      "正在下载匹配运行时：20% · 预计剩余 2 分钟",
    ],
    ["Subtitle matching model: 45%", "Downloading matching model: 45%", "正在下载匹配模型：45%"],
    ["Runtime: 25%", "Downloading engine: 25%", "正在下载引擎：25%"],
    [
      "Acceleration: 42% (ETA: 168s)",
      "Downloading acceleration: 42% · About 3 min left",
      "正在下载加速组件：42% · 预计剩余 3 分钟",
    ],
    ["Acceleration: 42%", "Downloading acceleration: 42%", "正在下载加速组件：42%"],
    [
      "Acceleration 2/3: 42% (ETA: 55s)",
      "Downloading acceleration part 2/3: 42% · About 55 sec left",
      "正在下载加速组件第 2/3 部分：42% · 预计剩余 55 秒",
    ],
    ["Acceleration download waiting for data.", "Waiting for download data…", "正在等待下载数据…"],
    ["Acceleration download reconnecting.", "Reconnecting…", "正在重新连接…"],
    [
      "Checking Automatic translation performance...",
      "Checking Automatic translation performance...",
      "正在测试自动翻译性能…",
    ],
    ["ENGINE_UNAVAILABLE", "ENGINE_UNAVAILABLE", "ENGINE_UNAVAILABLE"],
  ])("renders %s in both languages", (message, english, chinese) => {
    setUiLanguage("en");
    expect(engineInstallProgress(message)).toBe(english);
    setUiLanguage("zh-CN");
    expect(engineInstallProgress(message)).toBe(chinese);
  });
});
