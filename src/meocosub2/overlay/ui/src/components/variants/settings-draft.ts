import { useEffect, useRef, useState } from "react";
import { api } from "../../hooks/use-api";
import type { BackendConfig, LanguagesPayload } from "../../lib/types";
import { applyLanguageChoice } from "../../state/mappers";

export interface SectionProps {
  draft: BackendConfig;
  update: (patch: (config: BackendConfig) => BackendConfig) => void;
}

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
 * Closing Settings drops them: the live controls change the config meanwhile,
 * and saving an old draft would undo that.
 */
export function useSettingsDraft(initialConfig: BackendConfig, open: boolean) {
  const [draft, setDraft] = useState<BackendConfig>(initialConfig);
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  useEffect(() => {
    if (open && dirtyRef.current) {
      setDraft((current) => ({ ...current, ui: initialConfig.ui }));
      return;
    }
    setDraft(initialConfig);
    setDirty(false);
  }, [initialConfig, open]);
  return { draft, setDraft, dirty, setDirty };
}

/** What every setting starts as, or null until it is known. */
export function useDefaultConfig(open: boolean): BackendConfig | null {
  const [defaults, setDefaults] = useState<BackendConfig | null>(null);
  useEffect(() => {
    if (!open || defaults) return;
    let current = true;
    api.getDefaultConfig().then(
      (config) => current && setDefaults(config),
      // Without them, nothing offers to go back to them.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [open, defaults]);
  return defaults;
}
