import { useEffect, useRef, useState } from "react";
import type { BackendConfig, LanguagesPayload } from "../../lib/types";
import { applyLanguageChoice } from "../../state/mappers";

export function chooseDraftLanguage(
  config: BackendConfig,
  sources: LanguagesPayload["sources"],
  side: "source" | "target",
  code: string,
): BackendConfig {
  const languages = applyLanguageChoice(config.languages, side, code);
  if (languages.source === config.languages.source) return { ...config, languages };
  const reader = sources.find((option) => option.code === languages.source)?.ocrLanguage;
  return {
    ...config,
    languages,
    capture: { ...config.capture, ocrLanguage: reader ?? languages.source },
  };
}

/**
 * The settings draft, reset whenever the saved config changes. The interface
 * language saves on its own and broadcasts a new config; with unsaved edits
 * pending, only the language is taken from it so those edits survive.
 */
export function useSettingsDraft(initialConfig: BackendConfig) {
  const [draft, setDraft] = useState<BackendConfig>(initialConfig);
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  useEffect(() => {
    if (dirtyRef.current) {
      setDraft((current) => ({ ...current, ui: initialConfig.ui }));
      return;
    }
    setDraft(initialConfig);
    setDirty(false);
  }, [initialConfig]);
  return { draft, setDraft, dirty, setDirty };
}
