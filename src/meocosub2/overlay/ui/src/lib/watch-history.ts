import type { WatchedTitle } from "./types";

/** Each title takes two cursor places: the title itself, then its next episode. */
const PLACES = 2;

export function historyAction(
  titles: WatchedTitle[],
  cursor: number,
): { title: WatchedTitle; next: boolean } | null {
  const title = titles[Math.floor(Math.max(0, cursor) / PLACES)];
  return title ? { title, next: cursor > 0 && cursor % PLACES === 1 && !!title.next } : null;
}

export function moveInHistory(
  titles: WatchedTitle[],
  cursor: number,
  direction: "up" | "down" | "left" | "right",
): number {
  if (titles.length === 0) return -1;
  const backwards = direction === "up" || direction === "left";
  if (cursor < 0) return backwards ? (titles.length - 1) * PLACES : 0;
  const step = direction === "up" ? -1 : direction === "down" ? 1 : 0;
  const row = (Math.floor(cursor / PLACES) + step + titles.length) % titles.length;
  const onNext = step === 0 ? direction === "right" : cursor % PLACES === 1;
  return row * PLACES + (onNext && titles[row].next ? 1 : 0);
}
