import { afterEach, beforeEach, expect, it, vi } from "vitest";

const body = { mode: "ocr_fallback", matchId: "Private Title" } as const;
const message = "Meowcal's backend is not responding. It may still be starting up.";
const fetchMock = vi.fn<typeof fetch>();
const logged = () => Response.json({ status: "logged" });

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  vi.stubGlobal("window", {
    location: { href: "http://localhost/?token=run-secret" },
    __TAURI__: {},
  });
  vi.stubGlobal("document", { visibilityState: "hidden" });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  fetchMock.mockReset();
});

async function prepare(id = "prepare-test", current = true) {
  const { prepareSession } = await import("./prepare-session");
  return prepareSession(body, id, () => current);
}

it("delivers the original failure after three seconds offline", async () => {
  const cause = new TypeError("Failed to fetch");
  fetchMock.mockRejectedValue(cause);
  await expect(prepare()).rejects.toMatchObject({ message, cause });
  await vi.advanceTimersByTimeAsync(2999);
  expect(fetchMock).toHaveBeenCalledTimes(3);
  fetchMock.mockResolvedValue(logged());
  await vi.advanceTimersByTimeAsync(31000);
  expect(fetchMock).toHaveBeenCalledTimes(4);
  const [path, init] = fetchMock.mock.calls[3];
  expect(path).toBe("/api/log/client");
  expect(JSON.parse(String(init?.body))).toEqual({
    event: "ui.session.prepare_failed",
    correlationId: "prepare-test",
    data: {
      cause: "TypeError: Failed to fetch",
      status: null,
      step: "prepare",
      elapsedMs: 0,
      visibility: "hidden",
    },
  });
});

it("waits for a slow acknowledgement and keeps only the latest pending failure", async () => {
  let acknowledge!: (response: Response) => void;
  fetchMock
    .mockRejectedValueOnce(new TypeError())
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          acknowledge = resolve;
        }),
    )
    .mockRejectedValue(new TypeError());
  await expect(prepare()).rejects.toThrow(message);
  await expect(prepare("second")).rejects.toThrow(message);
  await expect(prepare("third")).rejects.toThrow(message);
  await vi.advanceTimersByTimeAsync(4000);
  expect(fetchMock).toHaveBeenCalledTimes(4);
  fetchMock.mockResolvedValue(logged());
  acknowledge(logged());
  await vi.advanceTimersByTimeAsync(0);
  expect(fetchMock).toHaveBeenCalledTimes(5);
  expect(fetchMock.mock.calls[4][1]?.body).toContain("third");
});

it("bounds a stalled delivery and slows retries during a long outage", async () => {
  const controller = new AbortController();
  const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(controller.signal);
  fetchMock
    .mockRejectedValue(new TypeError())
    .mockRejectedValueOnce(new TypeError())
    .mockImplementationOnce(
      (_, init) =>
        new Promise((_, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new Error()));
        }),
    );
  await expect(prepare()).rejects.toThrow(message);
  expect(timeout).toHaveBeenCalledWith(5000);
  controller.abort();
  await vi.advanceTimersByTimeAsync(90000);
  expect(fetchMock).toHaveBeenCalledTimes(8);
  fetchMock.mockResolvedValue(logged());
  await vi.advanceTimersByTimeAsync(30000);
  expect(fetchMock).toHaveBeenCalledTimes(9);
});

it.each([true, false])(
  "keeps private text out of the state failure (network %s)",
  async (network) => {
    const detail = "Private Title C:/private.srt key=secret http://localhost/?token=run-secret";
    fetchMock
      .mockImplementationOnce(async () => {
        await new Promise((resolve) => setTimeout(resolve, 120));
        return logged();
      })
      .mockImplementationOnce(async () => {
        if (network) throw new TypeError(detail);
        return Response.json({ detail }, { status: 500 });
      })
      .mockResolvedValue(logged());
    const failed = expect(prepare()).rejects.toThrow(network ? message : detail);
    await vi.advanceTimersByTimeAsync(120);
    await failed;
    expect(fetchMock.mock.calls[1][0]).toBe("/api/state");
    expect(JSON.parse(String(fetchMock.mock.calls[2][1]?.body))).toEqual({
      event: "ui.session.prepare_failed",
      correlationId: "prepare-test",
      data: {
        cause: network ? "TypeError" : null,
        status: network ? null : 500,
        step: "state",
        elapsedMs: 120,
        visibility: "hidden",
      },
    });
  },
);

it("ignores a superseded selection", async () => {
  fetchMock.mockRejectedValue(new TypeError());
  await expect(prepare("old", false)).rejects.toThrow(message);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});
