import type { JSX } from "react";
import { localizeMessage, t } from "../i18n";
import type { BackendConfig } from "../lib/types";

interface SourceNotice {
  id: string;
  label: string;
  detail: string;
  tone: "warn" | "info";
}

export function SourceHealthStrip({
  notices,
  compact,
  onOpenSettings,
  onRepair,
}: {
  notices: SourceNotice[];
  onRepair: () => void;
  compact: boolean;
  onOpenSettings: () => void;
}): JSX.Element {
  const translationWarning = notices[0].id === "translation-warning";
  return (
    <div className="source-health-strip" data-compact={compact} aria-live="polite">
      <span className="source-health-text" title={notices[0].detail || notices[0].label}>
        {notices[0].detail || notices[0].label}
      </span>
      {notices.length > 1 && <span className="source-health-count">+{notices.length - 1}</span>}
      {notices.some((notice) => notice.id !== "screen-script") && (
        <button
          className="source-health-button"
          type="button"
          onClick={translationWarning ? onRepair : onOpenSettings}
          aria-label={translationWarning ? t("Check & Repair") : t("Open subtitle source settings")}
        >
          {translationWarning ? t("Check & Repair") : t("Set up sources")}
        </button>
      )}
    </div>
  );
}

export function buildSourceNotices(config: BackendConfig | null, warning: string): SourceNotice[] {
  const notices: SourceNotice[] = [];
  if (!config) return notices;
  const sources = config.subtitleSources;
  if (sources.opensubtitles.enabled && !sources.opensubtitles.apiKey) {
    notices.push({
      id: "opensubtitles-key",
      label: t("OpenSubtitles key missing"),
      detail: t("OpenSubtitles is enabled but skipped until an API key is saved."),
      tone: "warn",
    });
  }
  if (sources.subdl.enabled && !sources.subdl.apiKey) {
    notices.push({
      id: "subdl-key",
      label: t("SubDL key missing"),
      detail: t("SubDL is enabled but skipped until an API key is saved."),
      tone: "warn",
    });
  }
  if (sources.assrt.enabled && !sources.assrt.token) {
    notices.push({
      id: "assrt-token",
      label: t("ASSRT token missing"),
      detail: t("ASSRT is skipped; Chinese subtitle coverage can be thin."),
      tone: "warn",
    });
  }
  if (countEnabledSources(config) === 0) {
    notices.unshift({
      id: "no-source",
      label: t("No subtitle source ready"),
      detail: t("Enable a source and save its key or token before searching."),
      tone: "warn",
    });
  }
  // The strip shows one notice; the session's own warning is the current one.
  const detail = localizeMessage(warning.trim());
  if (detail)
    notices.unshift({
      id: warning.includes("Local translation is not installed.")
        ? "translation-warning"
        : warning.endsWith("so the screen is read as Traditional Chinese too.")
          ? "screen-script"
          : "backend-warning",
      label: t("Warning"),
      detail,
      tone: "info",
    });
  return notices;
}

export function countEnabledSources(config: BackendConfig | null): number {
  if (!config) return 0;
  const s = config.subtitleSources;
  let n = 0;
  if (s.opensubtitles.enabled && s.opensubtitles.apiKey) n++;
  if (s.subdl.enabled && s.subdl.apiKey) n++;
  if (s.assrt.enabled && s.assrt.token) n++;
  return n;
}
