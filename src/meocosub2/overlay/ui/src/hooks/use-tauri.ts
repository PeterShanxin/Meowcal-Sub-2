import type { PlatePosition } from "../lib/types";

type UnlistenFn = () => void;

interface TauriLike {
  core?: { invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T> };
  invoke?: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
  event?: {
    listen: (event: string, handler: (payload: unknown) => void) => Promise<UnlistenFn>;
  };
}

function getTauri(): TauriLike | null {
  const w = window as unknown as { __TAURI__?: TauriLike };
  return w.__TAURI__ ?? null;
}

export function isTauri(): boolean {
  return getTauri() !== null;
}

export async function invokeTauri<T>(
  cmd: string,
  args?: Record<string, unknown>,
): Promise<T | null> {
  const t = getTauri();
  if (!t) return null;
  const fn = t.core?.invoke ?? t.invoke;
  if (!fn) return null;
  return fn<T>(cmd, args);
}

/** Subscribes to a shell event, or resolves null outside the desktop shell. */
export async function listenTauri(
  event: string,
  handler: (payload: unknown) => void,
): Promise<UnlistenFn | null> {
  const listen = getTauri()?.event?.listen;
  if (!listen) return null;
  return listen(event, handler);
}

export interface AppUpdateCheck {
  enabled: boolean;
  currentVersion: string;
  availableVersion: string | null;
  storeUpdateAvailable: boolean;
  portableUpdateVersion: string | null;
  reason: string | null;
}

export const tauri = {
  /** `recorded` keeps the overlay in recordings and streams. */
  enterLiveMode: (region: number[], platePosition: PlatePosition | null, recorded: boolean) =>
    invokeTauri<void>("enter_live_mode", { region, platePosition, recorded }),
  exitLiveMode: (quietly: boolean) => invokeTauri<void>("exit_live_mode", { quietly }),
  setLivePanel: (heightCss: number) => invokeTauri<void>("set_live_panel", { heightCss }),
  peekLiveControls: () => invokeTauri<void>("peek_live_controls"),
  peekLiveStatus: (statusWidthCss: number) =>
    invokeTauri<void>("peek_live_controls", { statusWidthCss }),
  resetPlatePosition: () => invokeTauri<void>("reset_plate_position"),
  openSubtitleProviderHelp: (provider: string) =>
    invokeTauri<void>("open_subtitle_provider_help", { provider }),
  openAreaSelector: () => invokeTauri<void>("open_area_selector"),
  stopTranslation: () => invokeTauri<void>("stop_translation"),
  getApiBase: () => invokeTauri<string>("get_api_base"),
  checkAppUpdate: (automatic = false) =>
    invokeTauri<AppUpdateCheck>("check_app_update", { automatic }),
  openStoreUpdate: () => invokeTauri<void>("open_update_page"),
  openPortableUpdate: (portableVersion: string) =>
    invokeTauri<void>("open_update_page", { portableVersion }),
  installAppUpdate: (expectedVersion: string) =>
    invokeTauri<void>("install_app_update", { expectedVersion }),
  setTrayLocale: (locale: string) => invokeTauri<void>("set_tray_locale", { locale }),
  listen: listenTauri,
};
