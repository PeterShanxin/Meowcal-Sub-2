import type { JSX } from "react";
import { t } from "../../i18n";
import { displayName } from "../../i18n/language-names";
import { readySites, SITE_IDS } from "../../lib/subtitle-sites";
import { useStore } from "../../state/store";
import { EmptyTab } from "../palette";
import { EngineDownload } from "./engine-download";
import { FirstSteps } from "./first-steps";
import { NoResults } from "./no-results";

/** What fills the title list while it has no title: always a next step. */
export function EmptyTitles({
  waitingTitle,
  searchedTitle,
  failed,
  preparing,
  onSearch,
  onTranslateScreen,
  onOpenSites,
}: {
  /** Searched for before there was a site to ask. */
  waitingTitle: string;
  /** What every site was asked for, or empty before a search has finished. */
  searchedTitle: string;
  failed: boolean;
  /** Picked files or the on-screen translation are being made ready. */
  preparing: boolean;
  onSearch: (title: string) => void;
  onTranslateScreen: () => void;
  onOpenSites: () => void;
}): JSX.Element | null {
  const config = useStore((state) => state.config);
  const languages = useStore((state) => state.languages);
  const awaitingEngine = useStore((state) => state.awaitingEngine);
  const prepared = useStore((state) => !!state.snapshot?.prepared_session);
  if (!config) return null;
  if (preparing) return <EmptyTab hint={t("Getting ready to start…")} />;
  if (awaitingEngine) return <EngineDownload />;
  const ready = readySites(config).length;
  if (ready === 0 && (waitingTitle || !prepared))
    return (
      <FirstSteps
        title={waitingTitle}
        onTranslateScreen={onTranslateScreen}
        onOpenSites={onOpenSites}
      />
    );
  if (!searchedTitle) return <EmptyTab hint={t("Type a title and press ↵ to search")} />;
  if (failed) return <EmptyTab hint={t("No results — the search did not finish")} />;

  const language = (code: string): string => {
    const choice = [...(languages?.targets ?? []), ...(languages?.sources ?? [])].find(
      (option) => option.code === code,
    );
    return choice ? displayName(choice.tag, choice.label) : code;
  };
  return (
    <NoResults
      query={searchedTitle}
      source={language(config.languages.source)}
      target={language(config.languages.target)}
      canAddSite={ready < SITE_IDS.length}
      onSearch={onSearch}
      onOpenSites={onOpenSites}
    />
  );
}
