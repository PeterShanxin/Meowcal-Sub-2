/** The ways an episode is written behind a title. The sites search by title alone. */
const EPISODE_MARKS = [
  /\s*\bs\d{1,2}\s*e\d{1,3}\b.*$/i,
  /\s+\d{1,2}x\d{1,3}\b.*$/i,
  /(?:^|\s+)(?:-\s*)?(?:season|episode|ep|s)\s*\.?\s*\d{1,3}\b.*$/i,
  /\s*第\s*[\d一二三四五六七八九十百]+\s*[季集话話期].*$/,
];

/** The title without its episode, or null when there is no episode to leave out. */
export function titleWithoutEpisode(query: string): string | null {
  let title = query.trim();
  for (const mark of EPISODE_MARKS) title = title.replace(mark, "");
  title = title.replace(/[\s:：,，-]+$/, "");
  return title && title !== query.trim() ? title : null;
}
