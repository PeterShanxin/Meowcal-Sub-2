import type { JSX } from "react";
import type { KeyChecks } from "../../hooks/use-key-checks";
import { t } from "../../i18n";
import { readySites, type SiteId, siteKey, withSite } from "../../lib/subtitle-sites";
import type { BackendConfig } from "../../lib/types";
import { ProviderKeyLink } from "../variants/provider-key-link";
import { Field, Heading, TextInput, Toggle } from "../variants/settings-controls";
import { SiteCard } from "./site-card";
import "./source-setup.css";

export function SourcesSection({
  site: startAt,
  draft,
  update,
  savedConfig,
  checks,
  onSaveAndCheck,
  searchTitle,
  onSearch,
  onTranslateScreen,
}: {
  /** The site this visit is about, when it is about one. */
  site?: SiteId;
  draft: BackendConfig;
  update: (patch: (config: BackendConfig) => BackendConfig) => void;
  savedConfig: BackendConfig;
  checks: KeyChecks;
  onSaveAndCheck: (site: SiteId) => void;
  searchTitle: string;
  /** Null while a session runs: a search beside it would take its place. */
  onSearch: ((title: string) => void) | null;
  onTranslateScreen: (() => void) | null;
}): JSX.Element {
  const { tmdb } = draft.subtitleSources;
  const nothingReady = readySites(savedConfig).length === 0;
  const card = (site: SiteId): JSX.Element => (
    <SiteCard
      site={site}
      draft={draft}
      update={update}
      saved={siteKey(savedConfig, site) !== ""}
      check={checks[site]}
      recommended={site === "subdl"}
      startOpen={site === (startAt ?? (nothingReady ? "subdl" : undefined))}
      startHere={site === startAt}
      onSaveAndCheck={onSaveAndCheck}
      searchTitle={searchTitle}
      onSearch={onSearch}
      onTranslateScreen={onTranslateScreen}
    />
  );
  return (
    <div className="sources-section">
      <Heading eyebrow={t("Subtitle sites")} title={t("Get subtitles made by people")} />
      <p>
        {t(
          "A subtitle site gives you a key: a line of letters and numbers that lets Meowcal search there for you. It is free, and one site is enough.",
        )}
      </p>
      {card("subdl")}
      <h3 className="sources-group">{t("Other sites")}</h3>
      {card("opensubtitles")}
      {card("assrt")}

      <h3 className="sources-group">{t("Titles in several languages")}</h3>
      <div className="glass-panel site-card site-card-body">
        <p>
          {t(
            "Shows one film or series once when the sites list it under different names. It needs a free key from TMDb, and searching works without it.",
          )}
        </p>
        <Toggle
          checked={tmdb.mergeEnabled}
          onChange={(on) => update((config) => withSite(config, "tmdb", { mergeEnabled: on }))}
          label={t("Combine the same title across languages")}
        />
        <Field label={t("TMDb API key")}>
          <TextInput
            type="password"
            label={t("TMDb API key")}
            placeholder={t("Paste your key here")}
            value={tmdb.apiKey}
            onChange={(typed) =>
              update((config) => withSite(config, "tmdb", { apiKey: typed.trim() }))
            }
          />
          <ProviderKeyLink provider="tmdb" />
        </Field>
      </div>
    </div>
  );
}
