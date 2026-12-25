import type { JSX } from "react";
import { useEffect, useRef, useState } from "react";
import { api } from "../hooks/use-api";
import { localizeError, t } from "../i18n";
import {
  FONT_SIZE,
  overlayChanges,
  type PlateStyle,
  readStyle,
  TEXT_COLORS,
  textColorIndex,
  withBackground,
} from "../lib/plate-style";
import { store } from "../state/store";

// Long enough that a drag along a slider is saved once, where it ended.
const SAVE_AFTER_MS = 350;

/** The subtitle style, shown on the real plate while it is being chosen. */
export function StylePanel({
  onOpenSettings,
  onResetPlate,
}: {
  onOpenSettings: () => void;
  /** Only when the viewer has moved the plate. */
  onResetPlate?: () => void;
}): JSX.Element {
  const [style, setStyle] = useState(() => readStyle(store.get().config?.overlay ?? {}));
  const [error, setError] = useState("");
  const { current: writer } = useRef(new StyleWriter(style, setError));

  // Between lines the plate is empty, so it shows a sample while this is open.
  useEffect(() => {
    writer.open();
    return () => writer.close();
  }, [writer]);

  const change = (next: PlateStyle): void => {
    setStyle(next);
    writer.change(next);
  };
  const chosen = textColorIndex(style);

  return (
    <div className="live-style">
      <label className="live-style-row">
        <span>{t("Text size")}</span>
        <input
          type="range"
          min={Math.min(FONT_SIZE.min, style.fontSize)}
          max={Math.max(FONT_SIZE.max, style.fontSize)}
          value={style.fontSize}
          onChange={(event) => change({ ...style, fontSize: Number(event.target.value) })}
        />
        <output>{style.fontSize}</output>
      </label>
      <fieldset className="live-style-row">
        <legend>{t("Text color")}</legend>
        {TEXT_COLORS.map((color, index) => {
          const name = t(color.names[style.light ? 1 : 0]);
          const value = style.light ? color.light : color.dark;
          return (
            <button
              type="button"
              key={color.dark}
              className="live-style-color"
              title={name}
              aria-label={name}
              aria-pressed={index === chosen}
              onClick={() => change({ ...style, textColor: value })}
            >
              <span style={{ background: value }} />
            </button>
          );
        })}
        {chosen < 0 && <span className="live-style-custom">{t("Custom")}</span>}
      </fieldset>
      <label className="live-style-row">
        <span>{t("Opacity")}</span>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          value={style.opacity}
          onChange={(event) => change({ ...style, opacity: Number(event.target.value) })}
        />
        <output>{style.opacity}%</output>
      </label>
      <fieldset className="live-style-row">
        <legend>{t("Background")}</legend>
        {[false, true].map((light) => (
          <button
            type="button"
            key={String(light)}
            aria-pressed={style.light === light}
            onClick={() => change(withBackground(style, light))}
          >
            {light ? t("Light") : t("Dark")}
          </button>
        ))}
      </fieldset>
      <div className="live-style-row">
        {onResetPlate && (
          <button type="button" className="live-style-reset" onClick={onResetPlate}>
            {t("Reset position")}
          </button>
        )}
        <p role="status" className="live-panel-note" title={error && localizeError(error)}>
          {error && localizeError(error)}
        </p>
      </div>
      <button type="button" className="live-style-more" onClick={onOpenSettings}>
        {t("More settings")}
      </button>
    </div>
  );
}

/** Sends one change at a time, always the latest: a drag makes more than it needs. */
class StyleWriter {
  private wanted: PlateStyle;
  private shown: PlateStyle;
  private queue: Promise<void> = Promise.resolve();
  private timer = 0;

  constructor(
    private saved: PlateStyle,
    private readonly onError: (message: string) => void,
  ) {
    this.wanted = saved;
    this.shown = saved;
  }

  open(): void {
    this.run(() => this.preview(true));
  }

  close(): void {
    window.clearTimeout(this.timer);
    this.run(() => this.save());
    this.run(() => this.preview(false));
  }

  change(style: PlateStyle): void {
    this.wanted = style;
    this.run(async () => {
      if (this.shown !== this.wanted) await this.preview(true);
    });
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.run(() => this.save()), SAVE_AFTER_MS);
  }

  private async preview(sample: boolean): Promise<void> {
    this.shown = this.wanted;
    await api.previewStyle(overlayChanges(this.saved, this.shown), sample);
  }

  private async save(): Promise<void> {
    const style = this.wanted;
    const overlay = overlayChanges(this.saved, style);
    if (Object.keys(overlay).length === 0) return;
    store.set({ config: await api.putConfig({ overlay }) });
    this.saved = style;
    this.onError("");
  }

  private run(step: () => Promise<void>): void {
    this.queue = this.queue
      .then(step)
      .catch((error: unknown) =>
        this.onError(error instanceof Error ? error.message : String(error)),
      );
  }
}
