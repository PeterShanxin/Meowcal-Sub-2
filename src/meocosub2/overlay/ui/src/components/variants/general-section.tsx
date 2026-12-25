import { type JSX, useState } from "react";
import { api } from "../../hooks/use-api";
import {
  getUiLanguage,
  localizeError,
  normalizePreference,
  setUiLanguage,
  t,
  type UiLanguage,
} from "../../i18n";
import {
  FONT_PRESETS,
  type FontPresetName,
  loadFontScale,
  presetLabel,
  setFontScale,
} from "../../lib/font-scale";
import { Heading, SettingsGroup, SettingsRow } from "./settings-controls";

/** Applies at once and is saved straight away. */
export function GeneralSection(): JSX.Element {
  return (
    <>
      <Heading title={t("General")} />
      <SettingsGroup>
        <LanguageRow />
        <SizeRow />
      </SettingsGroup>
    </>
  );
}

function LanguageRow(): JSX.Element {
  const [language, setLanguage] = useState<UiLanguage>(getUiLanguage);
  const [error, setError] = useState<string>();
  const choose = async (next: UiLanguage): Promise<void> => {
    const previous = language;
    setLanguage(next);
    setUiLanguage(next);
    setError(undefined);
    try {
      await api.putConfig({ ui: { language: next } });
    } catch (err: unknown) {
      setLanguage(previous);
      setUiLanguage(previous);
      setError(err instanceof Error ? localizeError(err.message) : t("Save failed"));
    }
  };
  return (
    <SettingsRow label={t("Interface language")} detail={error}>
      <select
        className="settings-select"
        aria-label={t("Interface language")}
        value={language}
        onChange={(event) => void choose(normalizePreference(event.target.value))}
      >
        <option value="system">{t("System")}</option>
        <option value="en">English</option>
        <option value="zh-CN">简体中文</option>
      </select>
    </SettingsRow>
  );
}

function SizeRow(): JSX.Element {
  const [active, setActive] = useState<FontPresetName>(loadFontScale);
  return (
    <SettingsRow label={t("Interface size")}>
      <div className="settings-segments">
        {(Object.keys(FONT_PRESETS) as FontPresetName[]).map((name) => (
          <button
            type="button"
            key={name}
            aria-pressed={active === name}
            onClick={() => {
              setFontScale(name);
              setActive(name);
            }}
          >
            {presetLabel(name)}
          </button>
        ))}
      </div>
    </SettingsRow>
  );
}
