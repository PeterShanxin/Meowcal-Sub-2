import type { JSX } from "react";
import { useState, useSyncExternalStore } from "react";
import { type AppUpdateCheck, tauri } from "../../hooks/use-tauri";
import { localizeError, localizeMessage, t } from "../../i18n";
import { updateInstall } from "../../lib/app-updates";
import { UpdateProgress } from "../update-progress";

export function UpdatesSection(): JSX.Element {
  const [found, setFound] = useState<AppUpdateCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);
  const { update, installing, percent, error } = useSyncExternalStore(
    updateInstall.subscribe,
    updateInstall.get,
  );
  const status = update ?? found;
  const failure = checkError ?? error;

  const check = async (): Promise<void> => {
    setChecking(true);
    setFound(null);
    setCheckError(null);
    updateInstall.clear();
    try {
      const result = await tauri.checkAppUpdate();
      if (result) setFound(result);
    } catch (caught: unknown) {
      setCheckError(String(caught));
    } finally {
      setChecking(false);
    }
  };

  const available =
    status?.storeUpdateAvailable || status?.portableUpdateVersion || status?.availableVersion;
  const downloading = installing && !status?.storeUpdateAvailable && !status?.portableUpdateVersion;

  return (
    <section style={{ display: "grid", gap: 16 }}>
      <div>
        <h2 className="settings-title" style={{ marginBottom: 10 }}>
          {t("Updates")}
        </h2>
        <p style={{ color: "var(--text-muted)", fontSize: 13, margin: 0 }}>
          {t("The app checks for updates at most once a day when it opens.")}
        </p>
      </div>
      {status && (
        <p style={{ margin: 0, fontSize: 13 }}>
          {t("Version {version}.", { version: status.currentVersion })}{" "}
          {status.storeUpdateAvailable
            ? t("A Microsoft Store update is available.")
            : status.portableUpdateVersion
              ? t("Portable version {version} is available.", {
                  version: status.portableUpdateVersion,
                })
              : status.availableVersion
                ? t("Version {version} is ready to install.", {
                    version: status.portableUpdateVersion
                      ? t("Portable version {version} is available.", {
                          version: status.portableUpdateVersion,
                        })
                      : status.availableVersion,
                  })
                : status.enabled
                  ? t("You are up to date.")
                  : localizeMessage(status.reason ?? "")}
        </p>
      )}
      {failure && (
        <p style={{ margin: 0, fontSize: 13, color: "var(--danger-text)" }}>
          {localizeError(failure)}
        </p>
      )}
      {downloading ? (
        <div style={{ maxWidth: 360 }}>
          <UpdateProgress percent={percent} />
        </div>
      ) : (
        <div
          className="acceleration-actions"
          style={{ justifyContent: "flex-start", marginTop: 0 }}
        >
          <button type="button" disabled={checking || installing} onClick={() => void check()}>
            {checking ? t("Checking…") : t("Check for updates")}
          </button>
          {status && available && (
            <button
              type="button"
              className="acceleration-primary"
              disabled={checking || installing}
              onClick={() => void updateInstall.start(status)}
            >
              {status.storeUpdateAvailable
                ? t("Open Microsoft Store")
                : status.portableUpdateVersion
                  ? t("Open GitHub Releases")
                  : t("Install update")}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
