import { useCallback, useEffect, useRef } from "react";
import { t } from "../i18n";
import type { EngineStatus } from "../lib/types";
import { store, useStore } from "../state/store";
import { dismissNotice, showFailure } from "./use-notices";
import { api } from "./use-api";

/** The action's name, with its price while there still is one. */
export function useScreenTranslationLabel(): string {
  const missing = useStore((state) => state.engine?.phase === "needsSetup");
  return missing
    ? t("Download 1.1 GB and translate the screen")
    : t("Translate on-screen subtitles");
}

/** Phases in which the translation has to be downloaded before it can run. */
const NOT_INSTALLED: ReadonlySet<EngineStatus["phase"] | undefined> = new Set([
  "needsSetup",
  "failed",
]);

export async function installEngine(): Promise<void> {
  const engine = await api.installEngine().catch(() => null);
  if (engine) store.set({ engine });
}

/**
 * Translates the screen, whatever that takes: a missing translation is downloaded
 * first, and the viewer's choice is carried out when it is there. Any other choice
 * they make meanwhile takes its place, by clearing `awaitingEngine`.
 */
export function useScreenTranslation(prepare: () => void): () => void {
  const phase = useStore((state) => state.engine?.phase);
  const requesting = useRef(false);

  /** Goes on with the choice as far as it can: when it is made, and on each new phase. */
  const proceed = useCallback(
    async (chosen: boolean): Promise<void> => {
      if (requesting.current) return;
      if (chosen) {
        dismissNotice();
        store.set({ awaitingEngine: true });
        if (NOT_INSTALLED.has(store.get().engine?.phase)) {
          requesting.current = true;
          await installEngine();
          requesting.current = false;
        }
      }
      const { awaitingEngine, engine } = store.get();
      if (!awaitingEngine || engine?.phase === "installing") return;
      store.set({ awaitingEngine: false });
      if (NOT_INSTALLED.has(engine?.phase)) showFailure(engine?.message, () => void proceed(true));
      else prepare();
    },
    [prepare],
  );

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new phase is when to go on
  useEffect(() => void proceed(false), [phase, proceed]);

  return useCallback(() => void proceed(true), [proceed]);
}
