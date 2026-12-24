import { useCallback, useRef, useState } from "react";
import { SITE_IDS, type SiteId } from "../lib/subtitle-sites";
import { api, type SourceFailure } from "./use-api";

export type KeyCheck =
  | { state: "checking" | "ok" }
  | { state: "failed"; failure: SourceFailure }
  /** Nothing was asked, because the key itself did not get that far. */
  | { state: "unsaved"; reason: string };
export type KeyChecks = Partial<Record<SiteId, KeyCheck>>;

/** Asks each site whether it accepts the key that was just saved. */
export function useKeyChecks(): {
  checks: KeyChecks;
  checkKey: (site: SiteId, key: string) => Promise<void>;
  forgetCheck: (site: SiteId) => void;
  /** What is already known about a key without asking the site. */
  noteCheck: (site: SiteId, check: KeyCheck) => void;
  /** Forgets every answer but the last refusal of a key that is still the one in use. */
  recallRefusals: (isInUse: (site: SiteId) => boolean) => Promise<void>;
} {
  const [checks, setChecks] = useState<KeyChecks>({});
  const latest = useRef<Partial<Record<SiteId, number>>>({});

  const settle = useCallback((site: SiteId, check: KeyCheck | undefined) => {
    setChecks((current) => ({ ...current, [site]: check }));
  }, []);

  const checkKey = useCallback(
    async (site: SiteId, key: string) => {
      const turn = (latest.current[site] ?? 0) + 1;
      latest.current[site] = turn;
      settle(site, { state: "checking" });
      let check: KeyCheck;
      try {
        const { failure } = await api.checkSourceKey(site, key);
        check = failure ? { state: "failed", failure } : { state: "ok" };
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        check = { state: "failed", failure: { site, kind: "outage", message, detail: "" } };
      }
      if (latest.current[site] === turn) settle(site, check);
    },
    [settle],
  );

  /** A newer fact about the key. An answer still on its way is about an older one. */
  const noteCheck = useCallback(
    (site: SiteId, check: KeyCheck | undefined) => {
      latest.current[site] = (latest.current[site] ?? 0) + 1;
      settle(site, check);
    },
    [settle],
  );
  const forgetCheck = useCallback((site: SiteId) => noteCheck(site, undefined), [noteCheck]);

  const recallRefusals = useCallback(
    async (isInUse: (site: SiteId) => boolean) => {
      setChecks((current) => {
        const running = SITE_IDS.filter((site) => current[site]?.state === "checking");
        return Object.fromEntries(running.map((site) => [site, current[site]]));
      });
      const failures = await api.getSourceFailures().catch(() => []);
      for (const failure of failures) {
        if (failure.kind === "key" && isInUse(failure.site)) {
          noteCheck(failure.site, { state: "failed", failure });
        }
      }
    },
    [noteCheck],
  );

  return { checks, checkKey, forgetCheck, noteCheck, recallRefusals };
}
