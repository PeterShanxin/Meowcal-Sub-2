import { describe, expect, it } from "vitest";
import type { WatchedTitle } from "./types";
import { historyAction, moveInHistory } from "./watch-history";

const series = { id: "a", next: { season: 1, episode: 2 } } as WatchedTitle;
const film = { id: "b", next: null } as WatchedTitle;
const titles = [series, film, series];

describe("moving through the watch history", () => {
  it("enters at the near end", () => {
    expect(moveInHistory(titles, -1, "down")).toBe(0);
    expect(moveInHistory(titles, -1, "right")).toBe(0);
    expect(moveInHistory(titles, -1, "up")).toBe(4);
    expect(moveInHistory([], -1, "down")).toBe(-1);
  });

  it("goes sideways between a title and its next episode", () => {
    expect(moveInHistory(titles, 0, "right")).toBe(1);
    expect(moveInHistory(titles, 1, "left")).toBe(0);
    expect(moveInHistory(titles, 2, "right")).toBe(2);
  });

  it("goes up and down by title, and wraps", () => {
    expect(moveInHistory(titles, 0, "down")).toBe(2);
    expect(moveInHistory(titles, 1, "down")).toBe(2);
    expect(moveInHistory(titles, 1, "up")).toBe(5);
    expect(moveInHistory(titles, 4, "down")).toBe(0);
  });

  it("opens what the cursor is on, or the newest title", () => {
    expect(historyAction(titles, -1)).toEqual({ title: series, next: false });
    expect(historyAction(titles, 1)).toEqual({ title: series, next: true });
    expect(historyAction(titles, 2)).toEqual({ title: film, next: false });
    expect(historyAction(titles, 3)).toEqual({ title: film, next: false });
    expect(historyAction([], 0)).toBeNull();
  });
});
