import type { CSSProperties, JSX } from "react";
import { t } from "../../i18n";
import { FONT_PRESETS, loadFontScale } from "../../lib/font-scale";
import { overlayChanges, type PlateStyle, readStyle } from "../../lib/plate-style";
import { hasDefaultStyle, withDefaultStyle } from "../../lib/tuned-values";
import type { BackendConfig } from "../../lib/types";
import {
  BackgroundControl,
  OpacityControl,
  TextColorControl,
  TextSizeControl,
} from "../plate-style-controls";
import { Heading, SettingsGroup, Toggle } from "./settings-controls";
import type { SectionProps } from "./settings-draft";
import "./style-section.css";

export function StyleSection({
  draft,
  update,
  defaults,
}: SectionProps & { defaults: BackendConfig | null }): JSX.Element {
  const style = readStyle(draft.overlay);
  const change = (next: PlateStyle): void =>
    update((config) => ({
      ...config,
      overlay: { ...config.overlay, ...overlayChanges(style, next) },
    }));
  return (
    <>
      <Heading title={t("Subtitle style")} />
      <Preview overlay={draft.overlay} light={style.light} />
      <SettingsGroup>
        <div className="settings-row">
          <span className="settings-row-text">
            <strong>{t("Text size")}</strong>
          </span>
          <span className="settings-slider">
            <TextSizeControl style={style} onChange={change} />
          </span>
        </div>
        <fieldset className="settings-row">
          <legend className="settings-row-text">
            <strong>{t("Text color")}</strong>
          </legend>
          <span className="settings-colors">
            <TextColorControl style={style} onChange={change} />
          </span>
        </fieldset>
        <fieldset className="settings-row">
          <legend className="settings-row-text">
            <strong>{t("Background")}</strong>
          </legend>
          <span className="settings-segments">
            <BackgroundControl style={style} onChange={change} />
          </span>
        </fieldset>
        <div className="settings-row">
          <span className="settings-row-text">
            <strong>{t("Opacity")}</strong>
          </span>
          <span className="settings-slider">
            <OpacityControl style={style} onChange={change} />
          </span>
        </div>
      </SettingsGroup>
      <button
        type="button"
        className="settings-button style-reset"
        disabled={!defaults || hasDefaultStyle(draft, defaults)}
        onClick={() => defaults && update((config) => withDefaultStyle(config, defaults))}
      >
        {t("Restore default style")}
      </button>
      <SettingsGroup>
        <div className="settings-row">
          <Toggle
            checked={draft.overlay.showInScreenCapture === true}
            onChange={(showInScreenCapture) =>
              update((config) => ({
                ...config,
                overlay: { ...config.overlay, showInScreenCapture },
              }))
            }
            label={t("Show overlay in recordings and streams")}
          />
        </div>
      </SettingsGroup>
    </>
  );
}

/** The plate as overlay.css draws it, on a still picture. */
function Preview({
  overlay,
  light,
}: {
  overlay: BackendConfig["overlay"];
  light: boolean;
}): JSX.Element {
  const plate = {
    // The real plate does not grow with the interface size.
    zoom: 1 / FONT_PRESETS[loadFontScale()],
    "--plate-font": `"${overlay.fontFamily}"`,
    "--plate-font-size": `${overlay.fontSize}px`,
    "--plate-color": overlay.textColor,
    "--plate-bg": overlay.bgColor,
    "--plate-radius": `${overlay.radiusPx}px`,
    "--plate-padding": `${overlay.paddingPx}px`,
    "--plate-shadow": light ? "0 0 8px rgba(255, 255, 255, 0.6)" : undefined,
  } as CSSProperties;
  return (
    <div className="style-preview">
      <div className="style-preview-plate" style={plate}>
        {t("Subtitles look like this")}
      </div>
    </div>
  );
}
