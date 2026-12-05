import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AccelerationOffer } from "./components/automatic-translation";
import { Backdrop, TopBar } from "./components/primitives";
import { Palette, paletteWorksNavRows } from "./components/palette";
import { PrepCard, PreviewCard } from "./components/prep-card";
import { LiveView } from "./components/live-dock";
import { EmptyState } from "./components/variants/empty";
import { SettingsView } from "./components/variants/settings";
import { UpdatePrompt } from "./components/update-prompt";
import { api, type StartIntent } from "./hooks/use-api";
import { useAutomaticStart } from "./hooks/use-automatic-start";
import { useAppWebSocket } from "./hooks/use-ws";
import { useKeybinds } from "./hooks/use-keybinds";
import { isTauri, tauri } from "./hooks/use-tauri";
import { localizeError, localizeMessage, setUiLanguage, t, useLocale } from "./i18n";
import { store, useStore } from "./state/store";
import {
  applyLanguageChoice,
  derivePhase,
  episodeHydrateKey,
  mapResultsToSource,
  mapResultsToTarget,
  mapWorksToItems,
  OCR_ONLY_ID,
  OCR_SOURCE_ID,
  prepareSelection,
  seasonHydrateKey,
  selectionChangesPreparedWork,
} from "./state/mappers";
import type {
  BackendConfig,
  LanguageOption,
  PaletteTabId,
  Phase,
  TitleMediaFilter,
  WorkItem,
} from "./lib/types";

const COMPACT_PALETTE_TOP = 56;

function clientEventId(prefix: string): string {
  if (crypto.randomUUID) return `${prefix}-${crypto.randomUUID()}`;
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const random = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${prefix}-${random}`;
}

function logClientEvent(
  event: string,
  data: Record<string, unknown> = {},
  correlationId?: string,
): void {
  void api.logClient({ event, correlationId, data }).catch(() => undefined);
}

export function App(): JSX.Element {
  useAppWebSocket();
  const snapshot = useStore((s) => s.snapshot);
  const config = useStore((s) => s.config);
  const engineStatus = useStore((s) => s.engine);
  const manualView = useStore((s) => s.manualView);
  const actionError = useStore((s) => s.error);
  const query = useStore((s) => s.query);
  const tab = useStore((s) => s.tab);
  const sourceInspection = useStore((s) => s.sourceInspection);
  const inspectingSource = useStore((s) => s.inspectingSource);
  const titleMediaFilter = useStore((s) => s.titleMediaFilter);
  const selectedSeasonFilters = useStore((s) => s.selectedSeasonFilters);
  const selectedWorkId = useStore((s) => s.selectedWorkId);
  const expandedWorkId = useStore((s) => s.expandedWorkId);
  const expandedSeasonNumber = useStore((s) => s.expandedSeasonNumber);
  const selectedEpisodeMatchId = useStore((s) => s.selectedEpisodeMatchId);
  const selectedSourceId = useStore((s) => s.selectedSourceId);
  const selectedTargetId = useStore((s) => s.selectedTargetId);
  const cursorIndex = useStore((s) => s.cursorIndex);
  const hydrating = useStore((s) => s.hydrating);
  const emptyLookups = useStore((s) => s.emptyLookups);
  const liveLines = useStore((s) => s.liveLines);
  const languages = useStore((s) => s.languages);
  const wsConnected = useStore((s) => s.wsConnected);
  const locale = useLocale();

  const settingsRequested = manualView === "settings";
  const showSettings = settingsRequested && !!config;
  const phase: Phase = derivePhase(snapshot, showSettings ? "home" : null);
  const [searching, setSearching] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const awaitingRegion = useRef<StartIntent | null>(null);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  // The first-launch screen stands in for the palette; asking for the palette
  // is what puts it away.
  const [firstLaunchDismissed, setFirstLaunchDismissed] = useState(false);
  // Tracks visibility through the close animation so background stays inert
  // until the modal is fully hidden (not just until showSettings goes false).
  const [settingsVisible, setSettingsVisible] = useState(false);
  const settingsCloseTimerRef = useRef<number | null>(null);
  const viewportWidth = useViewportWidth();
  const inputRef = useRef<HTMLInputElement>(null);
  const backgroundRef = useRef<HTMLDivElement>(null);
  const paletteBoxRef = useRef<HTMLDivElement>(null);
  const [paletteHeight, setPaletteHeight] = useState(0);
  const searchAbort = useRef<AbortController | null>(null);
  const titleSearchCompletion = useRef<Promise<void> | null>(null);
  const lastSearchedQuery = useRef<string>("");
  const hydrateInFlight = useRef<Set<string>>(new Set());
  const seasonHydrationPromises = useRef<Map<string, Promise<void>>>(new Map());
  const lookedUpEpisodes = useRef<Set<string>>(new Set());
  const episodeLookupIntents = useRef<Map<string, number>>(new Map());
  const selectionIntent = useRef(0);
  const searchEpoch = useRef(0);
  const backgroundSearchCount = useRef(0);

  // Bootstrap: initial state + config + translation engine status
  useEffect(() => {
    let cancelled = false;
    const load = async (): Promise<void> => {
      try {
        const [snap, langs, engine] = await Promise.all([
          api.getState(),
          api.getLanguages(),
          api.getEngineStatus().catch(() => null),
        ]);
        if (cancelled) return;
        store.set({
          snapshot: snap,
          config: snap.config,
          languages: langs,
          engine,
        });
      } catch (err) {
        if (!cancelled) {
          setBootstrapError(err instanceof Error ? err.message : String(err));
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  // Derived data
  const sourceLang = (config?.languages.source ?? snapshot?.source_language ?? "en").toUpperCase();
  const targetLang = config?.languages.target ?? snapshot?.target_language ?? "zh-TW";
  const episodeMatchId = selectedEpisodeMatchId;
  const searchStatusMessage =
    snapshot?.progress.stage === "search" ? snapshot.progress.message : null;
  // The mapped rows carry labels in the interface language, so they are rebuilt
  // when it changes.
  // biome-ignore lint/correctness/useExhaustiveDependencies: locale changes the mapped labels
  const works = useMemo<WorkItem[]>(
    () => mapWorksToItems(snapshot?.search_works ?? []),
    [snapshot?.search_works, locale],
  );
  const mediaFilteredWorks = useMemo(
    () => filterWorks(works, titleMediaFilter, [], null),
    [works, titleMediaFilter],
  );
  const seasonFilterScopeWork = useMemo(
    () => findSeasonFilterScopeWork(mediaFilteredWorks, selectedWorkId, expandedWorkId),
    [mediaFilteredWorks, selectedWorkId, expandedWorkId],
  );
  const availableSeasonNumbers = useMemo(
    () =>
      collectSeasonNumbers(seasonFilterScopeWork ? [seasonFilterScopeWork] : mediaFilteredWorks),
    [seasonFilterScopeWork, mediaFilteredWorks],
  );
  const filteredWorks = useMemo(
    () =>
      filterWorks(
        works,
        titleMediaFilter,
        selectedSeasonFilters,
        seasonFilterScopeWork?.id ?? null,
      ),
    [works, titleMediaFilter, selectedSeasonFilters, seasonFilterScopeWork?.id],
  );
  // biome-ignore lint/correctness/useExhaustiveDependencies: locale changes the mapped labels
  const sources = useMemo(
    () =>
      mapResultsToSource(
        snapshot?.search_results ?? [],
        episodeMatchId,
        snapshot?.source_language ?? "en",
      ),
    [snapshot?.search_results, episodeMatchId, snapshot?.source_language, locale],
  );
  // biome-ignore lint/correctness/useExhaustiveDependencies: locale changes the mapped labels
  const targets = useMemo(
    () =>
      mapResultsToTarget(
        snapshot?.search_results ?? [],
        episodeMatchId,
        snapshot?.target_language ?? "zh",
        sourceInspection,
        selectedSourceId === OCR_SOURCE_ID,
      ),
    [
      snapshot?.search_results,
      episodeMatchId,
      snapshot?.target_language,
      sourceInspection,
      selectedSourceId,
      locale,
    ],
  );

  // A different episode must not start the old session. Catalog enrichment can
  // rename the same selection without changing its prepared files.
  const preparingReplacement = selectionChangesPreparedWork(
    snapshot?.prepared_session ?? null,
    selectedEpisodeMatchId,
    selectedSourceId,
    selectedTargetId,
  );

  useEffect(() => {
    if (selectedSeasonFilters.length === 0) return;
    const available = new Set(availableSeasonNumbers);
    const valid = selectedSeasonFilters.filter((season) => available.has(season));
    if (valid.length !== selectedSeasonFilters.length) {
      store.set({ selectedSeasonFilters: valid, cursorIndex: -1 });
    }
  }, [availableSeasonNumbers, selectedSeasonFilters]);

  const titleNavRows = useMemo(
    () => paletteWorksNavRows(filteredWorks, expandedWorkId, expandedSeasonNumber),
    [filteredWorks, expandedWorkId, expandedSeasonNumber],
  );
  const titleWorkRowIndices = useMemo(
    () => titleNavRows.flatMap((row, index) => (row.kind === "work" ? [index] : [])),
    [titleNavRows],
  );

  const titleListLength = titleNavRows.length;
  const titleGridColumns = filteredWorks.length > 0 && viewportWidth >= 900 ? 2 : 1;
  // The target list is not navigable while the chosen source is being read: it
  // is not on screen, and the row that read may add leads it. Left navigable,
  // Enter pressed twice quickly picked the source and then committed whichever
  // target happened to sit at index 0 behind the wait.
  const targetListLength = inspectingSource ? 0 : targets.length;
  const activeListLength =
    tab === "titles" ? titleListLength : tab === "source" ? sources.length : targetListLength;

  // The saved preference is the backend's; this keeps the studio following it
  // when another window or a reload changes it.
  const savedUiLanguage = config?.ui?.language;
  useEffect(() => {
    if (savedUiLanguage) setUiLanguage(savedUiLanguage);
  }, [savedUiLanguage]);

  useEffect(() => {
    if (isTauri()) void tauri.setTrayLocale(locale).catch(() => undefined);
  }, [locale]);

  // Enter live/exit live Tauri side-effects.
  // Only call exitLiveMode when transitioning OUT of live. Calling it on
  // every phase change used to re-center the window repeatedly.
  const prevPhase = useRef<Phase | null>(null);
  useEffect(() => {
    const previous = prevPhase.current;
    if (phase === "live") {
      // Read at call time rather than from the closure: the region can be
      // re-drawn between renders, and the plate is placed against it.
      void tauri.enterLiveMode(store.get().config?.capture.region ?? []);
    } else if (previous === "live") {
      void tauri.exitLiveMode();
    }
    prevPhase.current = phase;
  }, [phase]);

  useEffect(() => {
    if (showSettings) {
      if (settingsCloseTimerRef.current !== null) {
        window.clearTimeout(settingsCloseTimerRef.current);
        settingsCloseTimerRef.current = null;
      }
      setSettingsVisible(true);
      return;
    }
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    settingsCloseTimerRef.current = window.setTimeout(
      () => {
        setSettingsVisible(false);
        settingsCloseTimerRef.current = null;
      },
      reducedMotion ? 0 : 160,
    );
  }, [showSettings]);

  useEffect(() => {
    return () => {
      if (settingsCloseTimerRef.current !== null) {
        window.clearTimeout(settingsCloseTimerRef.current);
      }
    };
  }, []);

  // --- Actions ---

  const focusPalette = useCallback(() => {
    setFirstLaunchDismissed(true);
    inputRef.current?.focus();
  }, []);

  const runSearch = useCallback(async (title: string) => {
    if (!title.trim()) return;
    const current = store.get();
    const sourceLanguage = current.config?.languages.source ?? current.snapshot?.source_language;
    const targetLanguage = current.config?.languages.target ?? current.snapshot?.target_language;
    const trimmedTitle = title.trim();
    const correlationId = clientEventId("search");
    lastSearchedQuery.current = trimmedTitle;
    selectionIntent.current += 1;
    setPreparing(false);
    const requestEpoch = ++searchEpoch.current;
    searchAbort.current?.abort();
    const ctrl = new AbortController();
    searchAbort.current = ctrl;
    let completeSearch!: () => void;
    const completion = new Promise<void>((resolve) => {
      completeSearch = resolve;
    });
    titleSearchCompletion.current = completion;
    setSearching(true);
    logClientEvent(
      "ui.search.submitted",
      {
        title: trimmedTitle,
        sourceLanguage,
        targetLanguage,
      },
      correlationId,
    );
    // These keys track lookups belonging to the search being replaced. Work ids
    // are content-derived, so a re-search of the same title mints the same keys
    // and a leftover one would leave a row of the new catalog marked busy.
    hydrateInFlight.current.clear();
    seasonHydrationPromises.current.clear();
    lookedUpEpisodes.current.clear();
    episodeLookupIntents.current.clear();
    store.set({
      error: null,
      cursorIndex: -1,
      selectedWorkId: null,
      expandedWorkId: null,
      expandedSeasonNumber: null,
      selectedEpisodeMatchId: null,
      selectedSourceId: null,
      selectedTargetId: null,
      sourceInspection: null,
      inspectingSource: false,
      hydrating: [],
      emptyLookups: [],
    });
    try {
      const res = await api.search(trimmedTitle, sourceLanguage, targetLanguage, correlationId);
      const fresh = await api.getState();
      if (searchEpoch.current !== requestEpoch) return;
      store.set({ snapshot: fresh, config: fresh.config });
      logClientEvent(
        "ui.search.completed",
        {
          results: res.results.length,
          matches: res.matches.length,
          works: res.works.length,
          warnings: res.warnings.length,
        },
        correlationId,
      );
    } catch (err) {
      if (searchEpoch.current === requestEpoch) {
        store.set({ error: err instanceof Error ? err.message : String(err) });
      }
      logClientEvent(
        "ui.search.failed",
        {
          error: err instanceof Error ? err.message : String(err),
        },
        correlationId,
      );
    } finally {
      completeSearch();
      if (titleSearchCompletion.current === completion) titleSearchCompletion.current = null;
      if (searchAbort.current === ctrl) {
        searchAbort.current = null;
        if (backgroundSearchCount.current === 0) {
          setSearching(false);
        }
      }
    }
  }, []);

  const onQueryChange = useCallback((v: string) => {
    store.set({ query: v, cursorIndex: -1 });
  }, []);

  const retrySearch = useCallback(() => {
    const previous = lastSearchedQuery.current || store.get().query.trim();
    if (previous) void runSearch(previous);
  }, [runSearch]);

  const dismissError = useCallback(() => {
    store.set({ error: null });
  }, []);

  const cursorForTab = useCallback(
    (t: PaletteTabId): number => {
      if (t === "titles") {
        if (episodeMatchId) {
          const i = titleNavRows.findIndex(
            (row) => row.kind === "episode" && row.episodeMatchId === episodeMatchId,
          );
          if (i >= 0) return i;
        }
        if (selectedWorkId) {
          const i = titleNavRows.findIndex(
            (row) => row.kind === "work" && row.workId === selectedWorkId,
          );
          if (i >= 0) return i;
        }
        return -1;
      }
      if (t === "source" && selectedSourceId) {
        const i = sources.findIndex((x) => x.id === selectedSourceId);
        return i >= 0 ? i : -1;
      }
      if (t === "target" && selectedTargetId) {
        const i = targets.findIndex((x) => x.id === selectedTargetId);
        return i >= 0 ? i : -1;
      }
      return -1;
    },
    [
      titleNavRows,
      sources,
      targets,
      episodeMatchId,
      selectedWorkId,
      selectedSourceId,
      selectedTargetId,
    ],
  );

  // The target list depends on what the chosen source turned out to hold, and
  // only the file itself says. Reading it is the target step's own loading: the
  // download it costs is one the session was going to make anyway.
  const readChosenSource = useCallback(async () => {
    const { selectedSourceId, selectedEpisodeMatchId, sourceInspection, inspectingSource } =
      store.get();
    if (!selectedSourceId || selectedSourceId === OCR_SOURCE_ID) return;
    if (inspectingSource || sourceInspection?.sourceFileId === selectedSourceId) return;
    const requestEpoch = searchEpoch.current;
    store.set({ inspectingSource: true });
    try {
      const found = await api.inspectSource({
        sourceResultId: selectedSourceId,
        matchId: selectedEpisodeMatchId,
      });
      // The viewer can have moved on while this was in flight.
      if (searchEpoch.current !== requestEpoch || store.get().selectedSourceId !== selectedSourceId)
        return;
      store.set({ sourceInspection: found });
      logClientEvent("ui.source.inspected", {
        carriesTranslation: found.carriesTranslation,
        translatedCues: found.translatedCues,
        totalCues: found.totalCues,
      });
    } catch (err) {
      // Advice, not a step: the target list still works without it.
      logClientEvent("ui.source.inspect_failed", {
        error: err instanceof Error ? err.message : String(err),
      });
    } finally {
      // Only the read for the source still chosen may lift the wait. Changing
      // the source starts a second read, and letting the first one finish for
      // it opened the list while the answer that reorders it was still coming.
      if (
        searchEpoch.current === requestEpoch &&
        store.get().selectedSourceId === selectedSourceId
      ) {
        store.set({ inspectingSource: false });
      }
    }
  }, []);

  const onTabChange = useCallback(
    (t: PaletteTabId) => {
      logClientEvent("ui.palette.tab_changed", { tab: t });
      store.set({ tab: t, cursorIndex: cursorForTab(t) });
      if (t === "target") void readChosenSource();
    },
    [cursorForTab, readChosenSource],
  );

  // Selecting is not committing: preparing downloads subtitle files and rebuilds
  // the screen, so it waits for the source and target the user picks next.
  const selectTitle = useCallback((workId: string, matchId: string) => {
    selectionIntent.current += 1;
    setPreparing(false);
    logClientEvent("ui.title.selected", { workId, matchId });
    store.set({
      selectedWorkId: workId,
      selectedEpisodeMatchId: matchId,
      selectedSourceId: null,
      selectedTargetId: null,
      sourceInspection: null,
      inspectingSource: false,
      query: "",
      // Settling one step opens the next one's list, so the step the footer
      // names is the step the palette is showing.
      tab: "source",
      cursorIndex: -1,
    });
  }, []);

  const beginBackgroundSearch = useCallback(() => {
    backgroundSearchCount.current += 1;
    setSearching(true);
  }, []);

  const endBackgroundSearch = useCallback(() => {
    backgroundSearchCount.current = Math.max(0, backgroundSearchCount.current - 1);
    if (backgroundSearchCount.current === 0 && searchAbort.current === null) {
      setSearching(false);
    }
  }, []);

  /** Claims a lookup, or returns false when the same one is already running. */
  const beginHydrate = useCallback(
    (key: string): boolean => {
      if (hydrateInFlight.current.has(key)) return false;
      hydrateInFlight.current.add(key);
      store.set({ hydrating: [...hydrateInFlight.current] });
      beginBackgroundSearch();
      return true;
    },
    [beginBackgroundSearch],
  );

  const endHydrate = useCallback(
    (key: string, requestEpoch: number): void => {
      if (searchEpoch.current === requestEpoch) {
        hydrateInFlight.current.delete(key);
        store.set({ hydrating: [...hydrateInFlight.current] });
      }
      endBackgroundSearch();
    },
    [endBackgroundSearch],
  );

  const onToggleExpandWork = useCallback(
    (id: string) => {
      const work = filteredWorks.find((w) => w.id === id);
      if (!work) return;
      if (!work.expandable) {
        if (work.primaryMatchId) selectTitle(id, work.primaryMatchId);
        return;
      }
      store.set((s) => {
        const nextExpanded = s.expandedWorkId === id ? null : id;
        // The cursor stays on the row that opened, so the next arrow press walks
        // into its seasons instead of starting over from the top of the list.
        const cursorIndex = paletteWorksNavRows(filteredWorks, nextExpanded, null).findIndex(
          (row) => row.kind === "work" && row.workId === id,
        );
        return {
          selectedWorkId: id,
          expandedWorkId: nextExpanded,
          expandedSeasonNumber: null,
          cursorIndex,
        };
      });
    },
    [filteredWorks, selectTitle],
  );

  const hydrateSeasonIfNeeded = useCallback(
    async (workId: string, seasonNumber: number) => {
      const viewWork = works.find((item) => item.id === workId);
      const season = viewWork?.seasons.find((item) => item.seasonNumber === seasonNumber);
      if (!viewWork || !season) return;
      const hasSkeleton = season.episodes.some(
        (episode) => episode.matchId.startsWith("skeleton:") && episode.episode != null,
      );
      if (!hasSkeleton) return;
      const key = seasonHydrateKey(workId, seasonNumber);
      if (!beginHydrate(key)) return;
      const requestEpoch = searchEpoch.current;
      const correlationId = clientEventId("season-hydrate");
      logClientEvent(
        "ui.season.hydrate_requested",
        { workId, season: seasonNumber },
        correlationId,
      );
      try {
        await titleSearchCompletion.current;
        if (searchEpoch.current !== requestEpoch) return;
        const hydrated = await api.hydrateSeason(
          workId,
          viewWork.title,
          seasonNumber,
          correlationId,
        );
        const fresh = await api.getState();
        if (searchEpoch.current !== requestEpoch) return;
        store.set({ snapshot: fresh, config: fresh.config });
        logClientEvent(
          "ui.season.hydrate_completed",
          {
            workId,
            season: seasonNumber,
            hydrated: hydrated.hydrated,
            hydratedEpisodes: hydrated.hydratedEpisodes,
          },
          correlationId,
        );
      } catch (err) {
        if (searchEpoch.current === requestEpoch) {
          store.set({ error: err instanceof Error ? err.message : String(err) });
        }
        logClientEvent(
          "ui.season.hydrate_failed",
          {
            workId,
            season: seasonNumber,
            error: err instanceof Error ? err.message : String(err),
          },
          correlationId,
        );
      } finally {
        endHydrate(key, requestEpoch);
      }
    },
    [beginHydrate, endHydrate, works],
  );

  const onToggleExpandSeason = useCallback(
    (workId: string, seasonNumber: number) => {
      const state = store.get();
      const opening = !(
        state.expandedWorkId === workId && state.expandedSeasonNumber === seasonNumber
      );
      store.set((s) => {
        const sameWork = s.expandedWorkId === workId;
        const toggle = sameWork && s.expandedSeasonNumber === seasonNumber;
        const nextSeason = toggle ? null : seasonNumber;
        const cursorIndex = paletteWorksNavRows(filteredWorks, workId, nextSeason).findIndex(
          (row) =>
            row.kind === "season" && row.workId === workId && row.seasonNumber === seasonNumber,
        );
        return {
          selectedWorkId: workId,
          expandedWorkId: workId,
          expandedSeasonNumber: nextSeason,
          cursorIndex,
        };
      });
      if (opening) {
        const key = seasonHydrateKey(workId, seasonNumber);
        if (seasonHydrationPromises.current.has(key)) return;
        const pending = hydrateSeasonIfNeeded(workId, seasonNumber);
        if (hydrateInFlight.current.has(key)) {
          seasonHydrationPromises.current.set(key, pending);
          const forget = (): void => {
            if (seasonHydrationPromises.current.get(key) === pending) {
              seasonHydrationPromises.current.delete(key);
            }
          };
          void pending.then(forget, forget);
        }
      }
    },
    [filteredWorks, hydrateSeasonIfNeeded],
  );

  const onPickWork = useCallback(
    (id: string) => {
      const work = filteredWorks.find((w) => w.id === id);
      if (!work) return;
      if (work.expandable) {
        onToggleExpandWork(id);
        return;
      }
      if (work.primaryMatchId) selectTitle(id, work.primaryMatchId);
    },
    [filteredWorks, onToggleExpandWork, selectTitle],
  );

  const onTitleMediaFilterChange = useCallback((filter: TitleMediaFilter) => {
    store.set({
      titleMediaFilter: filter,
      selectedSeasonFilters: [],
      cursorIndex: -1,
      expandedWorkId: null,
      expandedSeasonNumber: null,
    });
  }, []);

  const onToggleSeasonFilter = useCallback((seasonNumber: number) => {
    store.set((s) => {
      const active = s.selectedSeasonFilters.includes(seasonNumber);
      const next = active
        ? s.selectedSeasonFilters.filter((n) => n !== seasonNumber)
        : [...s.selectedSeasonFilters, seasonNumber].sort((a, b) => a - b);
      return {
        selectedSeasonFilters: next,
        cursorIndex: -1,
        expandedSeasonNumber: null,
      };
    });
  }, []);

  const onClearSeasonFilters = useCallback(() => {
    store.set({ selectedSeasonFilters: [], cursorIndex: -1, expandedSeasonNumber: null });
  }, []);

  const onHydrateEpisode = useCallback(
    async (
      workId: string,
      season: number,
      episode: number,
      fallbackMatchId?: string,
      intent?: number,
    ) => {
      const work = works.find((item) => item.id === workId);
      if (!work) return;
      const key = episodeHydrateKey(workId, season, episode);
      if (store.get().emptyLookups.includes(key) || lookedUpEpisodes.current.has(key)) return;
      // The season sweep running above this row is already asking after it. A
      // second request would spend another slot of the provider quota to fill in
      // a row that is about to fill itself in.
      if (hydrateInFlight.current.has(seasonHydrateKey(workId, season))) return;
      if (!beginHydrate(key)) return;
      const requestIntent = intent ?? ++selectionIntent.current;
      episodeLookupIntents.current.set(key, requestIntent);
      const requestEpoch = searchEpoch.current;
      const correlationId = clientEventId("hydrate");
      logClientEvent("ui.episode.hydrate_requested", { workId, season, episode }, correlationId);
      store.set({
        selectedWorkId: workId,
        expandedWorkId: workId,
        expandedSeasonNumber: season,
        cursorIndex: -1,
      });
      try {
        await titleSearchCompletion.current;
        if (searchEpoch.current !== requestEpoch) return;
        const hydrated = await api.hydrateEpisode(
          workId,
          work.title,
          season,
          episode,
          correlationId,
        );
        const fresh = await api.getState();
        if (searchEpoch.current !== requestEpoch) return;
        store.set({ snapshot: fresh, config: fresh.config });
        lookedUpEpisodes.current.add(key);
        const selectedMatchId = hydrated.matchId ?? fallbackMatchId;
        if (selectedMatchId && selectionIntent.current === episodeLookupIntents.current.get(key)) {
          selectTitle(workId, selectedMatchId);
        } else if (!selectedMatchId) {
          store.set((s) => ({ emptyLookups: [...s.emptyLookups, key] }));
        }
        logClientEvent(
          "ui.episode.hydrate_completed",
          {
            workId,
            season,
            episode,
            hydrated: hydrated.hydrated,
            matchId: hydrated.matchId,
          },
          correlationId,
        );
      } catch (err) {
        if (
          searchEpoch.current === requestEpoch &&
          selectionIntent.current === episodeLookupIntents.current.get(key)
        ) {
          store.set({ error: err instanceof Error ? err.message : String(err) });
          if (fallbackMatchId) selectTitle(workId, fallbackMatchId);
        }
        logClientEvent(
          "ui.episode.hydrate_failed",
          {
            workId,
            season,
            episode,
            error: err instanceof Error ? err.message : String(err),
          },
          correlationId,
        );
      } finally {
        if (searchEpoch.current === requestEpoch) episodeLookupIntents.current.delete(key);
        endHydrate(key, requestEpoch);
      }
    },
    [beginHydrate, selectTitle, endHydrate, works],
  );

  const onPickEpisode = useCallback(
    (workId: string, matchId: string, season: number | null, episode: number | null) => {
      const intent = ++selectionIntent.current;
      setPreparing(false);
      if (season !== null && episode !== null) {
        const key = episodeHydrateKey(workId, season, episode);
        if (hydrateInFlight.current.has(key)) {
          episodeLookupIntents.current.set(key, intent);
          return;
        }
      }
      const pick = (): void => {
        if (selectionIntent.current !== intent) return;
        const current = store.get().snapshot;
        if (
          season === null ||
          episode === null ||
          !current ||
          lookedUpEpisodes.current.has(episodeHydrateKey(workId, season, episode))
        ) {
          selectTitle(workId, matchId);
          return;
        }
        void onHydrateEpisode(workId, season, episode, matchId, intent);
      };
      const pending =
        season === null
          ? null
          : seasonHydrationPromises.current.get(seasonHydrateKey(workId, season));
      if (pending) void pending.then(pick, pick);
      else pick();
    },
    [onHydrateEpisode, selectTitle],
  );

  const onPickSource = useCallback(
    (id: string) => {
      selectionIntent.current += 1;
      setPreparing(false);
      logClientEvent("ui.source.selected", { resultId: id });
      // The reading below is about this file, so anything known about the last
      // one goes with it rather than briefly describing the wrong source.
      store.set({
        selectedSourceId: id,
        tab: "target",
        cursorIndex: -1,
        sourceInspection: null,
        selectedTargetId: null,
        inspectingSource: false,
        error: null,
      });
      void readChosenSource();
    },
    [readChosenSource],
  );

  const onPickTarget = useCallback(async (id: string | null) => {
    const correlationId = clientEventId("prepare");
    const { selectedEpisodeMatchId: currentEpisode, selectedSourceId: currentSource } = store.get();
    if (id !== null && (!currentEpisode || !currentSource)) {
      store.set({
        error: "Select a source subtitle first, or choose on-screen OCR when no file matches.",
      });
      return;
    }
    store.set({ selectedTargetId: id, cursorIndex: -1, error: null });
    setPreparing(true);
    const intent = ++selectionIntent.current;
    const { mode, sourceResultId, targetResultId } = prepareSelection(
      currentSource ?? OCR_SOURCE_ID,
      id ?? OCR_ONLY_ID,
    );
    logClientEvent(
      "ui.target.selected",
      {
        matchId: currentEpisode,
        sourceResultId,
        targetResultId,
        mode,
      },
      correlationId,
    );
    try {
      await api.prepareSession({
        mode,
        matchId: currentEpisode,
        sourceResultId,
        targetResultId,
      });
      const fresh = await api.getState();
      if (selectionIntent.current !== intent) return;
      store.set({ snapshot: fresh, config: fresh.config });
      logClientEvent("ui.session.prepare_completed", { mode }, correlationId);
    } catch (err) {
      if (selectionIntent.current !== intent) return;
      store.set({ error: err instanceof Error ? err.message : String(err) });
      logClientEvent(
        "ui.session.prepare_failed",
        {
          error: err instanceof Error ? err.message : String(err),
        },
        correlationId,
      );
    } finally {
      if (selectionIntent.current === intent) setPreparing(false);
    }
  }, []);

  const refreshEngine = useCallback(async (): Promise<void> => {
    const engine = await api.getEngineStatus().catch(() => null);
    if (engine) store.set({ engine });
  }, []);

  const startSync = useCallback(async (intent: StartIntent) => {
    const correlationId = clientEventId("start");
    logClientEvent(
      "ui.session.start_clicked",
      {
        sessionId: intent.sessionId,
      },
      correlationId,
    );
    try {
      await api.startSession(intent);
      const fresh = await api.getState();
      store.set({ snapshot: fresh, config: fresh.config });
      logClientEvent("ui.session.start_completed", {}, correlationId);
    } catch (err) {
      const error = err instanceof Error ? err.message : String(err);
      store.set({ error });
      logClientEvent("ui.session.start_failed", { error }, correlationId);
      const fresh = await api.getState().catch(() => null);
      if (fresh) store.set({ snapshot: fresh, config: fresh.config });
    }
  }, []);

  const acceleration = useAutomaticStart(startSync, refreshEngine);
  const accelerationNotice = acceleration.downloadFailed
    ? t("Acceleration setup could not finish. Your current translation setup is still available.")
    : "";
  const { pending: startPending, requestStart } = acceleration;
  // The region names where the player draws its subtitles. Players rarely sit in
  // the same place twice, so starting always asks for it rather than trusting
  // whatever the last session saved.
  const startWithRegion = useCallback(async () => {
    if (awaitingRegion.current || startPending.current) return;
    const prepared = store.get().snapshot;
    const intent = {
      sessionId: prepared?.prepared_session?.session_id ?? null,
      startGeneration: prepared?.start_generation,
    };
    if (!isTauri()) {
      // No desktop shell, so no selector window: the saved region is all there is.
      await requestStart(intent);
      return;
    }
    logClientEvent("ui.session.region_requested");
    awaitingRegion.current = intent;
    try {
      await tauri.openAreaSelector();
    } catch (error) {
      awaitingRegion.current = null;
      store.set({ error: error instanceof Error ? error.message : String(error) });
    }
  }, [startPending, requestStart]);

  useEffect(() => {
    let disposed = false;
    const unlisteners: Array<() => void> = [];
    const attach = async (event: string, handler: () => void): Promise<void> => {
      let unlisten: (() => void) | null = null;
      try {
        unlisten = await tauri.listen(event, handler);
      } catch (err) {
        logClientEvent("ui.shell.listen_failed", { event, error: String(err) });
        return;
      }
      if (!unlisten) return;
      if (disposed) unlisten();
      else unlisteners.push(unlisten);
    };
    void attach("capture-region-selected", () => {
      const intent = awaitingRegion.current;
      if (!intent) return;
      awaitingRegion.current = null;
      void requestStart(intent);
    });
    void attach("capture-region-cancelled", () => {
      if (!awaitingRegion.current) return;
      awaitingRegion.current = null;
      logClientEvent("ui.session.region_cancelled");
    });
    return () => {
      disposed = true;
      unlisteners.forEach((unlisten) => unlisten());
    };
  }, [requestStart]);

  // Presses queue behind each other rather than racing. Finding the right
  // offset is done by pressing repeatedly, and each press sends an absolute
  // value read from the stored config - so two presses that overlap both read
  // the offset before either of them, and the second one lands on the value the
  // first was already asking for.
  const biasWrites = useRef<Promise<void>>(Promise.resolve());
  const onAdjustBias = useCallback((deltaMs: number) => {
    biasWrites.current = biasWrites.current.then(async () => {
      const current = store.get().config;
      if (!current) return;
      // The backend is the authority on the range and the step: it answers with
      // the offset it actually stored, which is what the dock then reads.
      try {
        const saved = await api.putConfig({ sync: { biasMs: current.sync.biasMs + deltaMs } });
        store.set({ config: saved });
        logClientEvent("ui.sync.bias_changed", { biasMs: saved.sync.biasMs });
      } catch (err) {
        store.set({ error: err instanceof Error ? err.message : String(err) });
      }
    });
  }, []);

  const onChangeLang = useCallback(
    async (type: "source" | "target", code: string) => {
      const current = store.get().config;
      if (!current) return;
      const languages = applyLanguageChoice(current.languages, type, code);
      logClientEvent("ui.language.changed", {
        type,
        code,
        source: languages.source,
        target: languages.target,
      });
      try {
        const saved = await api.putConfig({ languages });
        store.set({ config: saved });
        store.resetSelection();
        // Languages are part of the query, so the previous results no longer
        // describe what was asked for. Ask again rather than leaving stale titles.
        const previousQuery = lastSearchedQuery.current;
        if (previousQuery) {
          await runSearch(previousQuery);
        }
      } catch (err) {
        store.set({ error: err instanceof Error ? err.message : String(err) });
      }
    },
    [runSearch],
  );

  const clearSession = useCallback(async () => {
    const correlationId = clientEventId("stop");
    logClientEvent("ui.session.stop_clicked", {}, correlationId);
    try {
      await api.stopSession();
    } catch {
      // stop can 409 if not running — ignore
    }
    try {
      const fresh = await api.getState();
      store.set({ snapshot: fresh, config: fresh.config });
    } catch {
      // ignore
    }
    // The picks stay: the prepared subtitles are still good, and stopping is
    // usually the first half of starting again over a better region.
    logClientEvent("ui.session.stop_completed", {}, correlationId);
  }, []);

  const installEngine = useCallback(async (): Promise<void> => {
    const engine = await api.installEngine().catch(() => null);
    if (engine) store.set({ engine });
  }, []);

  // The engine installs in the background and starts with the first session, so
  // the badge has to keep asking rather than trust the bootstrap snapshot.
  useEffect(() => {
    const busy = engineStatus?.phase === "installing";
    const period = busy ? 1000 : 15000;
    const timer = window.setInterval(() => void refreshEngine(), period);
    return () => window.clearInterval(timer);
  }, [engineStatus?.phase, refreshEngine]);

  const [preferredSettingsSection, setPreferredSettingsSection] = useState<"sources">();
  const openSettingsAt = useCallback(
    (section?: "sources") => {
      if (!startPending.current && store.get().config) {
        setPreferredSettingsSection(section);
        logClientEvent("ui.settings.opened");
        store.set({ manualView: "settings" });
      }
    },
    [startPending],
  );
  const openSettings = useCallback(() => openSettingsAt(), [openSettingsAt]);
  const closeSettings = useCallback(() => {
    logClientEvent("ui.settings.closed");
    store.set({ manualView: null });
  }, []);

  const onSelect = useCallback(() => {
    // Nothing on the target step answers Enter while the source is being read.
    // Falling through would search on a query that is only a list filter here.
    if (tab === "target" && inspectingSource) return;
    const searchable = tab === "titles" || !episodeMatchId;
    if (searchable && query.trim() && query.trim() !== lastSearchedQuery.current) {
      void runSearch(query.trim());
      return;
    }
    if (searchable && activeListLength === 0 && query.trim()) {
      void runSearch(query.trim());
      return;
    }
    if (activeListLength === 0) return;
    const index = Math.max(0, Math.min(cursorIndex, activeListLength - 1));
    if (tab === "titles") {
      const row = titleNavRows[index];
      if (!row) return;
      if (row.kind === "work") onPickWork(row.workId);
      else if (row.kind === "season" && row.seasonNumber != null) {
        onToggleExpandSeason(row.workId, row.seasonNumber);
      } else if (row.kind === "episode" && row.episodeMatchId) {
        onPickEpisode(
          row.workId,
          row.episodeMatchId,
          row.seasonNumber ?? null,
          row.episodeNumber ?? null,
        );
      } else if (
        row.kind === "skeleton_episode" &&
        row.seasonNumber != null &&
        row.episodeNumber != null
      ) {
        void onHydrateEpisode(row.workId, row.seasonNumber, row.episodeNumber);
      }
      return;
    }
    if (tab === "source") {
      const item = sources[index];
      if (item) onPickSource(item.id);
      return;
    }
    if (tab === "target") {
      const item = targets[index];
      if (item) void onPickTarget(item.id);
    }
  }, [
    activeListLength,
    cursorIndex,
    inspectingSource,
    onHydrateEpisode,
    onPickEpisode,
    onPickSource,
    onPickTarget,
    onPickWork,
    onToggleExpandSeason,
    query,
    runSearch,
    sources,
    tab,
    targets,
    titleNavRows,
  ]);

  const onPrimaryConfirm = useCallback(() => {
    // Until an episode is picked the source and target lists have nothing to
    // filter, so whatever is typed is a title to search for.
    if (phase === "home" && (tab === "titles" || !episodeMatchId) && query.trim()) {
      void runSearch(query.trim());
      return;
    }
    if (preparing) return;
    // A session that is ready to run starts from wherever the reader has
    // browsed to. This outranks the picks, which live in the page and are gone
    // after a reload even though the session behind them survives.
    if (phase === "prep" && !preparingReplacement) {
      void startWithRegion();
      return;
    }
    if (!episodeMatchId) return;
    if (tab === "titles") {
      store.set({ tab: "source", cursorIndex: -1 });
      return;
    }
    if (tab === "source" && selectedSourceId) {
      store.set({ tab: "target", cursorIndex: -1 });
    }
  }, [
    phase,
    tab,
    query,
    runSearch,
    startWithRegion,
    preparing,
    preparingReplacement,
    episodeMatchId,
    selectedSourceId,
  ]);

  const onMoveCursor = useCallback(
    (dir: "up" | "down" | "left" | "right") => {
      store.set((s) => {
        if ((dir === "left" || dir === "right") && s.tab !== "titles") {
          const order: PaletteTabId[] = ["titles", "source", "target"];
          const idx = order.indexOf(s.tab);
          const next = order[(idx + (dir === "right" ? 1 : -1) + order.length) % order.length];
          return { tab: next, cursorIndex: cursorForTab(next) };
        }
        const list =
          s.tab === "titles"
            ? titleListLength
            : s.tab === "source"
              ? sources.length
              : targets.length;
        if (list === 0) return {};
        if (s.cursorIndex === -1) {
          return { cursorIndex: dir === "up" || dir === "left" ? list - 1 : 0 };
        }
        const titleRow =
          s.tab === "titles" && s.cursorIndex >= 0 ? titleNavRows[s.cursorIndex] : null;
        // An open card spans the grid, so its seasons sit directly below it, and
        // the row before a card that follows it is that card's last nested row.
        // Moving by grid columns there jumped over every season and episode.
        const intoOpenCard =
          (dir === "down" && titleRow?.workId === s.expandedWorkId) ||
          (s.tab === "titles" &&
            dir === "up" &&
            s.cursorIndex > 0 &&
            titleNavRows[s.cursorIndex - 1].kind !== "work");
        if (
          s.tab === "titles" &&
          titleGridColumns > 1 &&
          titleRow?.kind === "work" &&
          !intoOpenCard
        ) {
          const workPosition = titleWorkRowIndices.indexOf(s.cursorIndex);
          if (workPosition === -1) return {};
          const openPosition = titleWorkRowIndices.findIndex(
            (index) => titleNavRows[index].workId === s.expandedWorkId,
          );
          // An open card further down starts a grid row of its own, so it is the
          // next thing below every card in the row above it.
          if (
            dir === "down" &&
            openPosition > workPosition &&
            openPosition < workPosition + titleGridColumns
          ) {
            return { cursorIndex: titleWorkRowIndices[openPosition] };
          }
          const delta =
            dir === "down"
              ? titleGridColumns
              : dir === "up"
                ? -titleGridColumns
                : dir === "right"
                  ? 1
                  : -1;
          const nextWorkPosition = Math.max(
            0,
            Math.min(titleWorkRowIndices.length - 1, workPosition + delta),
          );
          return { cursorIndex: titleWorkRowIndices[nextWorkPosition] };
        }
        const step = dir === "up" || dir === "left" ? -1 : 1;
        const next = (s.cursorIndex + step + list) % list;
        return { cursorIndex: next };
      });
    },
    [
      titleListLength,
      sources.length,
      targets.length,
      titleGridColumns,
      titleNavRows,
      titleWorkRowIndices,
      cursorForTab,
    ],
  );

  /** Moves one step, or reports that the palette is at its first or last tab. */
  const onCycleTab = useCallback(
    (dir: 1 | -1): boolean => {
      const order: PaletteTabId[] = ["titles", "source", "target"];
      const next = order[order.indexOf(store.get().tab) + dir];
      if (!next) return false;
      store.set({ tab: next, cursorIndex: cursorForTab(next) });
      return true;
    },
    [cursorForTab],
  );

  useKeybinds({
    onFocusPalette: () => {
      if (!store.get().manualView) focusPalette();
    },
    onCycleTab: (dir) => !store.get().manualView && onCycleTab(dir),
    onMoveCursor: (dir) => {
      if (!store.get().manualView) onMoveCursor(dir);
    },
    onPrimaryConfirm: () => {
      if (!store.get().manualView) void onPrimaryConfirm();
    },
    onSelect: () => {
      if (!store.get().manualView) onSelect();
    },
    onOpenSettings: openSettings,
    onClearSession: () => {
      if (!store.get().manualView) void clearSession();
    },
  });

  // --- Render ---

  const configuredSources = countEnabledSources(config);
  const isEmpty = phase === "home" && isFirstLaunch(config) && !firstLaunchDismissed;
  const sourceNotices = buildSourceNotices(config, snapshot?.warning_message ?? "");

  // One place for both: an action that failed in the studio and a failure the
  // backend is reporting. Neither had anywhere to appear before.
  const paletteError = actionError ?? (snapshot?.error_message || null);

  const isCompact = phase === "prep" || phase === "live";
  const isIdle = phase === "home" && filteredWorks.length === 0 && sources.length === 0;

  const selectedWork = works.find((w) => w.id === selectedWorkId) ?? null;
  const prepTitleLabel = selectedWork?.title ?? null;
  const prepFoundLabel = selectedWork
    ? selectedWork.totalSubtitles > 0
      ? t("{count} subtitles", { count: selectedWork.totalSubtitles.toLocaleString() })
      : selectedWork.type
    : "—";
  const palettePhase = settingsVisible ? "settings" : phase;

  // The palette's height moves with its filter rows and result count, so the
  // cards below it are placed from a measurement rather than a fixed offset.
  useEffect(() => {
    const box = paletteBoxRef.current;
    if (!box) return;
    const measure = (): void => setPaletteHeight(box.offsetHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, [phase]);

  useEffect(() => {
    const background = backgroundRef.current as (HTMLDivElement & { inert?: boolean }) | null;
    if (!background) return;
    if (settingsVisible) {
      background.setAttribute("inert", "");
    } else {
      background.removeAttribute("inert");
    }
  }, [settingsVisible]);

  return (
    <div
      style={{
        position: "relative",
        width: "100vw",
        height: "100vh",
        // `clip`, not `hidden`: the decorative glows extend past the right edge,
        // and `hidden` would leave a scrollable box with no scrollbar — focus
        // inside it then scrolls the whole app sideways with no way back.
        overflow: "clip",
      }}
    >
      <Backdrop />
      <div
        ref={backgroundRef}
        aria-hidden={settingsVisible}
        style={{
          position: "absolute",
          inset: 0,
          pointerEvents: settingsVisible ? "none" : "auto",
        }}
      >
        {phase !== "live" && (
          <TopBar
            phase={phase}
            wsConnected={wsConnected}
            engineStatus={engineStatus}
            sourcesCount={configuredSources}
            onOpenSettings={openSettings}
            onClearSession={
              selectedEpisodeMatchId || snapshot?.prepared_session
                ? () => void clearSession()
                : undefined
            }
          />
        )}
        {phase !== "live" && sourceNotices.length > 0 && (
          <SourceHealthStrip
            notices={sourceNotices}
            compact={isCompact}
            onOpenSettings={() => openSettingsAt("sources")}
          />
        )}
        {isEmpty && !query && (
          <EmptyState
            sourceLabel={languageLabel(config?.languages.source)}
            targetLabel={languageLabel(config?.languages.target)}
            onOpenPalette={focusPalette}
          />
        )}

        {phase !== "live" && (
          <div
            ref={paletteBoxRef}
            style={{
              position: "absolute",
              top: isCompact ? COMPACT_PALETTE_TOP : isIdle ? 210 : 88,
              // Centred in every phase so only the width animates. Swapping the
              // horizontal anchor instead would snap `left` while `transform` was
              // still easing, throwing the palette off the side of the screen.
              left: "50%",
              transform: "translateX(-50%)",
              width: isCompact ? "calc(100vw - 40px)" : "min(920px, calc(100vw - 28px))",
              // Above the search notice, which is advisory and would otherwise
              // cover the language dropdown that opens under the chips.
              zIndex: 8,
              transition:
                "top 520ms cubic-bezier(.22, 1.3, .36, 1), width 280ms cubic-bezier(.2,.7,.3,1)",
            }}
          >
            {!isCompact && !isEmpty && (
              <div style={{ textAlign: "center", marginBottom: 26 }}>
                <div
                  style={{
                    fontSize: 13,
                    fontWeight: 700,
                    letterSpacing: 3.2,
                    color: "var(--text-label)",
                    textTransform: "uppercase",
                  }}
                >
                  {t("Meowcal Studio")}
                </div>
                <h1
                  className="display-serif"
                  style={{
                    margin: "10px 0 0",
                    fontSize: 52,
                    fontWeight: 500,
                    letterSpacing: -1.2,
                    lineHeight: 1.1,
                    color: "var(--text-heading)",
                  }}
                >
                  {t("What are you watching?")}
                </h1>
              </div>
            )}
            {!isEmpty && (
              <Palette
                phase={palettePhase}
                compact={isCompact}
                query={query}
                onQueryChange={onQueryChange}
                tab={tab}
                onTabChange={onTabChange}
                works={filteredWorks}
                totalWorksCount={works.length}
                titleMediaFilter={titleMediaFilter}
                selectedSeasonFilters={selectedSeasonFilters}
                availableSeasonNumbers={availableSeasonNumbers}
                onTitleMediaFilterChange={onTitleMediaFilterChange}
                onToggleSeasonFilter={onToggleSeasonFilter}
                onClearSeasonFilters={onClearSeasonFilters}
                sources={sources}
                targets={targets}
                inspectingSource={inspectingSource}
                selectedWorkId={selectedWorkId}
                expandedWorkId={expandedWorkId}
                expandedSeasonNumber={expandedSeasonNumber}
                selectedEpisodeMatchId={selectedEpisodeMatchId}
                selectedSourceId={selectedSourceId}
                selectedTargetId={selectedTargetId}
                cursorIndex={cursorIndex}
                onCursorChange={(index) => store.set({ cursorIndex: index })}
                onToggleExpandWork={onToggleExpandWork}
                onToggleExpandSeason={onToggleExpandSeason}
                onPickWork={onPickWork}
                onPickEpisode={onPickEpisode}
                onHydrateEpisode={(workId, season, episode) =>
                  void onHydrateEpisode(workId, season, episode)
                }
                onPickSource={onPickSource}
                onPickTarget={(id) => void onPickTarget(id)}
                onTranslateScreen={
                  config &&
                  !searching &&
                  !works.length &&
                  (!configuredSources || lastSearchedQuery.current)
                    ? () => void onPickTarget(null)
                    : null
                }
                onPrimary={() => void onPrimaryConfirm()}
                inputRef={inputRef}
                sourceLang={sourceLang}
                targetLang={targetLang}
                searching={searching}
                searchStatusMessage={searchStatusMessage}
                hydrating={hydrating}
                emptyLookups={emptyLookups}
                errorMessage={paletteError}
                searchedQuery={lastSearchedQuery.current}
                onRetrySearch={lastSearchedQuery.current || query.trim() ? retrySearch : null}
                onDismissError={dismissError}
                preparing={preparing}
                preparingReplacement={preparingReplacement}
                langOptions={(languages?.sourceTarget ?? []) as LanguageOption[]}
                onChangeLang={(type, code) => void onChangeLang(type, code)}
              />
            )}
          </div>
        )}

        {phase === "prep" && (
          <div
            style={{
              position: "absolute",
              top: COMPACT_PALETTE_TOP + paletteHeight + 16,
              left: 20,
              right: 20,
              bottom: 20,
              display: "grid",
              // Side by side while both fit, stacked in a narrow window. A short
              // window scrolls here: the session card holds the editor and the
              // start hint, and the page itself never scrolls.
              gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 340px), 1fr))",
              gridAutoRows: "minmax(min-content, 1fr)",
              overflowY: "auto",
              gap: 16,
            }}
          >
            <PrepCard
              titleLabel={prepTitleLabel}
              foundLabel={prepFoundLabel}
              source={sources.find((s) => s.id === selectedSourceId) ?? null}
              target={targets.find((t) => t.id === selectedTargetId) ?? null}
              prepared={snapshot?.prepared_session ?? null}
              gapFill={snapshot?.gap_fill ?? null}
              onPickTarget={(resultId) => void onPickTarget(resultId)}
            />
            <PreviewCard
              line={liveLines[liveLines.length - 1] ?? null}
              targetLanguage={targetLang}
            />
          </div>
        )}

        {phase === "live" && (
          <LiveView
            warning={snapshot?.warning_message.trim() || accelerationNotice}
            biasMs={config?.sync.biasMs ?? 0}
            onAdjustBias={onAdjustBias}
            onStop={() => void clearSession()}
            onSelectRegion={() => void tauri.openAreaSelector()}
            onOpenSettings={openSettings}
          />
        )}
      </div>

      {config && (
        <SettingsView
          initialConfig={config}
          preferredSection={preferredSettingsSection}
          onClose={closeSettings}
          open={showSettings}
          engine={engineStatus}
          onInstallEngine={() => void installEngine()}
          refreshEngine={refreshEngine}
          syncing={snapshot?.status === "running"}
        />
      )}

      {acceleration.offer && (
        <AccelerationOffer
          profile={acceleration.offer.profile}
          engine={engineStatus}
          downloading={acceleration.downloading}
          onChoose={(download) => void acceleration.choose(download)}
        />
      )}
      {accelerationNotice && phase !== "live" && !settingsVisible && (
        <div className="acceleration-notice" role="status">
          {accelerationNotice}
          <button type="button" onClick={() => acceleration.setDownloadFailed(false)}>
            {t("Dismiss")}
          </button>
        </div>
      )}

      <UpdatePrompt visible={phase !== "live" && !settingsVisible} />

      {bootstrapError && (
        <div
          style={{
            position: "absolute",
            bottom: 16,
            left: 16,
            right: 16,
            padding: "12px 16px",
            borderRadius: 10,
            background: "var(--danger-soft)",
            border: "1px solid var(--danger-ring)",
            color: "var(--danger-text)",
            fontSize: 13,
          }}
        >
          {t("Could not load the studio: {details}", { details: localizeError(bootstrapError) })}
        </div>
      )}
    </div>
  );
}

interface SourceNotice {
  id: string;
  label: string;
  detail: string;
  tone: "warn" | "info";
}

function SourceHealthStrip({
  notices,
  compact,
  onOpenSettings,
}: {
  notices: SourceNotice[];
  compact: boolean;
  onOpenSettings: () => void;
}): JSX.Element {
  return (
    <div className="source-health-strip" data-compact={compact} aria-live="polite">
      <span className="source-health-dot" aria-hidden />
      <span className="source-health-text" title={notices[0].detail || notices[0].label}>
        {notices[0].detail || notices[0].label}
      </span>
      {notices.length > 1 && <span className="source-health-count">+{notices.length - 1}</span>}
      <button
        className="source-health-button"
        type="button"
        onClick={onOpenSettings}
        aria-label={t("Open subtitle source settings")}
      >
        {t("Set up sources")}
      </button>
    </div>
  );
}

function buildSourceNotices(config: BackendConfig | null, warning: string): SourceNotice[] {
  const notices: SourceNotice[] = [];
  if (!config) return notices;
  const sources = config.subtitleSources;
  if (sources.opensubtitles.enabled && !sources.opensubtitles.apiKey) {
    notices.push({
      id: "opensubtitles-key",
      label: t("OpenSubtitles key missing"),
      detail: t("OpenSubtitles is enabled but skipped until an API key is saved."),
      tone: "warn",
    });
  }
  if (sources.subdl.enabled && !sources.subdl.apiKey) {
    notices.push({
      id: "subdl-key",
      label: t("SubDL key missing"),
      detail: t("SubDL is enabled but skipped until an API key is saved."),
      tone: "warn",
    });
  }
  if (sources.assrt.enabled && !sources.assrt.token) {
    notices.push({
      id: "assrt-token",
      label: t("ASSRT token missing"),
      detail: t("ASSRT is skipped; Chinese subtitle coverage can be thin."),
      tone: "warn",
    });
  }
  if (countEnabledSources(config) === 0) {
    notices.unshift({
      id: "no-source",
      label: t("No subtitle source ready"),
      detail: t("Enable a source and save its key or token before searching."),
      tone: "warn",
    });
  }
  // The strip shows one notice; the session's own warning is the current one.
  const detail = localizeMessage(warning.trim());
  if (detail) notices.unshift({ id: "backend-warning", label: t("Warning"), detail, tone: "info" });
  return notices;
}

function isFirstLaunch(config: BackendConfig | null): boolean {
  if (!config) return false;
  const region = config.capture.region;
  return region[2] === 0 && region[3] === 0;
}

function countEnabledSources(config: BackendConfig | null): number {
  if (!config) return 0;
  const s = config.subtitleSources;
  let n = 0;
  if (s.opensubtitles.enabled && s.opensubtitles.apiKey) n++;
  if (s.subdl.enabled && s.subdl.apiKey) n++;
  if (s.assrt.enabled && s.assrt.token) n++;
  return n;
}

function languageLabel(code: string | undefined): string {
  if (!code) return "—";
  const map: Record<string, string> = {
    en: "English",
    "en-US": "English",
    zh: "Chinese",
    "zh-CN": "Simplified Chinese",
    "zh-TW": "Traditional Chinese",
    ja: "Japanese",
    ko: "Korean",
    es: "Spanish",
    fr: "French",
    de: "German",
  };
  return map[code] ? t(map[code]) : code;
}

function collectSeasonNumbers(works: WorkItem[]): number[] {
  const numbers = new Set<number>();
  for (const work of works) {
    if (work.mediaType !== "series") continue;
    for (const season of work.seasons) {
      numbers.add(season.seasonNumber);
    }
  }
  return [...numbers].sort((a, b) => a - b);
}

function filterWorks(
  works: WorkItem[],
  mediaFilter: TitleMediaFilter,
  seasonFilters: number[],
  seasonScopeWorkId: string | null,
): WorkItem[] {
  const seasonSet = new Set(seasonFilters);
  return works.flatMap((work) => {
    if (mediaFilter === "movie" && work.mediaType !== "movie") return [];
    if (mediaFilter === "series" && work.mediaType !== "series") return [];
    if (mediaFilter === "specials" && !isSpecialWork(work)) return [];
    if (seasonSet.size > 0 && seasonScopeWorkId && work.id !== seasonScopeWorkId) return [];

    if (work.mediaType !== "series" || seasonSet.size === 0) return [work];

    const seasons = work.seasons.filter((season) => seasonSet.has(season.seasonNumber));
    if (seasons.length === 0) return [];
    const totalEpisodes = seasons.reduce((sum, season) => sum + season.episodes.length, 0);
    const totalSubtitles = seasons.reduce((sum, season) => sum + season.subtitlesCount, 0);
    return [
      {
        ...work,
        seasons,
        totalEpisodes,
        totalSubtitles,
        expandable: seasons.some((season) => season.episodes.length > 0),
      },
    ];
  });
}

function findSeasonFilterScopeWork(
  works: WorkItem[],
  selectedWorkId: string | null,
  expandedWorkId: string | null,
): WorkItem | null {
  const ids = [expandedWorkId, selectedWorkId].filter(Boolean);
  for (const id of ids) {
    const work = works.find((item) => item.id === id && item.mediaType === "series");
    if (work) return work;
  }
  return works.find((work) => work.mediaType === "series") ?? null;
}

function isSpecialWork(work: WorkItem): boolean {
  if (work.mediaType === "series" && work.seasons.some((season) => season.seasonNumber <= 0)) {
    return true;
  }
  return /\b(ova|oad|ona|special|specials)\b/i.test(work.title);
}

function useViewportWidth(): number {
  const [width, setWidth] = useState(() =>
    typeof window === "undefined" ? 1024 : window.innerWidth,
  );

  useEffect(() => {
    const onResize = (): void => setWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  return width;
}
