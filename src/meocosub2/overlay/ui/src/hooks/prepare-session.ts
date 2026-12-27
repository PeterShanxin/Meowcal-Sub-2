import { ApiError, api, type ClientLogBody, type PrepareBody } from "./use-api";

let pending: ClientLogBody | undefined;

async function deliver(): Promise<void> {
  let delay = 1000;
  while (pending) {
    const record = pending;
    try {
      await api.logClient(record, AbortSignal.timeout(5000));
      if (pending === record) pending = undefined;
    } catch {
      await new Promise((resolve) => setTimeout(resolve, delay));
      delay = Math.min(delay * 2, 30000);
    }
  }
}

function fetchCause(error: unknown): string | null {
  const cause = error instanceof Error ? error.cause : null;
  if (!(cause instanceof TypeError)) return null;
  // Browser errors can include the entire URL, including the run token.
  switch (cause.message) {
    case "Failed to fetch":
    case "Load failed":
    case "NetworkError when attempting to fetch resource.":
      return `TypeError: ${cause.message}`;
    default:
      return "TypeError";
  }
}

export async function prepareSession(
  body: PrepareBody,
  correlationId: string,
  isCurrent: () => boolean,
) {
  const startedAt = performance.now();
  let step = "prepare";
  try {
    await api.prepareSession(body);
    step = "state";
    return await api.getState();
  } catch (error) {
    if (isCurrent()) {
      const sending = pending !== undefined;
      pending = {
        event: "ui.session.prepare_failed",
        correlationId,
        data: {
          cause: fetchCause(error),
          status: error instanceof ApiError ? error.status : null,
          step,
          elapsedMs: Math.round(performance.now() - startedAt),
          visibility: document.visibilityState,
        },
      };
      if (!sending) void deliver();
    }
    throw error;
  }
}
