import { beforeEach, describe, expect, it } from "vitest";

import { setUiLanguage } from "../i18n";
import type { BackendSnapshot } from "../lib/types";
import { subtitleMatch } from "./mappers";

beforeEach(() => setUiLanguage("en"));

describe("subtitleMatch", () => {
  const session = (overrides: Partial<BackendSnapshot>): BackendSnapshot =>
    ({
      search_matches: [
        {
          matchId: "harbor-2",
          title: "Night Ferry",
          parentTitle: "Harbor",
          season: 1,
          episode: 2,
        },
        { matchId: "lanterns", title: "Paper Lanterns", parentTitle: null },
      ],
      prepared_session: { title: "harbor", feature_id: "harbor-2" },
      subtitle_match: "matched",
      ...overrides,
    }) as BackendSnapshot;

  it("names the matched episode by its series", () => {
    expect(subtitleMatch(session({}))).toEqual({
      state: "matched",
      label: "Matched",
      title: "Harbor",
      episode: "S01E02",
    });
  });

  it("names a matched film without an episode", () => {
    const prepared = { title: "paper", feature_id: "lanterns" };
    const match = subtitleMatch(session({ prepared_session: prepared as never }));
    expect([match.title, match.episode]).toEqual(["Paper Lanterns", ""]);
  });

  it("falls back to the session's title once the search is gone", () => {
    expect(subtitleMatch(session({ search_matches: [] })).title).toBe("harbor");
  });

  it("names nothing before a match", () => {
    for (const state of ["matching", "unmatched", "translating"] as const) {
      expect(subtitleMatch(session({ subtitle_match: state })).title).toBe("");
    }
    expect(subtitleMatch(null).state).toBe("matching");
  });
});
