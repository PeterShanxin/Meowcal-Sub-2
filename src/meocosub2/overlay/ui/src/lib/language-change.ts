import {
  LOCAL_TRANSLATION_ID,
  OCR_ONLY_ID,
  OCR_SOURCE_ID,
  SOURCE_TRANSLATION_ID,
} from "../state/mappers";
import type { BackendResult } from "./types";

export interface Picks {
  source: string | null;
  target: string | null;
}

/** A file offered for one side, best first. */
export interface OfferedFile {
  id: string;
  raw?: BackendResult;
}

export interface Side {
  language: string;
  changed: boolean;
  files: OfferedFile[];
}

/**
 * The picked file while its language stays, or else the best one in the new language.
 * Simplified and Traditional Chinese files are offered together, so a file in the chosen
 * script comes before one in the other.
 */
function pickFile({ language, changed, files }: Side, picked: (string | null)[]): string | null {
  const offered = files.filter((file) => file.raw);
  const exact = offered.filter(({ raw }) => raw?.language.toLowerCase() === language.toLowerCase());
  for (const some of changed ? [exact, offered] : [offered]) {
    const kept = picked.find((id) => some.some((file) => file.id === id));
    if (kept || some[0]) return kept ?? some[0].id;
  }
  return null;
}

/**
 * What to use for the same title in other languages. Reversing the pair reverses its files.
 * A step the viewer has not reached stays open.
 */
export function picksAfterLanguageChange(picks: Picks, source: Side, target: Side): Picks {
  if (!picks.source) return { source: null, target: null };
  const from = pickFile(source, [picks.source, picks.target]) ?? OCR_SOURCE_ID;
  const carried = picks.target === SOURCE_TRANSLATION_ID && !target.changed;
  const stays = carried && from === picks.source;
  if (!picks.target || picks.target === OCR_ONLY_ID || stays) {
    return { source: from, target: picks.target };
  }
  const others = { ...target, files: target.files.filter((file) => file.id !== from) };
  const into = pickFile(others, [picks.target, picks.source]);
  return {
    source: from,
    target: into ?? (from === OCR_SOURCE_ID ? OCR_ONLY_ID : LOCAL_TRANSLATION_ID),
  };
}
