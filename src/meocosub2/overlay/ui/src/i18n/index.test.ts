import { displayName } from "./language-names";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getLocale,
  localizeError,
  localizeMessage,
  normalizePreference,
  resolveLocale,
  setUiLanguage,
  subscribeLocale,
  t,
} from "./index";

afterEach(() => setUiLanguage("en"));

describe("interface language", () => {
  it("follows a Chinese display language unless a language was chosen", () => {
    expect(resolveLocale("system", ["zh-TW", "en"])).toBe("zh-CN");
    expect(resolveLocale("system", ["zh"])).toBe("zh-CN");
    expect(resolveLocale("system", ["en-SG", "zh-CN"])).toBe("en");
    expect(resolveLocale("system", [])).toBe("en");
    expect(resolveLocale("en", ["zh-CN"])).toBe("en");
    expect(resolveLocale("zh-CN", ["en-US"])).toBe("zh-CN");
  });

  it("treats an unknown saved value as following the system", () => {
    expect(normalizePreference("zh-CN")).toBe("zh-CN");
    expect(normalizePreference("fr")).toBe("system");
    expect(normalizePreference(undefined)).toBe("system");
  });

  it("switches live and tells subscribers once per change", () => {
    const listener = vi.fn();
    const stop = subscribeLocale(listener);
    setUiLanguage("zh-CN");
    setUiLanguage("zh-CN");
    expect(getLocale()).toBe("zh-CN");
    expect(listener).toHaveBeenCalledTimes(1);
    expect(t("Settings")).toBe("设置");
    setUiLanguage("en");
    expect(t("Settings")).toBe("Settings");
    stop();
    setUiLanguage("zh-CN");
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it("fills named values in either language", () => {
    expect(t("Subtitle sites: {count}", { count: 3 })).toBe("Subtitle sites: 3");
    setUiLanguage("zh-CN");
    expect(t("Subtitle sites: {count}", { count: 3 })).toBe("字幕网站：3");
  });
});

describe("backend messages", () => {
  it("are shown as written in English", () => {
    expect(localizeMessage("Session prepared.")).toBe("Session prepared.");
    expect(localizeError("Provider exploded.")).toBe("Provider exploded.");
  });

  it("translate whole, by template, and inside a template's values", () => {
    setUiLanguage("zh-CN");
    expect(localizeMessage("Session prepared.")).toBe("会话已准备好。");
    expect(localizeMessage("Meowcal cannot read the file from SubDL. Pick another one.")).toBe(
      "无法读取来自 SubDL 的文件，请选择其他字幕。",
    );
    expect(localizeMessage("Export blocked: Cue 4 has an empty body.")).toBe(
      "无法导出：第 4 条字幕没有文字。",
    );
  });

  it("translate joined warnings only when every sentence is known", () => {
    setUiLanguage("zh-CN");
    expect(
      localizeMessage(
        "PP-OCRv6 is unavailable. Using Windows OCR. ASSRT is disabled, so Chinese subtitle coverage may be thin.",
      ),
    ).toBe("PP-OCRv6 不可用，改用 Windows OCR。ASSRT 已停用，中文字幕可能较少。");
    expect(
      localizeMessage(
        "SubDL is taking too long to answer. Try again in a few minutes. ASSRT has a problem on its side, not on yours. Try again later.",
      ),
    ).toBe("SubDL 长时间没有回应，请几分钟后重试。ASSRT 服务异常，与你的设置无关，请稍后重试。");
    const mixed = "Session prepared. Something nobody catalogued.";
    expect(localizeMessage(mixed)).toBe(mixed);
  });

  it("keep an unknown failure readable as a detail", () => {
    setUiLanguage("zh-CN");
    expect(localizeError("Provider exploded.")).toBe("出现问题。详细信息：Provider exploded.");
    expect(localizeError("设置已保存。")).toBe("设置已保存。");
  });
});

it("names subtitle languages in the interface language and uses Core's name for an unknown tag", () => {
  setUiLanguage("zh-CN");
  expect(displayName("id", "Indonesian")).toBe("印度尼西亚语");
  expect(displayName("qaa", "Local language")).toBe("Local language");
  expect(displayName("zh-Hant", "Chinese (Traditional)", "en")).toBe("Traditional Chinese");
});
