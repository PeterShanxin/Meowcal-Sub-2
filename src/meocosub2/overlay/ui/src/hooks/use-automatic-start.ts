import { useCallback, useRef, useState } from "react";
import type { AutomaticProfile } from "../lib/types";
import { api } from "./use-api";

export async function configureAcceleration(
  action: "download" | "calibrate",
  refreshEngine: () => Promise<void>,
  sessionId?: string | null,
): Promise<AutomaticProfile | null> {
  const timer = window.setInterval(() => void refreshEngine(), 700);
  try {
    return await api.configureAutomatic(action, sessionId);
  } finally {
    window.clearInterval(timer);
    void refreshEngine();
  }
}

export function useAutomaticStart(
  start: (sessionId: string | null) => Promise<void>,
  refreshEngine: () => Promise<void>,
) {
  const pending = useRef(false);
  const choosing = useRef(false);
  const [offer, setOffer] = useState<{ profile: AutomaticProfile; sessionId: string } | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [downloadFailed, setDownloadFailed] = useState(false);

  const requestStart = useCallback(
    async (sessionId: string | null) => {
      if (pending.current) return;
      pending.current = true;
      setDownloadFailed(false);
      const profile = sessionId
        ? await api.configureAutomatic("claim", sessionId).catch(() => null)
        : null;
      if (sessionId && profile?.offer && profile.canDownload) {
        setOffer({ profile, sessionId });
        return;
      }
      try {
        await start(sessionId);
      } finally {
        pending.current = false;
      }
    },
    [start],
  );

  const choose = async (download: boolean): Promise<void> => {
    if (!offer || choosing.current) return;
    choosing.current = true;
    setDownloading(download);
    try {
      if (download) {
        const profile = await configureAcceleration(
          "download",
          refreshEngine,
          offer.sessionId,
        ).catch(() => null);
        setDownloadFailed(!profile || profile.canDownload);
      } else {
        await api.configureAutomatic("skip", offer.sessionId).catch(() => null);
      }
      setOffer(null);
      await start(offer.sessionId);
    } finally {
      setDownloading(false);
      pending.current = false;
      choosing.current = false;
    }
  };

  return { pending, offer, requestStart, choose, downloading, downloadFailed, setDownloadFailed };
}
