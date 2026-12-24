import type { JSX } from "react";
import { localizeMessage, t } from "../i18n";

/** The session's own warning, in one line that never covers the work. */
export function SourceHealthStrip({
  warning,
  compact,
  onRepair,
}: {
  warning: string;
  compact: boolean;
  onRepair: () => void;
}): JSX.Element | null {
  if (!warning) return null;
  const text = localizeMessage(warning);
  return (
    <div className="source-health-strip" data-compact={compact} aria-live="polite">
      <span className="source-health-text" title={text}>
        {text}
      </span>
      {warning.includes("Local translation is not installed.") && (
        <button className="source-health-button" type="button" onClick={onRepair}>
          {t("Check & Repair")}
        </button>
      )}
    </div>
  );
}
