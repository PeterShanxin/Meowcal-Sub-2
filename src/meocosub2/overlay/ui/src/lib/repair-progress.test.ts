import { afterEach, expect, it } from "vitest";
import { setUiLanguage } from "../i18n";
import { repairProgress } from "./repair-progress";

afterEach(() => setUiLanguage("system"));

it.each([
  ["Repair: runtime", "正在校验翻译引擎文件…"],
  ["Repair: model", "正在校验翻译模型…"],
  ["Repair: restore", "正在恢复翻译文件…"],
  ["Repair: acceleration", "正在校验翻译加速组件…"],
  ["Repair: restoreAcceleration", "正在恢复翻译加速组件…"],
  ["Repair: start", "正在启动翻译引擎…"],
  ["Repair: sample", "正在翻译测试样句…"],
  ["Repair: restart", "正在重启翻译引擎…"],
  ["Automatic trial: 2/4", "正在测试翻译性能 · 第 2/4 次"],
  ["Automatic: starting", "正在启动选定的翻译引擎…"],
  ["Checking OCR…", "正在检查字幕识别…"],
  ["Acceleration download reconnecting.", "正在重新连接…"],
])("clears numeric progress when the worker enters %s", (event, label) => {
  setUiLanguage("zh-CN");
  expect(repairProgress(event)).toEqual({ label });
});

it.each([
  ["Repair: model 35%", "Verifying the translation model · 35%", 35],
  ["Matching files: 3/4", "Verifying subtitle matching · 3/4 files", 75],
  [
    "Acceleration 2/3: 40% (ETA: 75s)",
    "Downloading acceleration part 2/3: 40% · About 2 min left",
    40,
  ],
  [
    "Model: 42% (ETA: 168s) [bytes:475730000]",
    "Downloading model: 475.7 MB (42%) · About 3 min left",
    42,
  ],
  ["Runtime: 100%", "Downloading engine: 100%", 100],
])("reports completion only within the named stage %s", (event, label, percent) => {
  setUiLanguage("en");
  expect(repairProgress(String(event))).toEqual({ label, percent });
});
