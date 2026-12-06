import type { AssetRepair } from "../../hooks/use-asset-repair";
import type { RepairComponent, RepairResult } from "../../hooks/use-api";
import { localizeError, localizeMessage, t } from "../../i18n";
import { engineInstallProgress } from "../../lib/engine-install-progress";
import type { EngineStatus } from "../../lib/types";
import "./repair-section.css";

type State = RepairResult["components"][RepairComponent]["state"];

export function RepairSection({
  engine,
  syncing,
  repair,
}: {
  engine: EngineStatus | null;
  syncing: boolean;
  repair: AssetRepair;
}): JSX.Element {
  const { report, working, requireTranslation, error, downloadAttempted, check } = repair;
  const names = {
    translation: t("Local translation"),
    acceleration: t("Translation acceleration"),
    ocr: t("Subtitle recognition"),
    matching: t("Subtitle matching"),
  };
  const states: Record<State, string> = {
    healthy: t("Verified"),
    restored: t("Repaired"),
    notInstalled: t("Optional · not installed"),
    needsDownload: t("Download needed"),
    failed: t("Check failed"),
  };
  const blocked = working || syncing || engine?.phase === "installing";
  const rows = Object.keys(names) as RepairComponent[];
  const needsFiles = rows.some(
    (key) =>
      key !== "ocr" &&
      (report?.components[key].state === "needsDownload" ||
        (downloadAttempted && report?.components[key].state === "failed")),
  );
  return (
    <section className="repair-section" aria-labelledby="repair-heading">
      <h2 id="repair-heading">{t("Check & Repair")}</h2>
      <p>
        {t(
          "Verify local files and restore damaged components from this device. You can review any downloads after the check.",
        )}
      </p>
      <div className="acceleration-actions">
        <button
          type="button"
          className="acceleration-primary"
          disabled={blocked}
          onClick={() => void check(false, false)}
        >
          {report ? t("Check again") : t("Check & Repair")}
        </button>
        {needsFiles && (
          <button
            type="button"
            disabled={blocked}
            onClick={() => void check(true, requireTranslation)}
          >
            {downloadAttempted ? t("Retry download") : t("Download and repair")}
          </button>
        )}
      </div>
      <div role="status">
        {working && (
          <p>
            {engine?.phase === "installing"
              ? engineInstallProgress(engine.message)
              : t("Checking local files…")}
          </p>
        )}
        {!working && report && (
          <p>
            {Object.values(report.components).some(
              (item) => item.state === "failed" || item.state === "needsDownload",
            )
              ? t("Some components need attention. See the results below.")
              : t("Check complete.")}
          </p>
        )}
        {syncing && <p>{t("Stop sync before checking local files.")}</p>}
      </div>
      {error && <p role="alert">{localizeError(error)}</p>}
      {report && (
        <dl className="repair-results" aria-live="polite">
          {rows.map((key) => {
            const item = report.components[key];
            return (
              <div key={key} data-state={item.state}>
                <dt>{names[key]}</dt>
                <dd>
                  <strong>{states[item.state]}</strong>
                  {item.detail && <small>{localizeMessage(item.detail)}</small>}
                  {key === "translation" && item.state === "notInstalled" && (
                    <button
                      type="button"
                      disabled={blocked}
                      onClick={() => void check(false, true)}
                    >
                      {t("Set up local translation")}
                    </button>
                  )}
                  {key === "ocr" && item.state === "needsDownload" && (
                    <button
                      type="button"
                      disabled={blocked}
                      onClick={() => void check(false, requireTranslation, report.ocrLanguage)}
                    >
                      {t("Install {language} OCR pack", { language: report.ocrLanguage })}
                    </button>
                  )}
                </dd>
              </div>
            );
          })}
        </dl>
      )}
    </section>
  );
}
