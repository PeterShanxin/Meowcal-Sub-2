import { type AppUpdateCheck, tauri } from "../hooks/use-tauri";

export async function requestAppUpdate(
  status: AppUpdateCheck,
  actions: Pick<
    typeof tauri,
    "openStoreUpdate" | "openPortableUpdate" | "installAppUpdate"
  > = tauri,
): Promise<void> {
  if (status.storeUpdateAvailable) {
    await actions.openStoreUpdate();
  } else if (status.portableUpdateVersion) {
    await actions.openPortableUpdate(status.portableUpdateVersion);
  } else if (status.availableVersion) {
    await actions.installAppUpdate(status.availableVersion);
  }
}

/** The update the viewer started. Only one runs, whichever screen started it. */
export interface UpdateInstall {
  update: AppUpdateCheck | null;
  installing: boolean;
  /** How much of the package has arrived, or null while that is unknown. */
  percent: number | null;
  error: string | null;
}

const IDLE: UpdateInstall = { update: null, installing: false, percent: null, error: null };
let current = IDLE;
const listeners = new Set<() => void>();

function publish(next: UpdateInstall): void {
  current = next;
  for (const listener of listeners) listener();
}

export const updateInstall = {
  get: (): UpdateInstall => current,
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  /** Forgets a finished or failed attempt. A running one stays. */
  clear(): void {
    if (!current.installing) publish(IDLE);
  },
  /** Whether the update was handed over. A failure stays in the state for a retry. */
  async start(
    update: AppUpdateCheck,
    request: (update: AppUpdateCheck) => Promise<void> = requestAppUpdate,
  ): Promise<boolean> {
    if (current.installing) return false;
    publish({ update, installing: true, percent: null, error: null });
    let stopListening: (() => void) | null = null;
    try {
      stopListening = await tauri
        .listen("update-progress", (event) => {
          publish({ ...current, percent: (event as { payload: number | null }).payload });
        })
        .catch(() => null);
      await request(update);
      publish(IDLE);
      return true;
    } catch (caught: unknown) {
      publish({ update, installing: false, percent: null, error: String(caught) });
      return false;
    } finally {
      stopListening?.();
    }
  },
};
