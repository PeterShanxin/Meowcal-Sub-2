import type { JSX } from "react";
import { t } from "../../i18n";
import { titleWithoutEpisode } from "../../lib/search-advice";
import "./source-setup.css";

/** What to try when every site answered and none of them knew the title. */
export function NoResults({
  query,
  source,
  target,
  canAddSite,
  onSearch,
  onOpenSites,
}: {
  query: string;
  source: string;
  target: string;
  canAddSite: boolean;
  onSearch: (title: string) => void;
  onOpenSites: () => void;
}): JSX.Element {
  const shorter = titleWithoutEpisode(query);
  return (
    <div className="no-results">
      <h2>{t("No titles found for “{query}”", { query })}</h2>
      <ul>
        {shorter && (
          <li>
            {t("Leave out the episode. You choose it after the search.")}
            <button type="button" className="site-secondary" onClick={() => onSearch(shorter)}>
              {t("Search for “{title}”", { title: shorter })}
            </button>
          </li>
        )}
        <li>{t("Try the original title, or the English one.")}</li>
        <li>
          {t("Check the languages beside the search box. Now: {source} to {target}.", {
            source,
            target,
          })}
        </li>
        {canAddSite && (
          <li>
            {t("Another subtitle site may have it.")}
            <button type="button" className="site-secondary" onClick={onOpenSites}>
              {t("Add a subtitle site")}
            </button>
          </li>
        )}
      </ul>
    </div>
  );
}
