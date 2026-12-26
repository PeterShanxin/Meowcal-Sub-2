import type { JSX } from "react";
import { t } from "../i18n";
import {
  FONT_SIZE,
  type PlateStyle,
  TEXT_COLORS,
  textColorIndex,
  withBackground,
} from "../lib/plate-style";

interface Props {
  style: PlateStyle;
  onChange: (style: PlateStyle) => void;
}

/** The controls for the subtitle style, for the live controls and Settings to lay out. */
export function TextSizeControl({ style, onChange }: Props): JSX.Element {
  return (
    <>
      <input
        type="range"
        aria-label={t("Text size")}
        min={Math.min(FONT_SIZE.min, style.fontSize)}
        max={Math.max(FONT_SIZE.max, style.fontSize)}
        value={style.fontSize}
        onChange={(event) => onChange({ ...style, fontSize: Number(event.target.value) })}
      />
      <output>{style.fontSize}</output>
    </>
  );
}

export function TextColorControl({ style, onChange }: Props): JSX.Element {
  const chosen = textColorIndex(style);
  return (
    <>
      {TEXT_COLORS.map((color, index) => {
        const name = t(color.names[style.light ? 1 : 0]);
        const value = style.light ? color.light : color.dark;
        return (
          <button
            type="button"
            key={color.dark}
            className="plate-color"
            title={name}
            aria-label={name}
            aria-pressed={index === chosen}
            onClick={() => onChange({ ...style, textColor: value })}
          >
            <span style={{ background: value }} />
          </button>
        );
      })}
      {chosen < 0 && <span className="plate-color-custom">{t("Custom")}</span>}
    </>
  );
}

export function OpacityControl({ style, onChange }: Props): JSX.Element {
  return (
    <>
      <input
        type="range"
        aria-label={t("Opacity")}
        min={0}
        max={100}
        step={5}
        value={style.opacity}
        onChange={(event) => onChange({ ...style, opacity: Number(event.target.value) })}
      />
      <output>{style.opacity}%</output>
    </>
  );
}

export function BackgroundControl({ style, onChange }: Props): JSX.Element {
  return (
    <>
      {[false, true].map((light) => (
        <button
          type="button"
          key={String(light)}
          aria-pressed={style.light === light}
          onClick={() => onChange(withBackground(style, light))}
        >
          {light ? t("Light") : t("Dark")}
        </button>
      ))}
    </>
  );
}
