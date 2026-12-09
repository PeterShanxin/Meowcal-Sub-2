import type { JSX } from "react";
import { forwardRef, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, RefObject } from "react";
import type {
  LanguageOption,
  PaletteTabId,
  Phase,
  SourceItem,
  TargetItem,
  TitleMediaFilter,
  WorkItem,
  WorkSeasonItem,
} from "../lib/types";
import { localizeError, localizeMessage, t } from "../i18n";
import { DisclosureChevron, InfoChipRow, Kbd, PaletteTabs } from "./primitives";
import { episodeHydrateKey, seasonHydrateKey } from "../state/mappers";

interface PaletteProps {
  phase: Phase;
  compact: boolean;
  query: string;
  onQueryChange: (v: string) => void;
  tab: PaletteTabId;
  onTabChange: (v: PaletteTabId) => void;
  works: WorkItem[];
  totalWorksCount: number;
  titleMediaFilter: TitleMediaFilter;
  selectedSeasonFilters: number[];
  availableSeasonNumbers: number[];
  onTitleMediaFilterChange: (v: TitleMediaFilter) => void;
  onToggleSeasonFilter: (seasonNumber: number) => void;
  onClearSeasonFilters: () => void;
  sources: SourceItem[];
  targets: TargetItem[];
  selectedWorkId: string | null;
  expandedWorkId: string | null;
  expandedSeasonNumber: number | null;
  selectedEpisodeMatchId: string | null;
  selectedSourceId: string | null;
  selectedTargetId: string | null;
  cursorIndex: number;
  onCursorChange: (index: number) => void;
  onToggleExpandWork: (id: string) => void;
  onToggleExpandSeason: (workId: string, seasonNumber: number) => void;
  onPickWork: (id: string) => void;
  onPickEpisode: (
    workId: string,
    matchId: string,
    season: number | null,
    episode: number | null,
  ) => void;
  onHydrateEpisode: (workId: string, season: number, episode: number) => void;
  onPickSource: (id: string) => void;
  onPickTarget: (id: string) => void;
  onTranslateScreen: (() => void) | null;
  onPrimary: () => void;
  inputRef: RefObject<HTMLInputElement | null>;
  sourceLang: string;
  targetLang: string;
  searching: boolean;
  /** The chosen source is being read to see whether it answers itself. */
  inspectingSource: boolean;
  searchStatusMessage: string | null;
  hydrating: string[];
  emptyLookups: string[];
  errorMessage: string | null;
  /** The last title searched for, so an empty list can say it was searched. */
  searchedQuery: string;
  onRepair?: () => void;
  onRetrySearch: (() => void) | null;
  onDismissError: () => void;
  preparing: boolean;
  preparingReplacement: boolean;
  langOptions: LanguageOption[];
  onChangeLang: (type: "source" | "target", code: string) => void;
}

export function Palette(props: PaletteProps): JSX.Element {
  const {
    phase,
    compact,
    query,
    onQueryChange,
    tab,
    onTabChange,
    works,
    totalWorksCount,
    titleMediaFilter,
    selectedSeasonFilters,
    availableSeasonNumbers,
    onTitleMediaFilterChange,
    onToggleSeasonFilter,
    onClearSeasonFilters,
    sources,
    targets,
    selectedWorkId,
    expandedWorkId,
    expandedSeasonNumber,
    selectedEpisodeMatchId,
    selectedSourceId,
    selectedTargetId,
    cursorIndex,
    onCursorChange,
    onToggleExpandWork,
    onToggleExpandSeason,
    onPickWork,
    onPickEpisode,
    onHydrateEpisode,
    onPickSource,
    onPickTarget,
    onTranslateScreen,
    onPrimary,
    inputRef,
    sourceLang,
    targetLang,
    searching,
    inspectingSource,
    searchStatusMessage,
    hydrating,
    emptyLookups,
    errorMessage,
    searchedQuery,
    onRetrySearch,
    onRepair,
    onDismissError,
    preparing,
    preparingReplacement,
    langOptions,
    onChangeLang,
  } = props;

  const [openDrop, setOpenDrop] = useState<"source" | "target" | null>(null);
  const [focused, setFocused] = useState(false);
  const langRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const resultOwnsFocus = useRef(false);
  const titleResultsKey = useMemo(
    () => works.map((w) => `${w.id}:${w.title}:${w.totalSubtitles}:${w.posterUrl ?? ""}`).join("|"),
    [works],
  );

  useEffect(() => {
    // Removing a focused row during tab changes does not emit focusin. Preserve
    // ownership until focus or a pointer action actually moves outside the list.
    const trackFocus = (event: Event) => {
      const inside = !!listRef.current?.contains(event.target as Node);
      if (event.type !== "pointerdown" || !inside) resultOwnsFocus.current = inside;
    };
    document.addEventListener("focusin", trackFocus);
    document.addEventListener("pointerdown", trackFocus);
    return () => {
      document.removeEventListener("focusin", trackFocus);
      document.removeEventListener("pointerdown", trackFocus);
    };
  }, []);

  useEffect(() => {
    const container = listRef.current;
    if (!container) return;
    const target = container.querySelector(
      `[data-cursor-row="${resultOwnsFocus.current ? Math.max(0, cursorIndex) : cursorIndex}"]`,
    ) as HTMLElement | null;
    if (!target) {
      if (resultOwnsFocus.current) inputRef.current?.focus();
      return;
    }
    if (resultOwnsFocus.current) target.focus({ preventScroll: true });
    const cTop = container.scrollTop;
    const cBottom = cTop + container.clientHeight;
    const tTop = target.offsetTop;
    const tBottom = tTop + target.offsetHeight;
    if (tTop < cTop) container.scrollTop = tTop;
    else if (tBottom > cBottom) container.scrollTop = tBottom - container.clientHeight;
  }, [cursorIndex, tab, inputRef]);

  useEffect(() => {
    if (!openDrop) return;
    const close = (e: MouseEvent) => {
      if (langRef.current && !langRef.current.contains(e.target as Node)) {
        setOpenDrop(null);
      }
    };
    const closeOnEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenDrop(null);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [openDrop]);

  useEffect(() => {
    if (phase !== "home" && phase !== "prep") return;
    const inp = inputRef.current;
    if (!inp) return;
    const focusNow = () => {
      try {
        window.focus();
      } catch {
        // ignore cross-origin/webview restrictions
      }
      inp.focus();
      inp.select();
    };
    focusNow();
    // The retries are for a webview that is not ready to take focus yet. Once
    // the viewer has moved focus somewhere, pulling it back would undo a Tab.
    const retry = () => {
      const active = document.activeElement;
      if (!active || active === document.body || active === inp) focusNow();
    };
    const delays = [50, 150, 400, 900];
    const timers = delays.map((d) => window.setTimeout(retry, d));
    window.addEventListener("focus", retry);
    document.addEventListener("visibilitychange", retry);
    return () => {
      timers.forEach((t) => window.clearTimeout(t));
      window.removeEventListener("focus", retry);
      document.removeEventListener("visibilitychange", retry);
    };
  }, [inputRef, phase]);

  const hasSelectedEpisode = !!selectedEpisodeMatchId;
  // A row lookup marks its own row; only a query search speaks for the list.
  const listSearching = searching && hydrating.length === 0;
  const tabs = [
    { id: "titles", label: t("Titles"), count: works.length },
    {
      id: "source",
      label: t("Source"),
      count: hasSelectedEpisode ? sources.filter((item) => item.raw).length : 0,
    },
    { id: "target", label: t("Target"), count: hasSelectedEpisode ? targets.length : 0 },
  ];

  // With no episode picked there is nothing to filter, so the box is still the
  // title search however the tabs happen to be sitting.
  const placeholder = !hasSelectedEpisode
    ? t("Search for a title…")
    : tab === "source"
      ? t("Filter source subtitles…")
      : tab === "target"
        ? t("Filter target subtitles…")
        : t("Search for a title…");

  const pickedSource = sources.find((item) => item.id === selectedSourceId) ?? null;
  const pickedTarget = targets.find((item) => item.id === selectedTargetId) ?? null;
  const sourceLabel = pickedSource?.file ?? null;
  const targetLabel = pickedTarget?.title ?? pickedTarget?.file ?? null;
  const canStart = phase === "prep" && !preparingReplacement && !preparing;
  const translateScreen = !hasSelectedEpisode && !canStart ? onTranslateScreen : null;
  const stage: "source" | "target" | "start" = canStart
    ? "start"
    : tab === "titles"
      ? "source"
      : tab === "source"
        ? "target"
        : "start";
  const primaryLabel = preparing
    ? t("Preparing")
    : translateScreen
      ? t("Translate on-screen subtitles")
      : stage === "source"
        ? t("Select source subtitle")
        : stage === "target"
          ? t("Select target subtitle")
          : t("Start OCR and sync");
  const primaryEnabled =
    !preparing &&
    (!!translateScreen || stage === "source" || (stage === "target" ? !!sourceLabel : canStart));
  const startHint = preparing
    ? t("Downloading the subtitles you picked…")
    : stage === "source"
      ? t("The subtitles burned into the picture")
      : stage === "target"
        ? sourceLabel
          ? t("The language you want to read")
          : t("Pick a source subtitle first")
        : canStart
          ? t("Draw the on-screen subtitle area, then sync starts")
          : t("Pick a target subtitle first");

  return (
    <div
      className="glass-panel"
      style={{
        borderRadius: compact ? 12 : 16,
        overflow: "hidden",
        boxShadow: compact
          ? "0 8px 28px rgba(0,0,0,0.35)"
          : "0 32px 80px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,255,255,0.03) inset",
      }}
    >
      <div
        style={{
          position: "relative",
          display: "flex",
          alignItems: "center",
          gap: 14,
          padding: compact ? "14px 18px" : "22px 24px",
          borderBottom: `1px solid ${focused ? "var(--accent-ring)" : "rgba(255,255,255,0.05)"}`,
          background: focused
            ? "linear-gradient(180deg, rgba(255,185,90,0.04), rgba(255,185,90,0) 70%)"
            : "transparent",
          boxShadow: focused ? "inset 0 -1px 0 0 var(--accent-hex)" : "none",
          transition: "border-color 220ms ease, box-shadow 220ms ease, background 220ms ease",
        }}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 16 16"
          fill="none"
          stroke={focused ? "var(--accent-hex)" : "#8a8a96"}
          strokeWidth="1.5"
          aria-hidden
          style={{ transition: "stroke 220ms ease", flexShrink: 0 }}
        >
          <circle cx="7" cy="7" r="5" />
          <path d="M11 11l3.5 3.5" />
        </svg>
        <input
          ref={inputRef}
          autoFocus
          data-palette="true"
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          onFocus={(e) => {
            setFocused(true);
            e.currentTarget.select();
          }}
          onBlur={() => setFocused(false)}
          placeholder={placeholder}
          style={{
            flex: 1,
            minWidth: 0,
            border: "none",
            background: "transparent",
            outline: "none",
            fontSize: compact ? 16 : 22,
            color: "var(--text-heading)",
            padding: 0,
            fontWeight: 400,
            caretColor: "var(--accent-hex)",
            letterSpacing: 0.1,
          }}
        />
        {searching && <div className="search-shimmer" aria-hidden />}
        <div
          ref={langRef}
          style={{ position: "relative", display: "flex", gap: 6, alignItems: "center" }}
        >
          <button
            type="button"
            aria-label={t("Source language: {language}", { language: sourceLang })}
            aria-expanded={openDrop === "source"}
            onClick={() => setOpenDrop(openDrop === "source" ? null : "source")}
            style={{
              padding: "4px 8px",
              background:
                openDrop === "source" ? "rgba(255,255,255,0.08)" : "rgba(255,255,255,0.04)",
              borderRadius: 5,
              fontSize: 11,
              color: "#a8a8b2",
              border: "1px solid rgba(255,255,255,0.06)",
              textTransform: "uppercase",
              cursor: "pointer",
              userSelect: "none",
            }}
          >
            {sourceLang}
          </button>
          <svg
            width="12"
            height="10"
            viewBox="0 0 12 10"
            fill="none"
            stroke="#6a6a76"
            strokeWidth="1.3"
            aria-hidden
          >
            <path d="M1 5h8M7 1l4 4-4 4" />
          </svg>
          <button
            type="button"
            aria-label={t("Target language: {language}", { language: targetLang })}
            aria-expanded={openDrop === "target"}
            onClick={() => setOpenDrop(openDrop === "target" ? null : "target")}
            style={{
              padding: "4px 8px",
              background: openDrop === "target" ? "var(--accent-hex)" : "var(--accent-tint)",
              color: "var(--accent-text)",
              borderRadius: 5,
              fontSize: 11,
              border: "1px solid var(--accent-ring)",
              cursor: "pointer",
              userSelect: "none",
            }}
          >
            {targetLang}
          </button>
          {openDrop && langOptions.length > 0 && (
            <div
              style={{
                position: "absolute",
                top: "calc(100% + 6px)",
                right: 0,
                minWidth: 180,
                background: "#1a1a24",
                border: "1px solid rgba(255,255,255,0.1)",
                borderRadius: 8,
                boxShadow: "0 12px 32px rgba(0,0,0,0.5)",
                zIndex: 100,
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  padding: "6px 10px 4px",
                  fontSize: 10,
                  color: "var(--text-label)",
                  textTransform: "uppercase",
                  letterSpacing: 1,
                }}
              >
                {openDrop === "source" ? t("Source language") : t("Target language")}
              </div>
              {langOptions.map((opt) => {
                const active =
                  openDrop === "source"
                    ? opt.code.toLowerCase() === sourceLang.toLowerCase()
                    : opt.code.toLowerCase() === targetLang.toLowerCase();
                return (
                  <button
                    type="button"
                    key={opt.code}
                    aria-pressed={active}
                    onClick={() => {
                      onChangeLang(openDrop, opt.code);
                      setOpenDrop(null);
                    }}
                    style={{
                      width: "100%",
                      border: "none",
                      textAlign: "left",
                      padding: "8px 12px",
                      fontSize: 13,
                      color: active ? "var(--accent-text)" : "var(--text-body)",
                      background: active ? "var(--accent-tint)" : "transparent",
                      cursor: "pointer",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                    }}
                    onMouseEnter={(e) => {
                      if (!active) e.currentTarget.style.background = "rgba(255,255,255,0.04)";
                    }}
                    onMouseLeave={(e) => {
                      if (!active) e.currentTarget.style.background = "transparent";
                    }}
                  >
                    <span>{t(opt.label)}</span>
                    <span
                      style={{
                        fontSize: 10,
                        color: "var(--text-label)",
                        textTransform: "uppercase",
                      }}
                    >
                      {opt.code}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <PaletteTabs tabs={tabs} active={tab} onChange={(id) => onTabChange(id as PaletteTabId)} />

      {errorMessage && (
        <ErrorBar
          message={errorMessage}
          onRetry={onRetrySearch}
          onRepair={onRepair}
          onDismiss={onDismissError}
        />
      )}

      {tab === "titles" && totalWorksCount > 0 && (
        <TitleFilters
          mediaFilter={titleMediaFilter}
          selectedSeasons={selectedSeasonFilters}
          availableSeasons={availableSeasonNumbers}
          filteredCount={works.length}
          totalCount={totalWorksCount}
          searching={listSearching}
          statusMessage={searchStatusMessage}
          onMediaFilterChange={onTitleMediaFilterChange}
          onToggleSeason={onToggleSeasonFilter}
          onClearSeasons={onClearSeasonFilters}
        />
      )}

      <div
        ref={listRef}
        onFocusCapture={(event) => {
          const row = (event.target as HTMLElement).closest<HTMLElement>("[data-cursor-row]");
          if (row && Number(row.dataset.cursorRow) !== cursorIndex) {
            onCursorChange(Number(row.dataset.cursorRow));
          }
        }}
        onClickCapture={(event) => {
          const row = (event.target as HTMLElement).closest("[data-cursor-row]");
          if (event.detail === 0 && row && row.getAttribute("aria-disabled") !== "true") {
            inputRef.current?.focus();
          }
        }}
        style={{ maxHeight: compact ? 280 : 420, overflow: "auto", position: "relative" }}
      >
        {tab === "titles" && (
          <div
            className={`results-shell ${listSearching && works.length > 0 ? "is-refreshing" : ""}`}
          >
            <div key={titleResultsKey} className="results-content">
              <WorkList
                items={works}
                selectedWorkId={selectedWorkId}
                expandedWorkId={expandedWorkId}
                expandedSeasonNumber={expandedSeasonNumber}
                selectedEpisodeMatchId={selectedEpisodeMatchId}
                cursorIndex={cursorIndex}
                onToggleExpandWork={onToggleExpandWork}
                onToggleExpandSeason={onToggleExpandSeason}
                onPickWork={onPickWork}
                onPickEpisode={onPickEpisode}
                onHydrateEpisode={onHydrateEpisode}
                searching={searching}
                searchStatusMessage={searchStatusMessage}
                hydrating={hydrating}
                emptyLookups={emptyLookups}
                emptyHint={
                  totalWorksCount > 0
                    ? t("No titles match these filters")
                    : errorMessage
                      ? t("No results — the search did not finish")
                      : searchedQuery
                        ? t("No titles found for “{query}”", { query: searchedQuery })
                        : undefined
                }
              />
            </div>
          </div>
        )}
        {tab === "source" &&
          (hasSelectedEpisode ? (
            <SubList
              items={sources}
              selectedId={selectedSourceId}
              cursorIndex={cursorIndex}
              onPick={onPickSource}
            />
          ) : (
            <EmptyTab hint={t("Pick a title (and episode) first")} />
          ))}
        {tab === "target" &&
          (!hasSelectedEpisode ? (
            <EmptyTab hint={t("Pick a title (and episode) first")} />
          ) : inspectingSource ? (
            // The chosen source may answer itself, and only reading it says so.
            // Offering the list before the answer lands would invite a choice
            // that the row about to appear at the top of it makes unnecessary.
            <EmptyTab hint={t("Reading the source subtitles…")} />
          ) : (
            <TargetList
              items={targets}
              selectedId={selectedTargetId}
              cursorIndex={cursorIndex}
              onPick={onPickTarget}
            />
          ))}
      </div>

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "flex-end",
          alignItems: "center",
          gap: 12,
          padding: "12px 20px",
          borderTop: "1px solid rgba(255,255,255,0.05)",
          fontSize: 12.5,
          color: "var(--text-label)",
        }}
      >
        {/* The step button is the one thing here a narrow window cannot lose. */}
        <span className="palette-key-hints">
          <Kbd dim>↑↓←→</Kbd>
          <span>{t("Navigate")}</span>
          <Kbd dim>↵</Kbd>
          <span>{t("Select")}</span>
        </span>
        <div style={{ flex: 1 }} />
        {hasSelectedEpisode || canStart || translateScreen ? (
          <>
            {sourceLabel && (
              <PickedChip
                label={t("Source")}
                value={sourceLabel}
                active={tab === "source"}
                onClick={() => onTabChange("source")}
              />
            )}
            {targetLabel && (
              <PickedChip
                label={t("Target")}
                value={targetLabel}
                active={tab === "target"}
                onClick={() => onTabChange("target")}
              />
            )}
            <button
              type="button"
              className="accent-button"
              onClick={translateScreen ?? onPrimary}
              disabled={!primaryEnabled}
              title={translateScreen ? undefined : startHint}
              style={{
                ...primaryStyle,
                flexShrink: 0,
                whiteSpace: "nowrap",
                opacity: primaryEnabled ? 1 : 0.45,
                cursor: primaryEnabled ? "pointer" : "default",
              }}
            >
              {preparing && <span className="mini-spinner" aria-hidden />}
              {primaryLabel}
              {primaryEnabled && !translateScreen && <Kbd>Ctrl ↵</Kbd>}
            </button>
          </>
        ) : (
          <span>{t("Pick a title to continue")}</span>
        )}
      </div>
    </div>
  );
}

/** The one place a failed action says so; without it every failure was silent. */
function ErrorBar({
  message,
  onRetry,
  onDismiss,
  onRepair,
}: {
  message: string;
  onRetry: (() => void) | null;
  onRepair?: () => void;
  onDismiss: () => void;
}): JSX.Element {
  return (
    <div className="palette-error" role="alert">
      <span className="palette-error-mark" aria-hidden>
        !
      </span>
      <span className="palette-error-text">{localizeError(message)}</span>
      {(onRepair || onRetry) && (
        <button
          className="palette-error-action"
          type="button"
          onClick={onRepair ?? onRetry ?? undefined}
        >
          {onRepair ? t("Check & Repair") : t("Try again")}
        </button>
      )}
      <button
        className="palette-error-dismiss"
        type="button"
        onClick={onDismiss}
        aria-label={t("Dismiss this message")}
      >
        ×
      </button>
    </div>
  );
}

/** A step already settled: what was picked, and a way back to change it. */
function PickedChip({
  label,
  value,
  active,
  onClick,
}: {
  label: string;
  value: string;
  active: boolean;
  onClick: () => void;
}): JSX.Element {
  return (
    <button
      type="button"
      onClick={onClick}
      title={value}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 6,
        minWidth: 0,
        maxWidth: 240,
        padding: "7px 12px",
        borderRadius: 7,
        fontSize: 12.5,
        cursor: "pointer",
        color: "var(--text-body)",
        background: active ? "rgba(255,255,255,0.07)" : "transparent",
        border: "1px solid transparent",
      }}
    >
      <span style={{ color: "var(--ok-hex)" }}>✓</span>
      <span style={{ color: "var(--text-label)", whiteSpace: "nowrap" }}>{label}</span>
      <span
        style={{
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {value}
      </span>
    </button>
  );
}

function RecommendedBadge(): JSX.Element {
  return (
    <span
      style={{
        fontSize: 9,
        padding: "2px 6px",
        background: "var(--accent-tint)",
        color: "var(--accent-text)",
        border: "1px solid var(--accent-ring)",
        borderRadius: 3,
        fontWeight: 700,
        letterSpacing: 0.6,
        flexShrink: 0,
      }}
    >
      {t("RECOMMENDED")}
    </span>
  );
}

const primaryStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  padding: "8px 16px",
  background: "linear-gradient(180deg, var(--accent-hex), var(--accent-deep))",
  color: "#1a0f08",
  border: "none",
  borderRadius: 7,
  fontSize: 13,
  fontWeight: 600,
  cursor: "pointer",
};

function TitleFilters({
  mediaFilter,
  selectedSeasons,
  availableSeasons,
  filteredCount,
  totalCount,
  searching,
  statusMessage,
  onMediaFilterChange,
  onToggleSeason,
  onClearSeasons,
}: {
  mediaFilter: TitleMediaFilter;
  selectedSeasons: number[];
  availableSeasons: number[];
  filteredCount: number;
  totalCount: number;
  searching: boolean;
  statusMessage: string | null;
  onMediaFilterChange: (filter: TitleMediaFilter) => void;
  onToggleSeason: (seasonNumber: number) => void;
  onClearSeasons: () => void;
}): JSX.Element {
  const filters: Array<{ id: TitleMediaFilter; label: string }> = [
    { id: "all", label: t("All") },
    { id: "series", label: t("TV Shows") },
    { id: "movie", label: t("Movies") },
    { id: "specials", label: t("OVA / Specials") },
  ];
  const showSeasons =
    availableSeasons.length > 0 && (mediaFilter === "series" || selectedSeasons.length > 0);

  return (
    <div
      style={{
        padding: "10px 20px 12px",
        borderBottom: "1px solid rgba(255,255,255,0.05)",
        background: "rgba(0,0,0,0.12)",
        display: "flex",
        flexDirection: "column",
        gap: 10,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {filters.map((filter) => (
            <FilterChip
              key={filter.id}
              active={mediaFilter === filter.id}
              label={filter.label}
              onClick={() => onMediaFilterChange(filter.id)}
            />
          ))}
        </div>
        <div style={{ flex: 1 }} />
        {searching ? (
          <RowBusy label={statusMessage ? localizeMessage(statusMessage) : t("Searching")} />
        ) : (
          <span style={{ fontSize: 11.5, color: "var(--text-dim)", whiteSpace: "nowrap" }}>
            {filteredCount === totalCount
              ? t("{count} shown", { count: totalCount })
              : t("{shown} of {total}", { shown: filteredCount, total: totalCount })}
          </span>
        )}
      </div>
      {showSeasons && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span
            style={{
              fontSize: 10.5,
              color: "var(--text-label)",
              textTransform: "uppercase",
              letterSpacing: 1,
            }}
          >
            {t("Seasons")}
          </span>
          <FilterChip
            active={selectedSeasons.length === 0}
            label={t("All seasons")}
            onClick={onClearSeasons}
          />
          {availableSeasons.map((season) => (
            <FilterChip
              key={season}
              active={selectedSeasons.includes(season)}
              label={season > 0 ? t("S{number}", { number: season }) : t("SP")}
              onClick={() => onToggleSeason(season)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function FilterChip({
  active,
  label,
  onClick,
}: {
  active: boolean;
  label: string;
  onClick: () => void;
}): JSX.Element {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      style={{
        padding: "5px 10px",
        borderRadius: 7,
        border: active ? "1px solid var(--accent-ring)" : "1px solid rgba(255,255,255,0.07)",
        background: active ? "var(--accent-tint)" : "rgba(255,255,255,0.025)",
        color: active ? "var(--accent-text)" : "var(--text-muted)",
        fontSize: 12,
        fontWeight: 600,
        lineHeight: 1.2,
        cursor: "pointer",
        whiteSpace: "nowrap",
      }}
    >
      {label}
    </button>
  );
}

interface TitleNavRow {
  kind: "work" | "season" | "episode" | "skeleton_episode";
  workId: string;
  seasonNumber?: number;
  episodeNumber?: number;
  episodeMatchId?: string;
}

function flattenNavRows(
  items: WorkItem[],
  expandedWorkId: string | null,
  expandedSeasonNumber: number | null,
): TitleNavRow[] {
  const rows: TitleNavRow[] = [];
  for (const work of items) {
    rows.push({ kind: "work", workId: work.id });
    if (work.id === expandedWorkId && work.expandable) {
      for (const season of work.seasons) {
        rows.push({ kind: "season", workId: work.id, seasonNumber: season.seasonNumber });
        if (season.seasonNumber === expandedSeasonNumber) {
          for (const ep of season.episodes) {
            const isSkeleton = ep.matchId.startsWith("skeleton:");
            rows.push({
              kind: isSkeleton ? "skeleton_episode" : "episode",
              workId: work.id,
              seasonNumber: season.seasonNumber,
              episodeNumber: ep.episode ?? undefined,
              episodeMatchId: ep.matchId,
            });
          }
        }
      }
    }
  }
  return rows;
}

export function paletteWorksNavRows(
  items: WorkItem[],
  expandedWorkId: string | null,
  expandedSeasonNumber: number | null,
): TitleNavRow[] {
  return flattenNavRows(items, expandedWorkId, expandedSeasonNumber);
}

function WorkList({
  items,
  selectedWorkId,
  expandedWorkId,
  expandedSeasonNumber,
  selectedEpisodeMatchId,
  cursorIndex,
  onToggleExpandWork,
  onToggleExpandSeason,
  onPickWork,
  onPickEpisode,
  onHydrateEpisode,
  searching,
  searchStatusMessage,
  hydrating,
  emptyLookups,
  emptyHint,
}: {
  items: WorkItem[];
  selectedWorkId: string | null;
  expandedWorkId: string | null;
  expandedSeasonNumber: number | null;
  selectedEpisodeMatchId: string | null;
  cursorIndex: number;
  onToggleExpandWork: (id: string) => void;
  onToggleExpandSeason: (workId: string, seasonNumber: number) => void;
  onPickWork: (id: string) => void;
  onPickEpisode: (
    workId: string,
    matchId: string,
    season: number | null,
    episode: number | null,
  ) => void;
  onHydrateEpisode: (workId: string, season: number, episode: number) => void;
  searching: boolean;
  searchStatusMessage: string | null;
  hydrating: string[];
  emptyLookups: string[];
  emptyHint?: string;
}): JSX.Element {
  if (items.length === 0) {
    if (searching) {
      return (
        <div className="empty-searching">
          <div className="empty-searching-card">
            <span className="empty-searching-spinner" aria-hidden />
            <span>
              {searchStatusMessage ? localizeMessage(searchStatusMessage) : t("Searching")}
            </span>
          </div>
        </div>
      );
    }
    return <EmptyTab hint={emptyHint ?? t("Type a title and press ↵ to search")} />;
  }

  const busy = new Set(hydrating);
  const alreadyLookedUp = new Set(emptyLookups);
  const rows = flattenNavRows(items, expandedWorkId, expandedSeasonNumber);
  const rowIndexByKey = new Map<string, number>();
  rows.forEach((row, index) => {
    if (row.kind === "work") {
      rowIndexByKey.set(`work:${row.workId}`, index);
      return;
    }
    if (row.kind === "season") {
      rowIndexByKey.set(`season:${row.workId}:${row.seasonNumber}`, index);
      return;
    }
    rowIndexByKey.set(`episode:${row.workId}:${row.seasonNumber}:${row.episodeMatchId}`, index);
  });
  const rowIndexForWork = (workId: string): number => rowIndexByKey.get(`work:${workId}`) ?? -1;
  const rowIndexForSeason = (workId: string, seasonNumber: number): number =>
    rowIndexByKey.get(`season:${workId}:${seasonNumber}`) ?? -1;
  const rowIndexForEpisode = (
    workId: string,
    seasonNumber: number,
    episodeMatchId: string,
  ): number => rowIndexByKey.get(`episode:${workId}:${seasonNumber}:${episodeMatchId}`) ?? -1;

  return (
    <div className="work-grid">
      {items.map((work) => {
        const workRowIndex = rowIndexForWork(work.id);
        const isSelected = selectedWorkId === work.id;
        const isExpanded = expandedWorkId === work.id;
        return (
          <div className="work-card" data-expanded={isExpanded} key={`work-card-${work.id}`}>
            <WorkRow
              work={work}
              selected={isSelected}
              expanded={isExpanded}
              focused={cursorIndex === workRowIndex}
              rowIndex={workRowIndex}
              onClick={() => {
                if (work.expandable) {
                  onToggleExpandWork(work.id);
                } else {
                  onPickWork(work.id);
                }
              }}
            />
            {isExpanded && (
              <div className="work-nested">
                {work.seasons.map((season) => {
                  const seasonRowIndex = rowIndexForSeason(work.id, season.seasonNumber);
                  const open = expandedSeasonNumber === season.seasonNumber;
                  const seasonBusy = busy.has(seasonHydrateKey(work.id, season.seasonNumber));
                  return (
                    <div key={`season-group-${work.id}-${season.seasonNumber}`}>
                      <SeasonRow
                        season={season}
                        open={open}
                        focused={cursorIndex === seasonRowIndex}
                        rowIndex={seasonRowIndex}
                        busy={seasonBusy}
                        onClick={() => onToggleExpandSeason(work.id, season.seasonNumber)}
                      />
                      {open &&
                        season.episodes.map((ep) => {
                          const epRowIndex = rowIndexForEpisode(
                            work.id,
                            season.seasonNumber,
                            ep.matchId,
                          );
                          const isSkeleton = ep.matchId.startsWith("skeleton:");
                          if (isSkeleton) {
                            const hydrateKey =
                              ep.episode != null
                                ? episodeHydrateKey(work.id, season.seasonNumber, ep.episode)
                                : null;
                            // Its own lookup already ran and came back with nothing.
                            // Offering it again would spend a request to be told so twice.
                            const settledEmpty =
                              hydrateKey != null && alreadyLookedUp.has(hydrateKey);
                            return (
                              <EpisodeRow
                                key={`skep-${ep.matchId}`}
                                label={ep.label}
                                subtitles={0}
                                picked={false}
                                focused={cursorIndex === epRowIndex}
                                skeleton
                                // Nothing to offer while the sweep above is
                                // already asking after this episode.
                                hydratable={ep.episode != null && !settledEmpty && !seasonBusy}
                                exhausted={settledEmpty}
                                busy={hydrateKey != null && busy.has(hydrateKey)}
                                rowIndex={epRowIndex}
                                onClick={() =>
                                  ep.episode != null &&
                                  onHydrateEpisode(work.id, season.seasonNumber, ep.episode)
                                }
                              />
                            );
                          }
                          const picked = selectedEpisodeMatchId === ep.matchId;
                          return (
                            <EpisodeRow
                              key={`ep-${ep.matchId}`}
                              label={ep.label}
                              subtitles={ep.subtitlesCount}
                              picked={picked}
                              focused={cursorIndex === epRowIndex}
                              busy={
                                ep.episode != null &&
                                busy.has(
                                  episodeHydrateKey(work.id, season.seasonNumber, ep.episode),
                                )
                              }
                              rowIndex={epRowIndex}
                              onClick={() =>
                                onPickEpisode(work.id, ep.matchId, season.seasonNumber, ep.episode)
                              }
                            />
                          );
                        })}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function WorkRow({
  work,
  selected,
  expanded,
  focused,
  onClick,
  rowIndex,
}: {
  work: WorkItem;
  selected: boolean;
  expanded: boolean;
  focused: boolean;
  onClick: () => void;
  rowIndex: number;
}): JSX.Element {
  const [posterFailed, setPosterFailed] = useState(false);
  const posterUrl = work.posterUrl && !posterFailed ? work.posterUrl : null;

  useEffect(() => {
    setPosterFailed(false);
  }, [work.posterUrl]);

  return (
    <Row
      selected={selected}
      focused={focused}
      onClick={onClick}
      rowIndex={rowIndex}
      className="work-row"
      expanded={work.expandable ? expanded : undefined}
    >
      <div className={`work-poster ${posterUrl ? "has-image" : ""}`} aria-hidden>
        {posterUrl && (
          <img
            src={posterUrl}
            alt=""
            loading="lazy"
            decoding="async"
            onError={() => setPosterFailed(true)}
          />
        )}
        {!posterUrl && <span>{work.mediaType === "movie" ? t("MOV") : t("TV")}</span>}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
          {work.expandable && <DisclosureChevron open={expanded} />}
          <div
            style={{
              fontSize: 16,
              color: "var(--text-heading)",
              fontWeight: 500,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {work.title}
          </div>
        </div>
        <div style={{ fontSize: 12.5, color: "var(--text-label)", marginTop: 3 }}>
          {work.year} · {work.type}
          {work.totalSubtitles > 0
            ? ` · ${t("{count} subs", { count: work.totalSubtitles.toLocaleString() })}`
            : ""}
        </div>
        <InfoChipRow chips={work.chips} max={4} />
      </div>
      {focused && <Kbd>↵</Kbd>}
    </Row>
  );
}

function SeasonRow({
  season,
  open,
  focused,
  onClick,
  rowIndex,
  busy,
}: {
  season: WorkSeasonItem;
  open: boolean;
  focused: boolean;
  onClick: () => void;
  rowIndex: number;
  busy: boolean;
}): JSX.Element {
  return (
    <button
      type="button"
      className="palette-result"
      aria-expanded={open}
      aria-busy={busy}
      data-cursor-row={rowIndex}
      onClick={onClick}
      onMouseDown={(e) => e.preventDefault()}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "8px 20px 8px 48px",
        cursor: "pointer",
        background: focused ? "var(--accent-tint)" : "transparent",
        borderLeft: `2px solid ${focused ? "var(--accent-hex)" : "transparent"}`,
        userSelect: "none",
        WebkitUserSelect: "none",
      }}
    >
      <DisclosureChevron open={open} />
      <div style={{ flex: 1, fontSize: 13.5, color: "var(--text-body)" }}>{season.label}</div>
      {busy ? (
        <RowBusy label={t("Looking up episodes")} />
      ) : (
        <span style={{ fontSize: 11, color: "var(--text-label)" }}>
          {season.episodes.length === 1
            ? t("1 ep")
            : t("{count} eps", { count: season.episodes.length })}
        </span>
      )}
      {focused && !busy && <Kbd>↵</Kbd>}
    </button>
  );
}

function EpisodeRow({
  label,
  subtitles,
  picked,
  focused,
  onClick,
  skeleton,
  hydratable,
  exhausted,
  rowIndex,
  busy,
}: {
  label: string;
  subtitles: number;
  picked: boolean;
  focused: boolean;
  onClick: () => void;
  skeleton?: boolean;
  hydratable?: boolean;
  exhausted?: boolean;
  rowIndex?: number;
  busy?: boolean;
}): JSX.Element {
  const clickable = (!skeleton || !!hydratable) && !busy;
  return (
    <button
      type="button"
      className="palette-result"
      aria-disabled={!clickable}
      aria-pressed={picked}
      aria-busy={busy}
      data-cursor-row={rowIndex ?? undefined}
      onClick={clickable ? onClick : undefined}
      onMouseDown={(e) => e.preventDefault()}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "7px 20px 7px 72px",
        cursor: clickable ? "pointer" : "default",
        opacity: skeleton && !clickable ? 0.58 : 1,
        background: focused
          ? "var(--accent-tint)"
          : !skeleton && picked
            ? "rgba(255,185,90,0.05)"
            : "transparent",
        borderLeft: `2px solid ${focused || (!skeleton && picked) ? "var(--accent-hex)" : "transparent"}`,
        userSelect: "none",
        WebkitUserSelect: "none",
      }}
    >
      <span
        className="mono"
        style={{
          flex: 1,
          fontSize: 13,
          color: skeleton ? "var(--text-muted)" : "var(--text-body)",
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {label}
      </span>
      {subtitles > 0 && !busy && (
        <span style={{ fontSize: 10.5, color: "var(--text-label)" }}>
          {t("{count} subs", { count: subtitles })}
        </span>
      )}
      {busy && <RowBusy label={t("Searching")} />}
      {skeleton && hydratable && !busy && !focused && (
        <span style={{ fontSize: 10.5, color: "var(--accent-text)" }}>{t("Search")}</span>
      )}
      {exhausted && !busy && (
        <span style={{ fontSize: 10.5, color: "var(--text-label)" }}>
          {t("No subtitles found")}
        </span>
      )}
      {focused && !busy && !exhausted && <Kbd>{skeleton ? t("Search") : "↵"}</Kbd>}
    </button>
  );
}

function RowBusy({ label }: { label: string }): JSX.Element {
  return (
    <span className="row-busy" aria-live="polite">
      <span className="mini-spinner" aria-hidden />
      {label}
    </span>
  );
}

function SubList({
  items,
  selectedId,
  cursorIndex,
  onPick,
}: {
  items: SourceItem[];
  selectedId: string | null;
  cursorIndex: number;
  onPick: (id: string) => void;
}): JSX.Element {
  if (items.length === 0) return <EmptyTab hint={t("No subtitles for this episode")} />;
  return (
    <div style={{ padding: "6px 0" }}>
      {items.map((r, i) => {
        const sel = selectedId === r.id;
        const focused = cursorIndex === i;
        return (
          <Row
            key={r.id}
            selected={sel}
            focused={focused}
            onClick={() => onPick(r.id)}
            rowIndex={i}
          >
            <div
              style={{
                width: 22,
                display: "flex",
                justifyContent: "center",
                color: "var(--text-label)",
              }}
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                aria-hidden
              >
                <rect x="2" y="2" width="12" height="12" rx="1" />
                <path d="M4 7h8M4 9h8M4 11h4" />
              </svg>
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div
                className="mono"
                title={r.file}
                style={{
                  fontSize: 14,
                  color: "var(--text-body)",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {r.file}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-label)", marginTop: 3 }}>
                {r.note ??
                  `${r.detail} · ${r.provider} · ${t("{count} downloads", { count: r.downloads })}`}
                {r.trusted && (
                  <span style={{ color: "var(--accent-text)", marginLeft: 8 }}>
                    {t("✓ Trusted")}
                  </span>
                )}
                {r.hi && <span style={{ marginLeft: 8 }}>{t("HI")}</span>}
              </div>
            </div>
            {r.recommended && <RecommendedBadge />}
            {focused && <Kbd>↵</Kbd>}
          </Row>
        );
      })}
    </div>
  );
}

function TargetList({
  items,
  selectedId,
  cursorIndex,
  onPick,
}: {
  items: TargetItem[];
  selectedId: string | null;
  cursorIndex: number;
  onPick: (id: string) => void;
}): JSX.Element {
  if (items.length === 0) return <EmptyTab hint={t("No targets available")} />;
  return (
    <div style={{ padding: "6px 0" }}>
      {items.map((r, i) => {
        const sel = selectedId === r.id;
        const focused = cursorIndex === i;
        // Everything that is not one of the downloadable files reads as an
        // offer rather than a file name. The source's own translation keeps
        // the file icon, because that is what it is - just not one to fetch.
        const isSpecial = r.kind !== "file";
        return (
          <Row
            key={r.id}
            selected={sel}
            focused={focused}
            onClick={() => onPick(r.id)}
            rowIndex={i}
          >
            <div
              style={{
                width: 22,
                display: "flex",
                justifyContent: "center",
                color: isSpecial ? "var(--accent-hex)" : "var(--text-label)",
              }}
            >
              {r.kind === "local" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  aria-hidden
                >
                  <path d="M2 8a6 6 0 1 1 12 0A6 6 0 0 1 2 8z" />
                  <path d="M8 4v4l2.5 2.5" />
                </svg>
              ) : r.kind === "ocr" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  aria-hidden
                >
                  <path d="M2 4V2h2M12 2h2v2M2 12v2h2M12 14h2v-2" />
                  <path d="M5 8h6" />
                </svg>
              ) : (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  aria-hidden
                >
                  <rect x="2" y="2" width="12" height="12" rx="1" />
                  <path d="M4 7h8M4 9h8M4 11h4" />
                </svg>
              )}
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div
                className={isSpecial ? "" : "mono"}
                title={r.file}
                style={{
                  fontSize: 14,
                  color: "var(--text-body)",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                  fontWeight: isSpecial ? 500 : 400,
                }}
              >
                {r.title ?? r.file}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-label)", marginTop: 3 }}>
                {r.note ??
                  `${r.detail} · ${r.provider} · ${t("{count} downloads", { count: r.downloads ?? "—" })}`}
              </div>
            </div>
            {r.recommended && <RecommendedBadge />}
            {r.kind === "local" && (
              <span
                style={{
                  fontSize: 9,
                  padding: "2px 6px",
                  background: "var(--accent-hex)",
                  color: "#1a0f08",
                  borderRadius: 3,
                  fontWeight: 700,
                  letterSpacing: 0.6,
                  flexShrink: 0,
                }}
              >
                {t("AUTO")}
              </span>
            )}
            {focused && <Kbd>↵</Kbd>}
          </Row>
        );
      })}
    </div>
  );
}

interface RowProps {
  selected: boolean;
  focused: boolean;
  onClick: () => void;
  children: React.ReactNode;
  rowIndex?: number;
  className?: string;
  expanded?: boolean;
}

const Row = forwardRef<HTMLButtonElement, RowProps>(function Row(
  { selected, focused, onClick, children, rowIndex, className, expanded },
  ref,
) {
  return (
    <button
      type="button"
      ref={ref}
      className={`palette-result ${className ?? ""}`}
      aria-pressed={selected}
      aria-expanded={expanded}
      data-cursor-row={rowIndex ?? undefined}
      data-row-active={className === "work-row" && (focused || selected) ? "true" : undefined}
      onClick={onClick}
      onMouseDown={(e) => e.preventDefault()}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: className === "work-row" ? undefined : "10px 20px",
        background: focused ? "var(--accent-tint)" : selected ? "rgba(255,185,90,0.05)" : undefined,
        borderLeft:
          className === "work-row"
            ? "2px solid transparent"
            : `2px solid ${focused || selected ? "var(--accent-hex)" : "transparent"}`,
        cursor: "pointer",
        userSelect: "none",
        WebkitUserSelect: "none",
      }}
    >
      {children}
    </button>
  );
});

function EmptyTab({ hint }: { hint: string }): JSX.Element {
  return (
    <div
      style={{
        padding: "48px 20px",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
        color: "var(--text-label)",
      }}
    >
      <div
        aria-hidden
        style={{
          width: 36,
          height: 1,
          background: "linear-gradient(90deg, transparent, var(--accent-ring), transparent)",
          opacity: 0.6,
        }}
      />
      <span style={{ fontSize: 12, letterSpacing: 0.2 }}>{hint}</span>
    </div>
  );
}
