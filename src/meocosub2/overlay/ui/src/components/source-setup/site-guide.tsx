import type { JSX } from "react";
import { t } from "../../i18n";
import type { SiteId } from "../../lib/subtitle-sites";
import { ProviderKeyLink } from "../variants/provider-key-link";

export function siteReason(site: SiteId): string {
  if (site === "subdl")
    return t("The quickest to set up: one free account, one key, and many free searches a day.");
  if (site === "opensubtitles")
    return t("A very large library, but only a few free downloads a day.");
  return t("Mostly Chinese subtitles, on a site that is in Chinese.");
}

/**
 * How to get a key, kept to what a redesign of the site would not change. The
 * link is the only address, and it is the one the app has always opened.
 */
function siteSteps(site: SiteId): string[] {
  const account =
    site === "assrt"
      ? t("Create a free account there, or sign in. The site is in Chinese.")
      : t("Create a free account there, or sign in.");
  const paste = t("Paste it below, then press “Save and check”.");
  if (site === "subdl")
    return [
      account,
      t("Copy the API key from that page. If there is none yet, create one there first."),
      paste,
    ];
  if (site === "opensubtitles")
    return [
      account,
      t(
        "Add a “consumer” with any name, then copy its API key. A consumer is what the site calls an app. You are not buying anything.",
      ),
      paste,
    ];
  return [account, t("Copy the API token from your account page."), paste];
}

export function SiteGuide({ site }: { site: SiteId }): JSX.Element {
  return (
    <ol className="site-steps">
      <li>
        <ProviderKeyLink provider={site} />
      </li>
      {siteSteps(site).map((step) => (
        <li key={step}>{step}</li>
      ))}
    </ol>
  );
}
