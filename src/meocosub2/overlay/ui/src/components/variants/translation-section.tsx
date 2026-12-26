import type { JSX } from "react";
import { t } from "../../i18n";
import { engineInstallProgress } from "../../lib/engine-install-progress";
import { hasTunedValues, withoutTunedValues } from "../../lib/tuned-values";
import type { BackendConfig, EngineStatus } from "../../lib/types";
import { useStore } from "../../state/store";
import { AccelerationSettings } from "../automatic-translation";
import { LanguagePicker } from "../language-picker";
import { Heading, SettingsGroup, SettingsRow, TextInput } from "./settings-controls";
import { chooseDraftLanguage, type SectionProps } from "./settings-draft";

type Reader = BackendConfig["capture"]["ocrEngine"];

const readerDetail = (reader: Reader): string =>
  ({
    auto: t("Picks a reader for your language"),
    windows: t("Uses less CPU and needs the Windows language pack"),
    ppOcrV6: t("Makes fewer reading mistakes and uses more CPU"),
  })[reader];

export function TranslationSection({
  open,
  draft,
  update,
  defaults,
  engine,
  onInstallEngine,
  refreshEngine,
  syncing,
}: SectionProps & {
  /** Settings stay mounted while closed; what they show of the engine is read afresh. */
  open: boolean;
  defaults: BackendConfig | null;
  engine: EngineStatus | null;
  onInstallEngine: () => void;
  refreshEngine: () => Promise<void>;
  syncing: boolean;
}): JSX.Element {
  const sources = useStore((state) => state.languages?.sources) ?? [];
  const { ocrEngine, ocrLanguage } = draft.capture;
  const customSource =
    sources.length > 0 && !sources.some((option) => option.code === draft.languages.source);
  const setCapture = (patch: Partial<BackendConfig["capture"]>): void =>
    update((config) => ({ ...config, capture: { ...config.capture, ...patch } }));
  const installing = engine?.phase === "installing";
  return (
    <>
      <Heading title={t("Translation")} />
      <SettingsGroup label={t("Languages")}>
        {(["source", "target"] as const).map((side) => (
          <SettingsRow
            key={side}
            label={side === "source" ? t("Source language") : t("Target language")}
            detail={
              syncing && side === "source" ? t("Stop sync to change languages here.") : undefined
            }
          >
            <LanguagePicker
              side={side}
              settings
              disabled={syncing}
              pair={draft.languages}
              onChoose={(code) =>
                update((config) => chooseDraftLanguage(config, sources, side, code))
              }
            />
          </SettingsRow>
        ))}
        {customSource && (
          <SettingsRow
            label={t("On-screen text language")}
            detail={t("The language tag to read your custom source with")}
          >
            <TextInput
              label={t("On-screen text language")}
              value={ocrLanguage}
              onChange={(tag) => setCapture({ ocrLanguage: tag })}
              placeholder="en-US"
            />
          </SettingsRow>
        )}
      </SettingsGroup>

      <SettingsGroup label={t("Reading on-screen subtitles")}>
        <SettingsRow
          label={t("Subtitle recognition")}
          detail={syncing ? t("Applies the next time you start") : readerDetail(ocrEngine)}
        >
          <select
            className="settings-select"
            aria-label={t("Subtitle recognition")}
            value={ocrEngine}
            onChange={(event) => setCapture({ ocrEngine: event.target.value as Reader })}
          >
            <option value="auto">{t("Automatic")}</option>
            <option value="windows">{t("Lighter (Windows OCR)")}</option>
            <option value="ppOcrV6">{t("More accurate (PP-OCRv6)")}</option>
          </select>
        </SettingsRow>
        {defaults && hasTunedValues(draft, defaults) && (
          <SettingsRow label={t("Technical values you changed are still in use")}>
            <button
              type="button"
              className="settings-button"
              onClick={() => update((config) => withoutTunedValues(config, defaults))}
            >
              {t("Restore defaults")}
            </button>
          </SettingsRow>
        )}
      </SettingsGroup>

      <SettingsGroup label={t("On-device AI translation")}>
        <SettingsRow label={t("Translation engine")}>
          <span className="settings-status" role={installing ? "status" : undefined}>
            {engine ? engineInstallProgress(engine.message) : t("Checking...")}
          </span>
          {(engine?.phase === "needsSetup" || engine?.phase === "failed") && (
            <button type="button" className="settings-button" onClick={onInstallEngine}>
              {engine.phase === "failed" ? t("Retry download") : t("Download engine")}
            </button>
          )}
          {installing && (
            <progress
              className="settings-progress"
              aria-label={t("Translation engine")}
              max={100}
              value={engine.installPercent}
            />
          )}
        </SettingsRow>
        {open && (
          <AccelerationSettings engine={engine} syncing={syncing} refreshEngine={refreshEngine} />
        )}
      </SettingsGroup>
    </>
  );
}
