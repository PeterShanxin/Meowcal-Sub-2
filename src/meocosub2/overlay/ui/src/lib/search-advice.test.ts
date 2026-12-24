import { expect, it } from "vitest";
import { titleWithoutEpisode } from "./search-advice";

it.each([
  ["Harbor S01E02", "Harbor"],
  ["Harbor s1 e2 1080p", "Harbor"],
  ["Harbor 1x02", "Harbor"],
  ["Harbor Season 2 Episode 3", "Harbor"],
  ["Harbor - Ep. 12", "Harbor"],
  ["港湾 第3集", "港湾"],
  ["港湾第二季", "港湾"],
  ["港の町 第12話", "港の町"],
])("leaves the episode out of %s", (query, title) => {
  expect(titleWithoutEpisode(query)).toBe(title);
});

it.each([
  "Paper Lanterns",
  "Paper Lanterns 2021",
  "1917",
  "S01E02",
  "第九区",
  "Apollo 13",
  "Ocean's 11",
  "Ocean’s 8",
])("has nothing to leave out of %s", (query) => {
  expect(titleWithoutEpisode(query)).toBeNull();
});
