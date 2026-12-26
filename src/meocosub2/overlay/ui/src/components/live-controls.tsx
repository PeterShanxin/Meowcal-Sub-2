import type { JSX } from "react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { tauri } from "../hooks/use-tauri";
import { localizeMessage, t } from "../i18n";
import type { SubtitleMatch } from "../state/mappers";
import { LanguagePanel } from "./live-language-panel";
import { StylePanel } from "./live-style-panel";
import "./live-controls.css";
import "./live-panels.css";

// One press of the timing control. The backend rounds to its own step and
// holds the range, and answers with what it stored, so this is the size of a
// press rather than a rule about what an offset may be.
const BIAS_STEP_MS = 100;

/** What the shell uncovers: `leftCss` is where the status starts in the window. */
interface LiveControlsView {
  view: "closed" | "status" | "controls";
  leftCss: number;
  /** Whether a panel opens above the controls, and how high it can be. */
  upward?: boolean;
  panelCss?: number;
}

type Panel = "style" | "language";

// The style shows without scrolling, and a list of languages takes what it gets.
const PANEL_CSS: Record<Panel, number> = { style: 128, language: 236 };

/** The studio window while a session runs: the controls beside the plate or region.
 *
 * The shell owns when they are on screen and clips the window to match, so this
 * page draws them the same way whether or not anyone can see them.
 *
 * There is no room for a warning beside the controls, so it takes their place
 * when it arrives and its button swaps the two.
 *
 * The style and the language open in a panel next to them. The window already has
 * the room for it, and the shell uncovers as much as the panel asks for.
 *
 * What the viewer should hear about the match also shows without the controls,
 * as a pill the shell cuts to the width of the text.
 */
export function LiveControls({
  match,
  warning,
  biasMs,
  onAdjustBias,
  onStop,
  onSelectRegion,
  plateMoved,
  onResetPlate,
  language,
  onOpenSettings,
}: {
  match: SubtitleMatch;
  warning: string;
  biasMs: number;
  onAdjustBias: (deltaMs: number) => void;
  onStop: () => void;
  onSelectRegion: () => void;
  plateMoved: boolean;
  onResetPlate: () => void;
  language: string;
  onOpenSettings: () => void;
}): JSX.Element {
  // Where the shell cuts out the status, or null while it shows the controls.
  const [statusLeft, setStatusLeft] = useState<number | null>(null);
  const [readingWarning, setReadingWarning] = useState(false);
  const showWarning = readingWarning && warning !== "";
  const [room, setRoom] = useState({ upward: false, height: PANEL_CSS.language });
  const { panel, isOpen, toggle, close } = usePanel(room.height);

  useEffect(() => {
    if (warning === "") return;
    setReadingWarning(true);
    void tauri.peekLiveControls().catch(() => undefined);
  }, [warning]);

  useEffect(() => {
    let disposed = false;
    let unlisten: (() => void) | null = null;
    void tauri
      .listen("live-controls-view", (event) => {
        const shape = (event as { payload?: LiveControlsView } | null)?.payload;
        if (!shape) return;
        if (shape.view !== "controls") close();
        if (shape.view !== "closed" && shape.panelCss !== undefined) {
          setRoom({ upward: shape.upward ?? false, height: shape.panelCss });
        }
        // What is closing keeps its look until it is gone. The next look at the
        // controls starts with the controls.
        if (shape.view === "closed") setReadingWarning(false);
        else setStatusLeft(shape.view === "status" ? shape.leftCss : null);
      })
      .then((stop) => {
        if (!stop) return;
        if (disposed) stop();
        else unlisten = stop;
      })
      .catch(() => undefined);
    return () => {
      disposed = true;
      unlisten?.();
    };
  }, [close]);

  const bar = (
    <div className="live-controls" data-status-only={statusLeft !== null}>
      <StatusPill match={match} left={statusLeft ?? 0} />
      {showWarning ? (
        <p role="status" className="live-controls-warning" title={localizeMessage(warning)}>
          {localizeMessage(warning)}
        </p>
      ) : (
        <>
          <p role="status" className="live-controls-status" title={match.title || undefined}>
            <MatchText match={match} />
          </p>
          <BiasControl biasMs={biasMs} onAdjust={onAdjustBias} />
          <div className="live-controls-group">
            <button type="button" onClick={onSelectRegion}>
              {t("Region")}
            </button>
          </div>
          <div className="live-controls-group">
            <button
              type="button"
              aria-expanded={isOpen && panel === "style"}
              onClick={() => toggle("style")}
            >
              {t("Style")}
            </button>
            <button
              type="button"
              className="live-controls-language"
              title={t("Target language: {language}", { language })}
              aria-label={t("Target language: {language}", { language })}
              aria-expanded={isOpen && panel === "language"}
              onClick={() => toggle("language")}
            >
              {language}
            </button>
          </div>
          <div className="live-controls-group">
            <button type="button" className="live-controls-stop" onClick={onStop}>
              {t("Stop sync")}
            </button>
          </div>
        </>
      )}
      {warning !== "" && (
        <WarningButton
          expanded={showWarning}
          onClick={() => setReadingWarning((reading) => !reading)}
        />
      )}
    </div>
  );

  return (
    <div className="live-island" data-upward={room.upward}>
      {bar}
      {panel && (
        <section
          className="live-panel"
          style={{ height: Math.min(PANEL_CSS[panel], room.height) }}
          inert={!isOpen}
        >
          {panel === "style" ? (
            <StylePanel
              onOpenSettings={onOpenSettings}
              // The controls go where the plate goes, once nothing holds them.
              onResetPlate={
                plateMoved
                  ? () => {
                      close();
                      onResetPlate();
                    }
                  : undefined
              }
            />
          ) : (
            <LanguagePanel />
          )}
        </section>
      )}
    </div>
  );
}

// The shell takes this long to cover a panel up, and it keeps its look until then.
const PANEL_CLOSES_MS = 220;

/** Which panel is open. It closes when the viewer goes back to the player. */
function usePanel(room: number) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const [isOpen, setIsOpen] = useState(false);
  const close = useCallback(() => setIsOpen(false), []);
  const toggle = (next: Panel): void => {
    setIsOpen(!isOpen || panel !== next);
    setPanel(next);
  };

  useEffect(() => {
    const height = isOpen && panel ? Math.min(PANEL_CSS[panel], room) : 0;
    void tauri.setLivePanel(height).catch(() => undefined);
    if (isOpen) return;
    const timer = window.setTimeout(() => setPanel(null), PANEL_CLOSES_MS);
    return () => window.clearTimeout(timer);
  }, [isOpen, panel, room]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      close();
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("blur", close);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("blur", close);
    };
  }, [isOpen, close]);

  return { panel, isOpen, toggle, close };
}

function MatchText({ match }: { match: SubtitleMatch }): JSX.Element {
  return (
    <>
      <span>{match.label}</span>
      {match.title && <span className="live-controls-title">{match.title}</span>}
      {match.episode && <span className="live-controls-episode">{match.episode}</span>}
    </>
  );
}

/** The status on its own, drawn at the width it needs where the shell cuts it out.
 *
 * Losing the place for a line or two is ordinary, at every seek for one, so that
 * is not announced. Every match is: the plate changes the look of its lines with it.
 */
function StatusPill({ match, left }: { match: SubtitleMatch; left: number }): JSX.Element {
  const pill = useRef<HTMLParagraphElement>(null);
  const last = useRef<SubtitleMatch["state"] | null>(null);

  useLayoutEffect(() => {
    const { state } = match;
    const before = last.current;
    last.current = state;
    if (state === before || (state === "matching" && before)) return;
    const width = pill.current?.getBoundingClientRect().width ?? 0;
    void tauri.peekLiveStatus(Math.ceil(width)).catch(() => undefined);
  }, [match]);

  return (
    <p ref={pill} aria-hidden className="live-controls-pill" style={{ left }}>
      <MatchText match={match} />
    </p>
  );
}

function WarningButton({
  expanded,
  onClick,
}: {
  expanded: boolean;
  onClick: () => void;
}): JSX.Element {
  const label = expanded ? t("Hide warning") : t("Show warning");
  return (
    <button
      type="button"
      className="live-controls-warn"
      onClick={onClick}
      title={label}
      aria-label={label}
      aria-expanded={expanded}
    >
      !
    </button>
  );
}

/** How far the plate is shifted, written the way the viewer set it. */
function formatBias(ms: number): string {
  const seconds = ms / 1000;
  return `${seconds > 0 ? "+" : ""}${seconds.toFixed(1)}s`;
}

/** Retiming, for a player whose subtitles do not sit where the clock expects.
 *
 * The plate is drawn from a clock anchored by matches, and a player that buffers
 * or a stream that is cut a beat differently leaves it consistently early or
 * late. Raising the offset shows each line sooner.
 */
function BiasControl({
  biasMs,
  onAdjust,
}: {
  biasMs: number;
  onAdjust: (deltaMs: number) => void;
}): JSX.Element {
  const later = t("Show subtitles later");
  const earlier = t("Show subtitles earlier");
  return (
    <div className="live-controls-group">
      <button
        type="button"
        className="live-controls-step"
        onClick={() => onAdjust(-BIAS_STEP_MS)}
        title={later}
        aria-label={later}
      >
        −
      </button>
      <span aria-live="polite" className="live-controls-offset">
        {formatBias(biasMs)}
      </span>
      <button
        type="button"
        className="live-controls-step"
        onClick={() => onAdjust(BIAS_STEP_MS)}
        title={earlier}
        aria-label={earlier}
      >
        +
      </button>
    </div>
  );
}
