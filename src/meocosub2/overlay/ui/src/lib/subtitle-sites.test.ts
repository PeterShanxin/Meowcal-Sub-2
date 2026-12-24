import { expect, it } from "vitest";
import { readySites, siteKey, withSite, withSiteKey } from "./subtitle-sites";
import type { BackendConfig } from "./types";

const config = {
  subtitleSources: {
    opensubtitles: {
      enabled: true,
      apiKey: "",
      username: "",
      password: "",
      enableOrgFallback: true,
    },
    subdl: { enabled: false, apiKey: "" },
    assrt: { enabled: true, token: "" },
    tmdb: { apiKey: "", mergeEnabled: true },
  },
} as BackendConfig;

it("needs a key and the switch before a site is ready", () => {
  expect(readySites(null)).toEqual([]);
  expect(readySites(config)).toEqual([]);
  const saved = withSiteKey(config, "assrt", "token");
  expect(readySites(saved)).toEqual(["assrt"]);
  expect(readySites(withSite(saved, "assrt", { enabled: false }))).toEqual([]);
});

it("stores a pasted key without the space around it and turns its site on", () => {
  const saved = withSiteKey(config, "subdl", "  sd-key\n");
  expect(siteKey(saved, "subdl")).toBe("sd-key");
  expect(saved.subtitleSources.subdl.enabled).toBe(true);
  expect(siteKey(config, "subdl")).toBe("");
});

it("leaves the switch alone when a key is removed", () => {
  const saved = withSite(withSiteKey(config, "subdl", "key"), "subdl", { enabled: false });
  const cleared = withSiteKey(saved, "subdl", "");
  expect(cleared.subtitleSources.subdl).toEqual({ enabled: false, apiKey: "" });
});
