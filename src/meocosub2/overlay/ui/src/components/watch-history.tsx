import type { JSX } from "react";
import type { WatchHistory } from "../hooks/use-watch-history";
import { t } from "../i18n";
import type { WatchedTitle } from "../lib/types";
import { episodeCode } from "../state/mappers";
import { WorkPoster } from "./work-poster";
import "./watch-history.css";

function watchedLabel(title: WatchedTitle): string {
  if (title.season === null) return title.year ? String(title.year) : t("Movie");
  const episode =
    title.episode === null
      ? t("Season {number}", { number: title.season })
      : episodeCode(title.season, title.episode);
  return t("Last watched {episode}", { episode });
}

function nextLabel(title: WatchedTitle): string {
  return title.next
    ? t("Next episode {episode}", { episode: episodeCode(title.next.season, title.next.episode) })
    : "";
}

export function WatchHistoryList({
  history,
  cursorIndex,
  hasResults,
}: {
  history: WatchHistory;
  cursorIndex: number;
  hasResults: boolean;
}): JSX.Element {
  const busy = history.opening !== null;
  return (
    <section className="watched" aria-label={t("Recently watched")}>
      <header className="watched-heading">
        <h2>{t("Recently watched")}</h2>
        {hasResults && !busy && (
          <button
            type="button"
            className="watched-button"
            data-chip
            onClick={() => history.browse(false)}
          >
            {t("Back to results")}
          </button>
        )}
      </header>
      {history.titles.map((title, index) => {
        const opening = history.opening === title.id;
        return (
          <div className="watched-row" key={title.id} aria-busy={opening}>
            <button
              type="button"
              className="palette-result watched-title"
              data-cursor-row={index * 2}
              data-focused={cursorIndex === index * 2}
              disabled={busy}
              onClick={() => void history.open(title, false)}
              onMouseDown={(event) => event.preventDefault()}
            >
              <WorkPoster url={title.posterUrl} mediaType={title.mediaType} />
              <span className="watched-text">
                <span className="watched-name">{title.title}</span>
                <span className="watched-episode">{watchedLabel(title)}</span>
              </span>
            </button>
            <button
              type="button"
              className="watched-remove"
              aria-label={t("Remove {title} from recently watched", { title: title.title })}
              disabled={busy}
              onClick={() => void history.remove(title.id)}
            >
              ×
            </button>
            {opening ? (
              <span className="row-busy" aria-live="polite">
                <span className="mini-spinner" aria-hidden />
                {t("Searching")}
              </span>
            ) : (
              title.next && (
                <button
                  type="button"
                  className="watched-button"
                  data-cursor-row={index * 2 + 1}
                  data-focused={cursorIndex === index * 2 + 1}
                  disabled={busy}
                  onClick={() => void history.open(title, true)}
                  onMouseDown={(event) => event.preventDefault()}
                >
                  {nextLabel(title)}
                </button>
              )
            )}
          </div>
        );
      })}
    </section>
  );
}

/** Beside Start, once the prepared episode has been watched. */
export function NextEpisodeButton({ history }: { history: WatchHistory }): JSX.Element | null {
  const title = history.upNext;
  if (!title) return null;
  return (
    <button
      type="button"
      className="watched-button"
      disabled={history.opening !== null}
      onClick={() => void history.open(title, true)}
    >
      {nextLabel(title)}
    </button>
  );
}
