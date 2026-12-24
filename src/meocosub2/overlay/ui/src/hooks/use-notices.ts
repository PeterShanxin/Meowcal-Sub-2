import { useEffect, useRef, useState } from "react";
import { SITE_IDS, siteKey } from "../lib/subtitle-sites";
import type { BackendConfig } from "../lib/types";
import { store, type UIState, useStore } from "../state/store";
import { api, type SourceFailure } from "./use-api";

/** The error on show: an action that failed in the studio, or what the backend reports. */
const errorOf = (state: UIState): string => state.error || state.snapshot?.error_message || "";

export function dismissNotice(): void {
  store.set((state) => ({ dismissedError: errorOf(state), error: null, retry: null }));
}

/** A new action ends what the last one said and what it still waits for. */
export function beginAction(): void {
  dismissNotice();
  store.set({ awaitingEngine: false });
}

export function showFailure(reason: unknown, retry: (() => void) | null = null): void {
  const error = reason instanceof Error ? reason.message : String(reason);
  store.set({ error, dismissedError: "", retry });
}

/** The last failure at each site that a text on screen is about. */
function useSourceFailures(text: string): SourceFailure[] {
  const [failures, setFailures] = useState<SourceFailure[]>([]);
  useEffect(() => {
    if (!text) return;
    let current = true;
    api
      .getSourceFailures()
      .then((recent) => {
        if (current) setFailures(recent);
      })
      // The text itself is on screen either way.
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [text]);
  return failures;
}

/**
 * What went wrong, and where to say it. A failed site is the error when nothing was
 * found, and a remark beside the results when the other sites had some.
 */
export function useNotices() {
  const latest = useStore(errorOf);
  const error = useStore((state) => state.dismissedError) === latest ? "" : latest;
  // Once the backend is over its error, the same one is news again.
  useEffect(() => {
    if (!latest) store.set({ dismissedError: "" });
  }, [latest]);
  const warning = useStore((state) => state.snapshot?.warning_message ?? "");
  const failures = useSourceFailures(`${error} ${warning}`.trim());
  const named = (text: string): SourceFailure[] =>
    failures.filter((failure) => text.includes(failure.message));

  const remarks = named(warning);
  const retry = useStore((state) => state.retry);
  return {
    error,
    retry,
    failures: named(error),
    remarks,
    /** What the session warns about besides the sites. */
    warning: remarks
      .reduce((rest, { message }) => rest.replace(message, ""), warning)
      .replace(/^[;\s]+|[;\s]+$/g, ""),
  };
}

/** What a search depends on. The backend forgets its results when any of this changes. */
function searchedSites(config: BackendConfig): string {
  const { tmdb } = config.subtitleSources;
  return JSON.stringify([
    SITE_IDS.map((site) => [config.subtitleSources[site].enabled, siteKey(config, site)]),
    tmdb.mergeEnabled,
    tmdb.apiKey,
  ]);
}

/** Runs once each time the saved subtitle sites are no longer the ones before. */
export function useSitesChange(onChange: () => void): void {
  const sites = useStore((state) => state.config && searchedSites(state.config));
  const known = useRef(sites);
  const latest = useRef(onChange);
  latest.current = onChange;
  useEffect(() => {
    const changed = !!known.current && known.current !== sites;
    known.current = sites;
    if (changed) latest.current();
  }, [sites]);
}
