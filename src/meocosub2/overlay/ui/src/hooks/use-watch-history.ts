import { useCallback, useEffect, useState } from "react";
import type { Phase, SourceItem, TargetItem, WatchedTitle, WorkItem } from "../lib/types";
import { LOCAL_TRANSLATION_ID, OCR_SOURCE_ID, SOURCE_TRANSLATION_ID } from "../state/mappers";
import { store, useStore } from "../state/store";
import { api } from "./use-api";

interface Studio {
  phase: Phase;
  works: WorkItem[];
  sources: SourceItem[];
  targets: TargetItem[];
  searching: boolean;
  /** Another episode is picked than the one that is prepared. */
  preparingReplacement: boolean;
  /** Whether the search finished and is still the newest one. */
  runSearch: (title: string) => Promise<boolean>;
  pickTitle: (workId: string, matchId: string) => void;
  pickEpisode: (workId: string, matchId: string, season: number, episode: number | null) => void;
  lookUpEpisode: (workId: string, season: number, episode: number) => void;
  pickSource: (id: string) => void;
  pickTarget: (id: string) => void;
}

/** The files a title was watched with. */
interface Files {
  source: string;
  target: string;
}

interface Destination {
  workId: string;
  matchId: string | null;
  season: number | null;
  episode: number | null;
  files: Files | null;
}

export interface WatchHistory {
  titles: WatchedTitle[];
  /** The palette lists these titles instead of search results. */
  shown: boolean;
  /** The title whose search is running. */
  opening: string | null;
  /** The prepared title when it was watched and has a next episode. */
  upNext: WatchedTitle | null;
  browse: (shown: boolean) => void;
  open: (title: WatchedTitle, next: boolean) => Promise<void>;
  remove: (id: string) => Promise<void>;
}

function destinationOf(title: WatchedTitle, workId: string, next: boolean): Destination {
  if (next && title.next) return { workId, matchId: null, ...title.next, files: null };
  // A target file without a source file was watched with on-screen OCR.
  const source = title.sourceResultId ?? (title.targetResultId && OCR_SOURCE_ID);
  const files = source && {
    source,
    target: title.targetResultId ?? LOCAL_TRANSLATION_ID,
  };
  const { matchId, season, episode } = title;
  return { workId, matchId, season, episode, files: files || null };
}

export function useWatchHistory(studio: Studio): WatchHistory {
  const { phase, works, sources, targets, searching, runSearch } = studio;
  const { pickTitle, pickEpisode, lookUpEpisode, pickSource, pickTarget } = studio;
  const browsing = useStore((s) => s.browsingHistory);
  const query = useStore((s) => s.query);
  const tab = useStore((s) => s.tab);
  const episodeMatchId = useStore((s) => s.selectedEpisodeMatchId);
  const sourceId = useStore((s) => s.selectedSourceId);
  const preparedMatchId = useStore((s) => s.snapshot?.prepared_session?.feature_id ?? null);
  const [titles, setTitles] = useState<WatchedTitle[]>([]);
  const [opening, setOpening] = useState<string | null>(null);
  const [destination, setDestination] = useState<Destination | null>(null);
  const [files, setFiles] = useState<Files | null>(null);

  const refresh = useCallback(async (): Promise<WatchedTitle[]> => {
    const latest = await api.getWatchHistory().catch(() => null);
    if (latest) setTitles(latest);
    return latest ?? [];
  }, []);

  // Starting a session adds to the history, and a search places its titles.
  // biome-ignore lint/correctness/useExhaustiveDependencies: each change can make the list old
  useEffect(() => {
    if (!searching) void refresh();
  }, [phase, searching, refresh]);

  const open = async (title: WatchedTitle, next: boolean): Promise<void> => {
    let workId = works.some((work) => work.id === title.workId) ? title.workId : null;
    if (!workId) {
      setOpening(title.id);
      const search = runSearch(title.query);
      store.set({ browsingHistory: true, tab: "titles" });
      const finished = await search;
      if (finished) {
        workId = (await refresh()).find((item) => item.id === title.id)?.workId ?? null;
      }
      setOpening(null);
      if (!finished) return;
    }
    store.set({
      browsingHistory: false,
      // The search box then says that nothing was found.
      ...(!workId && { query: title.query }),
      tab: "titles",
      titleMediaFilter: "all",
      selectedSeasonFilters: [],
      cursorIndex: -1,
    });
    if (workId) setDestination(destinationOf(title, workId, next));
  };

  // A step after the search, so the pickers see the works that it found.
  useEffect(() => {
    if (!destination) return;
    setDestination(null);
    const { workId, matchId, season, episode } = destination;
    const work = works.find((item) => item.id === workId);
    if (!work) return;
    if (season === null) {
      if (!work.primaryMatchId) return;
      pickTitle(workId, work.primaryMatchId);
    } else {
      store.set({
        selectedWorkId: workId,
        expandedWorkId: workId,
        expandedSeasonNumber: season,
      });
      const episodes = work.seasons.find((item) => item.seasonNumber === season)?.episodes ?? [];
      const listed =
        episodes.find((item) => item.matchId === matchId) ??
        episodes.find((item) => item.episode === episode);
      if (listed && !listed.matchId.startsWith("skeleton:")) {
        pickEpisode(workId, listed.matchId, season, episode);
      } else if (episode !== null) {
        lookUpEpisode(workId, season, episode);
      }
    }
    setFiles(destination.files);
  }, [destination, works, pickTitle, pickEpisode, lookUpEpisode]);

  // The episode is picked once its source step opens, and only then are its files listed.
  const choosingSource = tab === "source" && episodeMatchId !== null && sourceId === null;
  useEffect(() => {
    if (!files || !choosingSource) return;
    setFiles(null);
    if (!sources.some((item) => item.id === files.source)) return;
    pickSource(files.source);
    const offered =
      files.target === SOURCE_TRANSLATION_ID || targets.some((item) => item.id === files.target);
    if (offered) pickTarget(files.target);
  }, [files, choosingSource, sources, targets, pickSource, pickTarget]);

  const watched = titles.find((title) => title.matchId === preparedMatchId);
  const idle = works.length === 0 && !searching;
  return {
    titles,
    shown: titles.length > 0 && !query.trim() && (browsing || idle),
    opening,
    upNext: phase === "prep" && !studio.preparingReplacement && watched?.next ? watched : null,
    browse: (shown) => store.set({ browsingHistory: shown, query: "", cursorIndex: -1 }),
    open,
    remove: async (id) => {
      const left = await api.removeWatchedTitle(id).catch(() => null);
      if (left) setTitles(left);
    },
  };
}
