import type { JSX } from "react";
import { useEffect, useState } from "react";
import { tauri } from "../hooks/use-tauri";
import { localizeMessage, t } from "../i18n";
import "./live-controls.css";

// One press of the timing control. The backend rounds to its own step and
// holds the range, and answers with what it stored, so this is the size of a
// press rather than a rule about what an offset may be.
const BIAS_STEP_MS = 100;

/** The studio window while a session runs: the controls beside the plate.
 *
 * The shell owns when they are on screen and clips the window to match, so this
 * page draws them the same way whether or not anyone can see them.
 *
 * There is no room for a warning beside the controls, so it takes their place
 * when it arrives and its button swaps the two.
 */
export function LiveControls({
  warning,
  biasMs,
  onAdjustBias,
  onStop,
  onSelectRegion,
  onOpenSettings,
}: {
  warning: string;
  biasMs: number;
  onAdjustBias: (deltaMs: number) => void;
  onStop: () => void;
  onSelectRegion: () => void;
  onOpenSettings: () => void;
}): JSX.Element {
  const [readingWarning, setReadingWarning] = useState(false);
  const showWarning = readingWarning && warning !== "";

  useEffect(() => {
    if (warning === "") return;
    setReadingWarning(true);
    void tauri.peekLiveControls().catch(() => undefined);
  }, [warning]);

  useEffect(() => {
    let disposed = false;
    let unlisten: (() => void) | null = null;
    void tauri
      .listen("live-controls-open", (event) => {
        // The next look at the controls starts with the controls.
        if (!(event as { payload?: boolean } | null)?.payload) setReadingWarning(false);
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
  }, []);

  return (
    <div className="live-controls">
      {showWarning ? (
        <p role="status" className="live-controls-warning" title={localizeMessage(warning)}>
          {localizeMessage(warning)}
        </p>
      ) : (
        <>
          <BiasControl biasMs={biasMs} onAdjust={onAdjustBias} />
          <div className="live-controls-group" data-fill>
            <button type="button" onClick={onSelectRegion}>
              {t("Region")}
            </button>
            <button type="button" onClick={onOpenSettings}>
              {t("Settings")}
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
