import type { JSX } from "react";
import { useEffect, useRef, useState } from "react";
import { api } from "../hooks/use-api";
import { localizeError, t, useLocale } from "../i18n";
import { displayName } from "../i18n/language-names";
import type { LanguageOption } from "../lib/types";
import { LOCAL_TRANSLATION_ID, OCR_ONLY_ID } from "../state/mappers";
import { store, useStore } from "../state/store";
import { findLanguages } from "./language-picker";

/** What the subtitles are translated into. What is on screen stays the source. */
export function LanguagePanel(): JSX.Element {
  const locale = useLocale();
  const targets = useStore((state) => state.languages?.targets) ?? [];
  const pair = useStore((state) => state.config?.languages);
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");
  const [changing, setChanging] = useState<string | null>(null);
  const latest = useRef(0);
  const search = useRef<HTMLInputElement>(null);
  const matches = findLanguages(targets, query, locale);

  useEffect(() => search.current?.focus({ preventScroll: true }), []);

  const choose = async (option: LanguageOption): Promise<void> => {
    if (option.code === pair?.target && changing === null) return;
    const turn = ++latest.current;
    const language = displayName(option.tag, option.label, locale);
    setChanging(option.code);
    setNote(t("Changing to {language}...", { language }));
    try {
      const { targetFileId, usesFile } = await api.changeTargetLanguage(option.code);
      if (turn !== latest.current) return;
      store.set(({ config, selectedTargetId }) => ({
        config: config && {
          ...config,
          languages: { ...config.languages, target: option.code },
        },
        selectedTargetId:
          targetFileId ??
          (selectedTargetId === OCR_ONLY_ID ? selectedTargetId : LOCAL_TRANSLATION_ID),
      }));
      setNote(
        usesFile
          ? t("{language}: using a subtitle file", { language })
          : t("{language}: translated by AI", { language }),
      );
    } catch (error) {
      if (turn !== latest.current) return;
      setNote(localizeError(error instanceof Error ? error.message : String(error)));
    }
    setChanging(null);
  };

  return (
    <div className="live-languages">
      <input
        ref={search}
        type="search"
        aria-label={t("Find a language")}
        placeholder={t("Find a language")}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <p role="status" className="live-panel-note" title={note}>
        {note}
      </p>
      <div className="live-languages-choices">
        {matches.map((option) => (
          <button
            type="button"
            key={option.tag}
            aria-pressed={option.code === (changing ?? pair?.target)}
            disabled={option.code.toLowerCase() === pair?.source.toLowerCase()}
            onClick={() => void choose(option)}
          >
            {displayName(option.tag, option.label, locale)}
          </button>
        ))}
        {matches.length === 0 && <p>{t("No matching languages.")}</p>}
      </div>
    </div>
  );
}
