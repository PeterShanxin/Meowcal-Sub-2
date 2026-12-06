import { useRef, useState } from "react";
import { api, type RepairResult } from "./use-api";

export function useAssetRepair(refreshEngine: () => Promise<void>) {
  const pending = useRef(false);
  const [report, setReport] = useState<RepairResult>();
  const [working, setWorking] = useState(false);
  const [requireTranslation, setRequireTranslation] = useState(false);
  const [downloadAttempted, setDownloadAttempted] = useState(false);
  const [error, setError] = useState("");
  const check = async (download: boolean, require: boolean, ocrPack?: string): Promise<void> => {
    if (pending.current) return;
    pending.current = true;
    setWorking(true);
    setError("");
    setRequireTranslation(require);
    setDownloadAttempted(download);
    const timer = window.setInterval(() => void refreshEngine(), 700);
    try {
      setReport(await api.checkRepair(download, require, ocrPack));
    } catch (caught) {
      setReport(undefined);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      window.clearInterval(timer);
      pending.current = false;
      setWorking(false);
      void refreshEngine();
    }
  };
  return { report, working, requireTranslation, error, downloadAttempted, check };
}

export type AssetRepair = ReturnType<typeof useAssetRepair>;
