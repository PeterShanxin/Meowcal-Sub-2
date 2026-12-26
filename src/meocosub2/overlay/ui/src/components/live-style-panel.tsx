import type { JSX } from "react";
import { useEffect, useRef, useState } from "react";
import { api } from "../hooks/use-api";
import { localizeError, t } from "../i18n";
import { overlayChanges, type PlateStyle, readStyle } from "../lib/plate-style";
import { store } from "../state/store";
import {
  BackgroundControl,
  OpacityControl,
  TextColorControl,
  TextSizeControl,
} from "./plate-style-controls";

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

  return (
    <div className="live-style">
      <div className="live-style-row">
        <span>{t("Text size")}</span>
        <TextSizeControl style={style} onChange={change} />
      </div>
      <fieldset className="live-style-row">
        <legend>{t("Text color")}</legend>
        <TextColorControl style={style} onChange={change} />
      </fieldset>
      <div className="live-style-row">
        <span>{t("Opacity")}</span>
        <OpacityControl style={style} onChange={change} />
      </div>
      <fieldset className="live-style-row">
        <legend>{t("Background")}</legend>
        <BackgroundControl style={style} onChange={change} />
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
