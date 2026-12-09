import type { JSX } from "react";
import { useEffect, useRef, useState } from "react";
import { configureAcceleration } from "../hooks/use-automatic-start";
import { api } from "../hooks/use-api";
import { getLocale, localizeError, t } from "../i18n";
import { engineInstallProgress } from "../lib/engine-install-progress";
import type { AutomaticProfile, EngineStatus } from "../lib/types";
import "./automatic-translation.css";

export function downloadSize(bytes: number): string {
  return new Intl.NumberFormat(getLocale(), {
    style: "unit",
    unit: "megabyte",
    maximumFractionDigits: 1,
  }).format(bytes / 1_000_000);
}

interface OfferProps {
  profile: AutomaticProfile;
  engine: EngineStatus | null;
  downloading: boolean;
  onChoose: (download: boolean) => void;
}

export function AccelerationOffer({
  profile,
  engine,
  downloading,
  onChoose,
}: OfferProps): JSX.Element {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className="acceleration-dialog"
      aria-labelledby="acceleration-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!downloading) onChoose(false);
      }}
    >
      <h2 id="acceleration-title">{t("Speed up local translation?")}</h2>
      <p>
        {t(
          "Download {size} to test whether your device can translate subtitles faster. To start now, skip this download. You can install it later in Settings → Check & Repair.",
          { size: downloadSize(profile.downloadBytes) },
        )}
      </p>
      {downloading && (
        <div role="status">
          {engine?.phase === "installing"
            ? engineInstallProgress(engine.message)
            : t("Preparing acceleration…")}
        </div>
      )}
      <div className="acceleration-actions">
        <button type="button" onClick={() => onChoose(false)} disabled={downloading}>
          {t("Skip and start")}
        </button>
        <button
          type="button"
          className="acceleration-primary"
          onClick={() => onChoose(true)}
          disabled={downloading}
        >
          {t("Download and start")}
        </button>
      </div>
    </dialog>
  );
}

export function AccelerationNotice({
  text,
  onDismiss,
}: {
  text: string;
  onDismiss: () => void;
}): JSX.Element {
  return (
    <div className="acceleration-notice" role="status">
      {text}
      <button type="button" onClick={onDismiss}>
        {t("Dismiss")}
      </button>
    </div>
  );
}

interface SettingsProps {
  engine: EngineStatus | null;
  syncing: boolean;
  refreshEngine: () => Promise<void>;
}

export function AccelerationSettings({
  engine,
  syncing,
  refreshEngine,
}: SettingsProps): JSX.Element | null {
  const [profile, setProfile] = useState<AutomaticProfile | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    void api
      .getAutomaticProfile()
      .then((result) => {
        if (current) setProfile(result);
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, []);

  const cpuLocked = engine?.cpuLocked === true;
  if (!profile && !cpuLocked) return null;
  const change = async (action: "download" | "calibrate"): Promise<void> => {
    setWorking(true);
    setError("");
    try {
      const updated = await configureAcceleration(action, refreshEngine);
      if (updated) setProfile(updated);
      if (action === "download" && (!updated || updated.canDownload)) {
        setError("Acceleration setup could not finish.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setWorking(false);
    }
  };
  const blocked = working || syncing || cpuLocked || engine?.phase === "installing";
  return (
    <section className="acceleration-settings" aria-label={t("Translation acceleration")}>
      <h3>{t("Translation acceleration")}</h3>
      <p>
        {cpuLocked
          ? t("Using CPU. Restart Meowcal Sub 2 to recalibrate.")
          : profile?.selected
            ? t("Calibrated device: {device}", { device: profile.selected.toUpperCase() })
            : t("No saved performance calibration.")}
      </p>
      {syncing && !cpuLocked && (profile?.canDownload || profile?.canCalibrate) && (
        <p>{t("Stop sync to change translation acceleration.")}</p>
      )}
      {error && <p role="alert">{localizeError(error)}</p>}
      <div className="acceleration-actions">
        {profile?.canDownload && (
          <button type="button" disabled={blocked} onClick={() => void change("download")}>
            {t("Download acceleration ({size})", { size: downloadSize(profile.downloadBytes) })}
          </button>
        )}
        {profile?.canCalibrate && (
          <button type="button" disabled={blocked} onClick={() => void change("calibrate")}>
            {t("Recalibrate")}
          </button>
        )}
      </div>
    </section>
  );
}
