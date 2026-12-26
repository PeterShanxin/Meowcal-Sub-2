import { type RefObject, useCallback, useEffect, useRef } from "react";
import { logClientEvent } from "../lib/client-log";
import { type Picks, picksAfterLanguageChange } from "../lib/language-change";
import type { BackendConfig, BackendSnapshot } from "../lib/types";
import {
  applyLanguageChoice,
  LOCAL_TRANSLATION_ID,
  mapResultsToSource,
  mapResultsToTarget,
  OCR_ONLY_ID,
  OCR_SOURCE_ID,
} from "../state/mappers";
import { store, useStore } from "../state/store";
import { api } from "./use-api";

interface Studio {
  /** Counts the searches, so an answer can tell that it is for an old one. */
  searchEpoch: RefObject<number>;
  /** Drop what is still being looked up in the old languages. */
  forgetLookups: () => void;
  /** Search again for the last title, when there was one. */
  searchAgain: () => void;
  readSource: () => Promise<void>;
  pickTarget: (id: string | null) => Promise<void>;
}

interface Choice extends Picks {
  matchId: string | null;
}

/** The title and files in use. After a reload only the prepared session knows them. */
function currentChoice(): Choice | null {
  const { selectedEpisodeMatchId, selectedSourceId, selectedTargetId, snapshot } = store.get();
  if (selectedEpisodeMatchId) {
    return { matchId: selectedEpisodeMatchId, source: selectedSourceId, target: selectedTargetId };
  }
  const prepared = snapshot?.prepared_session;
  if (!prepared) return null;
  const { feature_id: matchId, source_file_id: source, target_file_id: target } = prepared;
  return {
    matchId,
    source: source ?? OCR_SOURCE_ID,
    target: target ?? (source ? LOCAL_TRANSLATION_ID : OCR_ONLY_ID),
  };
}

function picksIn(snapshot: BackendSnapshot, choice: Choice, before: BackendConfig): Picks {
  const { source_language: source, target_language: target, search_results: results } = snapshot;
  return picksAfterLanguageChange(
    choice,
    {
      language: source,
      changed: source !== before.languages.source,
      files: mapResultsToSource(results, choice.matchId, source),
    },
    {
      language: target,
      changed: target !== before.languages.target,
      files: mapResultsToTarget(results, choice.matchId, target),
    },
  );
}

/** Changes the languages around the title that is picked, instead of starting over. */
export function useLanguageChange(studio: Studio) {
  const { searchEpoch, forgetLookups, searchAgain, readSource, pickTarget } = studio;
  const matchId = useStore((state) => state.selectedEpisodeMatchId);
  // The search whose titles were found with files in the old languages, and the titles
  // whose files have been looked up again since. A later search makes it obsolete.
  const outdated = useRef<{ epoch: number; lookedUp: Set<string> } | null>(null);
  const lookups = useRef(0);
  const titlesOutdated = useCallback(
    () => outdated.current?.epoch === searchEpoch.current,
    [searchEpoch],
  );

  /** List this title's files in the languages now chosen. False when it was left meanwhile. */
  const findFiles = useCallback(
    async (wanted: string): Promise<boolean> => {
      const epoch = searchEpoch.current;
      const picked = store.get().selectedEpisodeMatchId;
      const lookup = ++lookups.current;
      outdated.current?.lookedUp.add(wanted);
      store.set({ findingFiles: true });
      try {
        const snapshot = await api.findFiles(wanted);
        if (searchEpoch.current !== epoch) return false;
        store.set({ snapshot });
        return store.get().selectedEpisodeMatchId === picked;
      } catch {
        // The title went with its search, so there is nothing left to keep.
        if (searchEpoch.current === epoch) searchAgain();
        return false;
      } finally {
        if (lookups.current === lookup) store.set({ findingFiles: false });
      }
    },
    [searchEpoch, searchAgain],
  );

  const keepTitle = useCallback(
    async (choice: Choice, before: BackendConfig): Promise<void> => {
      if (choice.matchId === null) {
        await pickTarget(null);
        return;
      }
      const wanted = await findFiles(choice.matchId);
      const { snapshot, tab } = store.get();
      if (!wanted || !snapshot) return;
      const picks = picksIn(snapshot, choice, before);
      store.set({
        selectedEpisodeMatchId: choice.matchId,
        selectedSourceId: picks.source,
        selectedTargetId: null,
        sourceInspection: null,
        inspectingSource: false,
        cursorIndex: -1,
        error: null,
      });
      if (tab === "target") void readSource();
      if (picks.target) await pickTarget(picks.target);
    },
    [findFiles, readSource, pickTarget],
  );

  const saveSettings = useCallback(
    async (settings: Partial<BackendConfig>): Promise<BackendConfig> => {
      const before = store.get().config;
      const saved = await api.putConfig(settings);
      store.set({ config: saved });
      const { source, target } = saved.languages;
      if (!before || (before.languages.source === source && before.languages.target === target)) {
        return saved;
      }
      forgetLookups();
      outdated.current = { epoch: searchEpoch.current, lookedUp: new Set() };
      const choice = currentChoice();
      if (choice) void keepTitle(choice, before);
      else searchAgain();
      return saved;
    },
    [searchEpoch, forgetLookups, searchAgain, keepTitle],
  );

  const chooseLanguage = useCallback(
    async (side: "source" | "target", code: string): Promise<void> => {
      const current = store.get().config;
      if (!current) return;
      const languages = applyLanguageChoice(current.languages, side, code);
      logClientEvent("ui.language.changed", { type: side, code, ...languages });
      try {
        await saveSettings({ languages });
      } catch (err) {
        store.set({ error: err instanceof Error ? err.message : String(err) });
      }
    },
    [saveSettings],
  );

  // Picking an episode looks it up. A film is listed with its files, which are the old ones.
  useEffect(() => {
    if (!matchId || !titlesOutdated() || outdated.current?.lookedUp.has(matchId)) return;
    const works = store.get().snapshot?.search_works ?? [];
    if (works.some((work) => work.primaryMatchId === matchId)) void findFiles(matchId);
  }, [matchId, titlesOutdated, findFiles]);

  return { saveSettings, chooseLanguage, titlesOutdated };
}
