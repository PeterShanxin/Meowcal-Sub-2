import { useEffect, useRef, useState } from "react";
import type { AutomaticProfile } from "../lib/types";
import { api, type RepairProgress, type RepairResult } from "./use-api";

export function useAssetRepair(refreshEngine: () => Promise<void>) {
  const active = useRef<AbortController | undefined>(undefined);
  const [report, setReport] = useState<RepairResult>();
  const [progress, setProgress] = useState<RepairProgress>();
  const [startedAt, setStartedAt] = useState<number>();
  const [requireTranslation, setRequireTranslation] = useState(false);
  const [downloadAttempted, setDownloadAttempted] = useState(false);
  const [error, setError] = useState("");
  const [profile, setProfile] = useState<AutomaticProfile | null>(null);
  const [accelerationError, setAccelerationError] = useState("");
  useEffect(() => {
    let current = true;
    setProfile(null);
    if (
      report?.components.acceleration.state === "notInstalled" &&
      ["healthy", "restored"].includes(report.components.translation.state)
    ) {
      void api
        .getAutomaticProfile()
        .then((result) => {
          if (current) setProfile(result);
        })
        .catch(() => undefined);
    }
    return () => {
      current = false;
    };
  }, [report]);
  useEffect(() => () => active.current?.abort(), []);
  const run = async (
    download: boolean,
    require: boolean,
    ocrPack?: string,
    addAcceleration = false,
  ): Promise<void> => {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    let id = crypto.randomUUID();
    setStartedAt(performance.now());
    setProgress({
      message: addAcceleration ? "Preparing acceleration…" : "Checking local files…",
      completed: {},
    });
    if (!addAcceleration) setReport(undefined);
    setError("");
    setAccelerationError("");
    setRequireTranslation(require);
    if (!addAcceleration) setDownloadAttempted(download);
    let timer: number;
    const poll = async (): Promise<void> => {
      const polledId = id;
      const snapshot = await api.getRepairProgress(polledId, controller.signal).catch(() => null);
      if (controller.signal.aborted) return;
      if (snapshot && polledId === id) setProgress(snapshot);
      timer = window.setTimeout(() => void poll(), 350);
    };
    timer = window.setTimeout(() => void poll(), 150);
    try {
      if (addAcceleration) {
        const updated = await api.configureAutomatic("download", undefined, id);
        if (!updated || updated.canDownload)
          throw new Error("Acceleration setup could not finish.");
        if (controller.signal.aborted) return;
        setProfile(null);
        id = crypto.randomUUID();
        setProgress({ message: "Checking local files…", completed: {} });
      }
      const result = await api.checkRepair(id, download, require, ocrPack);
      if (!controller.signal.aborted) setReport(result);
    } catch (caught) {
      if (!controller.signal.aborted) {
        const message = caught instanceof Error ? caught.message : String(caught);
        if (addAcceleration) setAccelerationError(message);
        else setError(message);
      }
    } finally {
      window.clearTimeout(timer);
      if (!controller.signal.aborted) {
        setStartedAt(undefined);
        setProgress(undefined);
        void refreshEngine();
      }
      controller.abort();
      active.current = undefined;
    }
  };
  return {
    report,
    progress,
    startedAt,
    working: startedAt !== undefined,
    requireTranslation,
    error,
    downloadAttempted,
    check: (download: boolean, require: boolean, ocrPack?: string) =>
      run(download, require, ocrPack),
    accelerationBytes: profile?.canDownload ? profile.downloadBytes : undefined,
    accelerationError,
    installAcceleration: () => run(false, requireTranslation, undefined, true),
  };
}

export type AssetRepair = ReturnType<typeof useAssetRepair>;
