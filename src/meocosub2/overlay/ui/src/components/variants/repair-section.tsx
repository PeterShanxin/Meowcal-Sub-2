import type { JSX } from "react";
import { useEffect, useState } from "react";
import type { AssetRepair } from "../../hooks/use-asset-repair";
import type { RepairComponent, RepairResult } from "../../hooks/use-api";
import { localizeError, localizeMessage, t } from "../../i18n";
import { downloadSize } from "../../lib/engine-install-progress";
import { repairProgress } from "../../lib/repair-progress";
import type { EngineStatus } from "../../lib/types";
import "./repair-section.css";

type State = RepairResult["components"][RepairComponent]["state"];

function RunningCheck({ startedAt, message }: { startedAt: number; message: string }): JSX.Element {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(performance.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const { label, percent } = repairProgress(message);
  return (
    <div className="repair-running">
      <div className="repair-current" role="status">
        <span className="repair-spinner" aria-hidden="true" />
        {label}
      </div>
      <small>{t("Elapsed {time}", { time })}</small>
      {percent !== undefined && <progress aria-label={label} max={100} value={percent} />}
    </div>
  );
}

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
  const findings = report?.components ?? repair.progress?.completed;
  const needsFiles = rows.some(
    (key) =>
      key !== "ocr" &&
      (report?.components[key].state === "needsDownload" ||
        (downloadAttempted && report?.components[key].state === "failed")),
  );
  return (
    <section className="repair-section" aria-labelledby="repair-heading">
      <h2 id="repair-heading" className="settings-title">
        {t("Check & Repair")}
      </h2>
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
      {repair.startedAt !== undefined && (
        <RunningCheck
          startedAt={repair.startedAt}
          message={repair.progress?.message ?? "Checking local files…"}
        />
      )}
      <div role="status">
        {!working && report && (
          <p>
            {repair.accelerationError ||
            Object.values(report.components).some(
              (item) => item.state === "failed" || item.state === "needsDownload",
            )
              ? t("Some components need attention. See the results below.")
              : t("Check complete.")}
          </p>
        )}
        {syncing && <p>{t("Stop sync before checking local files.")}</p>}
      </div>
      {error && <p role="alert">{localizeError(error)}</p>}
      {findings && (
        <dl className="repair-results" aria-live="polite">
          {rows.map((key) => {
            const item = findings[key];
            if (!item) return null;
            return (
              <div key={key} data-state={item.state}>
                <dt>{names[key]}</dt>
                <dd>
                  <strong>{states[item.state]}</strong>
                  {item.detail && <small>{localizeMessage(item.detail)}</small>}
                  {key === "acceleration" && repair.accelerationError && (
                    <small role="alert">{localizeError(repair.accelerationError)}</small>
                  )}
                  {report &&
                    key === "acceleration" &&
                    item.state === "notInstalled" &&
                    !engine?.cpuLocked &&
                    repair.accelerationBytes !== undefined && (
                      <button
                        type="button"
                        disabled={blocked}
                        onClick={() => void repair.installAcceleration()}
                      >
                        {repair.accelerationError
                          ? t("Retry acceleration download ({size})", {
                              size: downloadSize(repair.accelerationBytes),
                            })
                          : t("Download acceleration ({size})", {
                              size: downloadSize(repair.accelerationBytes),
                            })}
                      </button>
                    )}
                  {report && key === "translation" && item.state === "notInstalled" && (
                    <button
                      type="button"
                      disabled={blocked}
                      onClick={() => void check(false, true)}
                    >
                      {t("Set up local translation")}
                    </button>
                  )}
                  {report && key === "ocr" && item.state === "needsDownload" && (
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
