import { describe, expect, it } from "vitest";
import {
  hasDefaultStyle,
  hasTunedValues,
  withDefaultStyle,
  withoutTunedValues,
} from "./tuned-values";
import type { BackendConfig } from "./types";

const defaults = {
  subtitleSources: {
    opensubtitles: { enabled: true, apiKey: "", enableOrgFallback: false },
    subdl: { enabled: true, apiKey: "" },
  },
  languages: { source: "en", target: "zh" },
  capture: { region: [], intervalMs: 250, ocrLanguage: "en-US", ocrEngine: "auto" },
  matching: { fuzzyThreshold: 65, windowSize: 30, windowBackward: 5 },
  translation: { timeoutS: 30 },
  overlay: {
    port: 8765,
    showInScreenCapture: false,
    fontSize: 28,
    fontFamily: "Aptos",
    radiusPx: 28,
  },
} as unknown as BackendConfig;

const saved: BackendConfig = {
  ...defaults,
  subtitleSources: {
    ...defaults.subtitleSources,
    opensubtitles: { ...defaults.subtitleSources.opensubtitles, apiKey: "kept" },
  },
  capture: { ...defaults.capture, region: [1, 2, 3, 4], ocrEngine: "windows" },
  overlay: { ...defaults.overlay, port: 9000, showInScreenCapture: true },
};

describe("values without a control", () => {
  it("does not count keys, the reader, the region or the port as tuned", () => {
    expect(hasTunedValues(saved, defaults)).toBe(false);
    expect(hasDefaultStyle(saved, defaults)).toBe(true);
  });

  it.each<[string, Partial<BackendConfig>]>([
    ["interval", { capture: { ...saved.capture, intervalMs: 400 } }],
    ["threshold", { matching: { ...saved.matching, fuzzyThreshold: 70 } }],
    ["window behind", { matching: { ...saved.matching, windowBackward: 9 } }],
    ["timeout", { translation: { timeoutS: 5 } }],
    [
      "alternative title search",
      {
        subtitleSources: {
          ...saved.subtitleSources,
          opensubtitles: { ...saved.subtitleSources.opensubtitles, enableOrgFallback: true },
        },
      },
    ],
  ])("finds a changed %s and restores only that", (_, change) => {
    const tuned = { ...saved, ...change };
    expect(hasTunedValues(tuned, defaults)).toBe(true);
    expect(withoutTunedValues(tuned, defaults)).toEqual(saved);
  });

  it("restores the whole style but keeps the port and the overlay in recordings", () => {
    const styled = { ...saved, overlay: { ...saved.overlay, fontSize: 40, radiusPx: 4 } };
    expect(hasDefaultStyle(styled, defaults)).toBe(false);
    expect(withDefaultStyle(styled, defaults)).toEqual(saved);
  });
});
