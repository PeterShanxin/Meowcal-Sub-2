import { type JSX, useEffect, useState, useSyncExternalStore } from "react";
import { type AppUpdateCheck, isTauri, tauri } from "../hooks/use-tauri";
import { localizeError, t } from "../i18n";
import { updateInstall } from "../lib/app-updates";
import { UpdateProgress } from "./update-progress";

export function UpdatePrompt({ visible }: { visible: boolean }): JSX.Element | null {
  const [found, setFound] = useState<AppUpdateCheck | null>(null);
  const { update, installing, percent, error } = useSyncExternalStore(
    updateInstall.subscribe,
    updateInstall.get,
  );

  useEffect(() => {
    if (!isTauri()) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void tauri
        .checkAppUpdate(true)
        .then((result) => {
          if (!cancelled) setFound(result);
        })
        .catch(() => undefined);
    }, 2000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, []);

  const status = update ?? found;
  if (
    !visible ||
    !status ||
    !(status.storeUpdateAvailable || status.portableUpdateVersion || status.availableVersion)
  )
    return null;
  const store = status.storeUpdateAvailable;
  const portable = status.portableUpdateVersion;

  const dismiss = (): void => {
    setFound(null);
    updateInstall.clear();
  };
  const install = async (): Promise<void> => {
    if ((await updateInstall.start(status)) && (store || portable)) dismiss();
  };

  return (
    <aside
      aria-label={t("App update")}
      style={{
        position: "absolute",
        bottom: 20,
        right: 20,
        zIndex: 32,
        width: "min(360px, calc(var(--view-width) - 40px))",
        padding: 16,
        borderRadius: 10,
        border: "1px solid var(--accent-ring)",
        background: "#1e1e27",
        boxShadow: "0 16px 40px rgba(0,0,0,0.35)",
      }}
    >
      <div role="status" style={{ fontWeight: 700 }}>
        {store
          ? t("A Microsoft Store update is available.")
          : t("Meowcal Sub 2 v{version} is available", {
              version: portable ?? status.availableVersion ?? "",
            })}
      </div>
      {!store && !portable && (
        <p style={{ margin: "8px 0 12px", fontSize: 12, color: "var(--text-muted)" }}>
          {t(
            "Install the signed update and restart the app. Your settings and downloads stay in place.",
          )}
        </p>
      )}
      {error && <p style={{ color: "var(--danger-text)", fontSize: 12 }}>{localizeError(error)}</p>}
      {installing && !store && !portable ? (
        <UpdateProgress percent={percent} />
      ) : (
        <div
          className="acceleration-actions"
          style={{ justifyContent: "flex-start", marginTop: store || portable ? 12 : 0 }}
        >
          <button
            type="button"
            className="acceleration-primary"
            disabled={installing}
            onClick={() => void install()}
          >
            {store
              ? t("Open Microsoft Store")
              : portable
                ? t("Open GitHub Releases")
                : t("Install update")}
          </button>
          <button type="button" disabled={installing} onClick={dismiss}>
            {t("Later")}
          </button>
        </div>
      )}
    </aside>
  );
}
