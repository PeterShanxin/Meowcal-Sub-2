import { describe, expect, it } from "vitest";
import { overlayChanges, readStyle, textColorIndex, withBackground } from "./plate-style";

const saved = { fontSize: 28, textColor: "#ffffff", bgColor: "rgba(0,0,0,0.75)" };

describe("plate style", () => {
  it("reads the saved style", () => {
    const style = readStyle(saved);
    expect(style).toEqual({ fontSize: 28, textColor: "#ffffff", light: false, opacity: 75 });
    expect(textColorIndex(style)).toBe(0);
  });

  it("changes only what the viewer changed", () => {
    const style = readStyle({ ...saved, textColor: "tomato", bgColor: "navy" });
    expect(textColorIndex(style)).toBe(-1);
    expect(overlayChanges(style, { ...style, fontSize: 36 })).toEqual({ fontSize: 36 });
    expect(overlayChanges(style, style)).toEqual({});
  });

  it("keeps the text readable on the other background, and finds the way back", () => {
    const dark = readStyle({ ...saved, textColor: "#FFE27A" });
    const light = withBackground(dark, true);
    const changes = overlayChanges(dark, light);
    expect(changes).toEqual({ textColor: "#5E4300", bgColor: "rgba(255,255,255,0.75)" });
    expect(readStyle({ ...saved, ...changes })).toEqual(light);
    expect(withBackground(light, false)).toEqual(dark);
  });

  it("reads a background that is off", () => {
    expect(readStyle({ ...saved, bgColor: "rgba(0, 0, 0, 0)" }).opacity).toBe(0);
    expect(readStyle({ ...saved, bgColor: "rgb(250, 250, 250)" })).toMatchObject({
      light: true,
      opacity: 100,
    });
  });
});
