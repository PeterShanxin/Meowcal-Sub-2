import type { BackendConfig } from "./types";

/** The order they are offered in: the quickest one to set up comes first. */
export const SITE_IDS = ["subdl", "opensubtitles", "assrt"] as const;
export type SiteId = (typeof SITE_IDS)[number];

export const SITE_NAMES: Record<SiteId, string> = {
  subdl: "SubDL",
  opensubtitles: "OpenSubtitles",
  assrt: "ASSRT",
};

/** The key saved for a site. ASSRT calls its own a token. */
export function siteKey(config: BackendConfig, site: SiteId): string {
  const sites = config.subtitleSources;
  return site === "assrt" ? sites.assrt.token : sites[site].apiKey;
}

/** A copied key often brings a space or a line break along. Entering one turns the site on. */
export function withSiteKey(config: BackendConfig, site: SiteId, typed: string): BackendConfig {
  const key = typed.trim();
  const saved = site === "assrt" ? { token: key } : { apiKey: key };
  return withSite(config, site, key ? { ...saved, enabled: true } : saved);
}

export function withSite<S extends keyof BackendConfig["subtitleSources"]>(
  config: BackendConfig,
  site: S,
  patch: Partial<BackendConfig["subtitleSources"][S]>,
): BackendConfig {
  const sites = config.subtitleSources;
  return {
    ...config,
    subtitleSources: { ...sites, [site]: { ...sites[site], ...patch } },
  };
}

/** Whether text could be a key at all. Copying a page along with it is an easy mistake. */
export function looksLikeKey(text: string): boolean {
  return /^[\x21-\x7e]{1,512}$/.test(text);
}

export function readySites(config: BackendConfig | null): SiteId[] {
  if (!config) return [];
  return SITE_IDS.filter(
    (site) => config.subtitleSources[site].enabled && siteKey(config, site) !== "",
  );
}
