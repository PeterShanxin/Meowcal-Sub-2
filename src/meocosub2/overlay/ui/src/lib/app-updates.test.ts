import { afterEach, describe, expect, it, vi } from "vitest";
import type { AppUpdateCheck } from "../hooks/use-tauri";
import { requestAppUpdate, updateInstall } from "./app-updates";

const current: AppUpdateCheck = {
  enabled: true,
  currentVersion: "0.4.0",
  availableVersion: null,
  storeUpdateAvailable: false,
  portableUpdateVersion: null,
  reason: null,
};

describe("update actions", () => {
  it("opens the Store only when a Store package update is available", async () => {
    const actions = {
      openPortableUpdate: vi.fn(async () => undefined),
      openStoreUpdate: vi.fn(async () => undefined),
      installAppUpdate: vi.fn(async () => undefined),
    };
    await requestAppUpdate(current, actions);
    expect(actions.openStoreUpdate).not.toHaveBeenCalled();
    expect(actions.installAppUpdate).not.toHaveBeenCalled();
    await requestAppUpdate({ ...current, storeUpdateAvailable: true }, actions);
    expect(actions.openStoreUpdate).toHaveBeenCalledOnce();
    await requestAppUpdate({ ...current, portableUpdateVersion: "0.4.2" }, actions);
    expect(actions.openPortableUpdate).toHaveBeenCalledWith("0.4.2");
    expect(actions.installAppUpdate).not.toHaveBeenCalled();
  });

  it("routes the GitHub installer to the exact signed version", async () => {
    const actions = {
      openPortableUpdate: vi.fn(async () => undefined),
      openStoreUpdate: vi.fn(async () => undefined),
      installAppUpdate: vi.fn(async () => undefined),
    };
    await requestAppUpdate({ ...current, availableVersion: "0.5.0" }, actions);
    expect(actions.installAppUpdate).toHaveBeenCalledWith("0.5.0");
    expect(actions.openStoreUpdate).not.toHaveBeenCalled();
  });
});

describe("a running update", () => {
  const update = { ...current, availableVersion: "0.5.0" };
  afterEach(() => {
    updateInstall.clear();
    vi.unstubAllGlobals();
  });

  it("shares its progress and refuses a second start", async () => {
    let progress: (event: unknown) => void = () => undefined;
    const unlisten = vi.fn();
    vi.stubGlobal("window", {
      __TAURI__: {
        event: {
          listen: async (_: string, handler: (event: unknown) => void) => {
            progress = handler;
            return unlisten;
          },
        },
      },
    });
    let finish: () => void = () => undefined;
    const request = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    const seen = vi.fn();
    const unsubscribe = updateInstall.subscribe(seen);

    const running = updateInstall.start(update, request);
    await vi.waitFor(() => expect(request).toHaveBeenCalledWith(update));
    progress({ payload: 43 });
    expect(updateInstall.get()).toEqual({ update, installing: true, percent: 43, error: null });
    expect(await updateInstall.start(update, request)).toBe(false);
    updateInstall.clear();
    expect(updateInstall.get().installing).toBe(true);

    finish();
    expect(await running).toBe(true);
    expect(updateInstall.get().update).toBeNull();
    expect(unlisten).toHaveBeenCalledOnce();
    expect(seen).toHaveBeenCalled();
    unsubscribe();
  });

  it("keeps a failed update ready to try again", async () => {
    vi.stubGlobal("window", {});
    const request = vi.fn().mockRejectedValueOnce("offline").mockResolvedValueOnce(undefined);
    expect(await updateInstall.start(update, request)).toBe(false);
    expect(updateInstall.get()).toEqual({
      update,
      installing: false,
      percent: null,
      error: "offline",
    });
    expect(await updateInstall.start(update, request)).toBe(true);
    expect(updateInstall.get().error).toBeNull();
  });
});
