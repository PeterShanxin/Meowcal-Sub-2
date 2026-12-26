/** The subtitle style as Settings and the live controls offer it.
 *
 * The configuration can hold any colour. What does not match a choice here is
 * left alone until the viewer picks something else.
 */
export interface PlateStyle {
  fontSize: number;
  textColor: string;
  light: boolean;
  /** How much of the background shows, from 0 to 100. */
  opacity: number;
}

export const FONT_SIZE = { min: 20, max: 48 };

/** Each text colour, on a dark and on a light background. */
export const TEXT_COLORS = [
  { dark: "#FFFFFF", light: "#101820", names: ["White", "Black"] },
  { dark: "#FFE27A", light: "#5E4300", names: ["Yellow", "Brown"] },
  { dark: "#8FE3F5", light: "#084B62", names: ["Light blue", "Dark blue"] },
  { dark: "#C9CDD4", light: "#434B57", names: ["Light gray", "Dark gray"] },
] as const;

export function readStyle(overlay: Record<string, unknown>): PlateStyle {
  const background = /^rgba?\(([^)]+)\)$/i.exec(String(overlay.bgColor ?? "").replace(/\s/g, ""));
  const [red = 0, green = 0, blue = 0, alpha = background ? 1 : 0.75] =
    background?.[1].split(",").map(Number) ?? [];
  const parts = [red, green, blue, alpha];
  const known = parts.every(Number.isFinite);
  return {
    fontSize: Number(overlay.fontSize) || 28,
    textColor: String(overlay.textColor ?? TEXT_COLORS[0].dark),
    light: known && red + green + blue > 382,
    opacity: known ? Math.round(Math.min(1, Math.max(0, alpha)) * 100) : 75,
  };
}

export function textColorIndex(style: PlateStyle): number {
  const tone = style.light ? "light" : "dark";
  return TEXT_COLORS.findIndex((color) => color[tone] === style.textColor.toUpperCase());
}

/** The same text colour, readable on the other background. */
export function withBackground(style: PlateStyle, light: boolean): PlateStyle {
  if (light === style.light) return style;
  const color = TEXT_COLORS[Math.max(0, textColorIndex(style))];
  return { ...style, light, textColor: light ? color.light : color.dark };
}

/** Only what changed, so a colour of the viewer's own survives a change of size. */
export function overlayChanges(from: PlateStyle, to: PlateStyle): Record<string, unknown> {
  const channel = to.light ? 255 : 0;
  return {
    ...(to.fontSize !== from.fontSize && { fontSize: to.fontSize }),
    ...(to.textColor !== from.textColor && { textColor: to.textColor }),
    ...((to.light !== from.light || to.opacity !== from.opacity) && {
      bgColor: `rgba(${channel},${channel},${channel},${to.opacity / 100})`,
    }),
  };
}
