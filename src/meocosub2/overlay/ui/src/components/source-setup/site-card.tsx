import { type JSX, useEffect, useId, useRef, useState } from "react";
import type { KeyCheck } from "../../hooks/use-key-checks";
import { useScreenTranslationLabel } from "../../hooks/use-screen-translation";
import { localizeError, t } from "../../i18n";
import { SITE_NAMES, type SiteId, siteKey, withSite, withSiteKey } from "../../lib/subtitle-sites";
import type { BackendConfig } from "../../lib/types";
import { DisclosureChevron } from "../primitives";
import { TextInput, Toggle } from "../variants/settings-controls";
import { FailureDetail } from "./failure-detail";
import { SiteGuide, siteReason } from "./site-guide";

export function SiteCard({
  site,
  draft,
  update,
  saved,
  check,
  recommended = false,
  startOpen = false,
  startHere = false,
  onSaveAndCheck,
  searchTitle,
  onSearch,
  onTranslateScreen,
}: {
  site: SiteId;
  draft: BackendConfig;
  update: (patch: (config: BackendConfig) => BackendConfig) => void;
  /** This site has a key that is already stored. */
  saved: boolean;
  check: KeyCheck | undefined;
  recommended?: boolean;
  startOpen?: boolean;
  /** The key field takes the focus when the settings open. */
  startHere?: boolean;
  onSaveAndCheck: (site: SiteId) => void;
  searchTitle: string;
  /** Null while a session runs: a search beside it would take its place. */
  onSearch: ((title: string) => void) | null;
  onTranslateScreen: (() => void) | null;
}): JSX.Element {
  const [open, setOpen] = useState(startOpen);
  const bodyId = useId();
  const name = SITE_NAMES[site];
  const { enabled } = draft.subtitleSources[site];
  const key = siteKey(draft, site);
  const checking = check?.state === "checking";
  const translateLabel = useScreenTranslationLabel();
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (check && !checking) answer.current?.scrollIntoView({ block: "nearest" });
  }, [check, checking]);
  const refused = check?.state === "failed" && check.failure.kind === "key";
  return (
    <section className="glass-panel site-card">
      <h3>
        <button
          type="button"
          className="site-card-header"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen(!open)}
        >
          <DisclosureChevron open={open} />
          <span className="site-card-name">{name}</span>
          {recommended && <span className="site-card-badge">{t("Recommended")}</span>}
          {saved && check?.state !== "failed" && (
            <span className="site-card-state">{enabled ? t("In use") : t("Off")}</span>
          )}
        </button>
      </h3>
      <div id={bodyId} className="site-card-body" hidden={!open}>
        <p>{siteReason(site)}</p>
        <SiteGuide site={site} />
        <form
          className="site-key"
          onSubmit={(event) => {
            event.preventDefault();
            if (key && !checking) onSaveAndCheck(site);
          }}
        >
          <TextInput
            type="password"
            startHere={startHere}
            label={t("{site} key", { site: name })}
            placeholder={t("Paste your key here")}
            value={key}
            onChange={(typed) => update((config) => withSiteKey(config, site, typed))}
          />
          <button type="submit" className="site-primary" aria-disabled={!key || checking}>
            {checking ? t("Checking…") : t("Save and check")}
          </button>
        </form>
        <div role="status" ref={answer} className="site-answer">
          {check?.state === "ok" && (
            <div className="site-check" data-state="ok">
              <p>
                {t("Your key works. This check cannot see how many downloads you have left today.")}
              </p>
              {onSearch && (
                <button
                  type="button"
                  className="site-primary"
                  onClick={() => onSearch(searchTitle)}
                >
                  {searchTitle
                    ? t("Search for “{title}”", { title: searchTitle })
                    : t("Search for a title")}
                </button>
              )}
            </div>
          )}
          {check?.state === "unsaved" && (
            <div className="site-check" data-state="failed">
              <p>{check.reason}</p>
            </div>
          )}
          {check?.state === "failed" && (
            <div className="site-check" data-state="failed">
              <p>
                {refused
                  ? t(
                      "{site} did not accept this key. Copy the whole key again and paste it here.",
                      {
                        site: name,
                      },
                    )
                  : localizeError(check.failure.message)}
              </p>
              <FailureDetail detail={check.failure.detail} />
              {!refused && (
                <p>
                  {t("Your key is saved. You can set up another site below, or start without one.")}
                </p>
              )}
              {!refused && onTranslateScreen && (
                <button type="button" className="site-secondary" onClick={onTranslateScreen}>
                  {translateLabel}
                </button>
              )}
            </div>
          )}
        </div>
        {saved && (
          <Toggle
            checked={enabled}
            onChange={(on) => update((config) => withSite(config, site, { enabled: on }))}
            label={t("Search this site")}
          />
        )}
        {site === "opensubtitles" && saved && (
          <Toggle
            checked={draft.subtitleSources.opensubtitles.enableOrgFallback}
            onChange={(on) => update((config) => withSite(config, site, { enableOrgFallback: on }))}
            label={t("Use the older opensubtitles.org if the main address fails")}
          />
        )}
      </div>
    </section>
  );
}
