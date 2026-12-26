import type { JSX } from "react";
import { t } from "../../i18n";
import { RuntimeReport } from "./runtime-report";
import { Heading, SettingsGroup, Toggle } from "./settings-controls";
import type { SectionProps } from "./settings-draft";

export function DiagnosticsSection({ draft, update }: SectionProps): JSX.Element {
  return (
    <>
      <Heading title={t("Diagnostics")} />
      <SettingsGroup label={t("Session report")}>
        <RuntimeReport />
      </SettingsGroup>
      <SettingsGroup>
        <details className="settings-disclosure">
          <summary>{t("Developer options")}</summary>
          <Toggle
            checked={draft.debug.mode}
            onChange={(mode) =>
              update((config) => ({ ...config, debug: { ...config.debug, mode } }))
            }
            label={t(
              "Send per-capture OCR diagnostics, including recognized text, to developer tools",
            )}
          />
        </details>
      </SettingsGroup>
    </>
  );
}
