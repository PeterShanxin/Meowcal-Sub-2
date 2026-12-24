import type { JSX } from "react";
import type { SourceFailure } from "../hooks/use-api";
import { dismissNotice } from "../hooks/use-notices";
import { useScreenTranslationLabel } from "../hooks/use-screen-translation";
import { localizeError, localizeMessage, t } from "../i18n";
import type { SiteId } from "../lib/subtitle-sites";
import { useStore } from "../state/store";
import { EngineDownload } from "./source-setup/engine-download";
import { FailureDetail } from "./source-setup/failure-detail";
import "./source-setup/source-setup.css";

const refusedKey = (failures: SourceFailure[]): SourceFailure | undefined =>
  failures.find(({ kind }) => kind === "key");

/** Asking again cannot change these: the viewer has to do something first. */
const FINAL: ReadonlySet<SourceFailure["kind"]> = new Set([
  "key",
  "limit",
  "short",
  "missing",
  "damaged",
]);

/** The one place a failed action says so; without it every failure was silent. */
export function PaletteNotice({
  message,
  failures,
  onRetry,
  onRepair,
  onCheckKey,
  onTranslateScreen,
}: {
  message: string;
  /** The subtitle sites the message is about, when it is about any. */
  failures: SourceFailure[];
  onRetry: (() => void) | null;
  onRepair: (() => void) | null;
  onCheckKey: (site: SiteId) => void;
  /** Null while the palette already offers it. */
  onTranslateScreen: (() => void) | null;
}): JSX.Element | null {
  const translateLabel = useScreenTranslationLabel();
  if (!message) return null;
  const refused = refusedKey(failures);
  const retry =
    failures.length === 0 || failures.some(({ kind }) => !FINAL.has(kind)) ? onRetry : null;
  return (
    <div className="palette-error" role="alert">
      <span className="palette-error-mark" aria-hidden>
        !
      </span>
      <div className="palette-error-text">
        {failures.length === 0
          ? localizeError(message)
          : failures.map((failure) => (
              <div key={failure.site} className="palette-failure">
                <p>{localizeMessage(failure.message)}</p>
                <FailureDetail detail={failure.detail} />
              </div>
            ))}
      </div>
      <div className="palette-error-actions">
        {onRepair ? (
          <button className="palette-error-action" type="button" onClick={onRepair}>
            {t("Check & Repair")}
          </button>
        ) : (
          retry && (
            <button className="palette-error-action" type="button" onClick={retry}>
              {t("Try again")}
            </button>
          )
        )}
        {refused && (
          <button
            className="palette-error-action"
            type="button"
            onClick={() => onCheckKey(refused.site)}
          >
            {t("Check your key")}
          </button>
        )}
        {failures.length > 0 && onTranslateScreen && (
          <button className="palette-error-action" type="button" onClick={onTranslateScreen}>
            {translateLabel}
          </button>
        )}
      </div>
      <button
        className="palette-error-dismiss"
        type="button"
        onClick={dismissNotice}
        aria-label={t("Dismiss this message")}
      >
        ×
      </button>
    </div>
  );
}

/** What goes on besides the results, below them: sites that failed, or a download. */
export function SourceRemarks({
  failures,
  onCheckKey,
}: {
  failures: SourceFailure[];
  onCheckKey: (site: SiteId) => void;
}): JSX.Element | null {
  const awaitingEngine = useStore((state) => state.awaitingEngine);
  if (awaitingEngine) return <EngineDownload />;
  if (failures.length === 0) return null;
  const refused = refusedKey(failures);
  return (
    <div className="source-remarks" role="status">
      <div>
        {failures.map(({ site, message }) => (
          <p key={site}>{localizeMessage(message)}</p>
        ))}
      </div>
      {refused && (
        <button
          className="palette-error-action"
          type="button"
          onClick={() => onCheckKey(refused.site)}
        >
          {t("Check your key")}
        </button>
      )}
    </div>
  );
}
