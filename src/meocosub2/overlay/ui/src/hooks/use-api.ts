import type {
  AutomaticAction,
  AutomaticProfile,
  BackendSnapshot,
  EngineStatus,
  LanguagesPayload,
  SourceInspection,
  WatchedTitle,
} from "../lib/types";
import { accessToken } from "../lib/session";

/** The backend answered with an error status. */
export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export class ComponentError extends ApiError {
  readonly component: "translation" | "ocr";

  constructor(message: string, status: number, component: "translation" | "ocr") {
    super(message, status);
    this.component = component;
  }
}

const API_BASE = "";

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const init: RequestInit = {
    method,
    signal,
    headers: {
      "Content-Type": "application/json",
      "X-Meowcal-Token": accessToken,
    },
  };
  if (body !== undefined) init.body = JSON.stringify(body);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch (cause) {
    // The studio and its backend are the same install, so a request that never
    // left means the backend is down - "Failed to fetch" says nothing the reader
    // can act on.
    throw new Error("Meowcal's backend is not responding. It may still be starting up.", {
      cause,
    });
  }
  if (!res.ok) {
    let detail: string;
    try {
      const j = (await res.json()) as { detail?: string };
      detail = j?.detail ?? "";
    } catch {
      detail = await res.text().catch(() => "");
    }
    // The backend's own wording names the provider and the reason; the method and
    // path belong in the event log, not in front of the reader.
    const message = detail.trim() || `The backend returned ${res.status} ${res.statusText}.`;
    const component = res.headers.get("X-Meowcal-Repair");
    if (component === "translation" || component === "ocr")
      throw new ComponentError(message, res.status, component);
    throw new ApiError(message, res.status);
  }
  return (await res.json()) as T;
}

export interface SearchResponse {
  results: BackendSnapshot["search_results"];
  matches: BackendSnapshot["search_matches"];
  works: BackendSnapshot["search_works"];
  warnings: string[];
}

export interface HydrateEpisodeResponse {
  hydrated: boolean;
  matchId: string | null;
  results: BackendSnapshot["search_results"];
  matches: BackendSnapshot["search_matches"];
  works: BackendSnapshot["search_works"];
}

export interface HydrateSeasonResponse {
  hydrated: boolean;
  hydratedEpisodes: number;
  results: BackendSnapshot["search_results"];
  matches: BackendSnapshot["search_matches"];
  works: BackendSnapshot["search_works"];
}

export type RepairComponent = "translation" | "acceleration" | "ocr" | "matching";
export interface RepairResult {
  components: Record<
    RepairComponent,
    {
      state: "healthy" | "restored" | "notInstalled" | "needsDownload" | "failed";
      detail?: string;
    }
  >;
  ocrLanguage: string;
}

export interface RepairProgress {
  message: string;
  completed: Partial<RepairResult["components"]>;
}

export interface PrepareBody {
  mode: "subtitle_pair" | "ocr_fallback" | "auto_candidates";
  matchId?: string | null;
  sourceResultId?: string | null;
  targetResultId?: string | null;
}

export interface StartIntent {
  sessionId: string | null;
  startGeneration?: number;
}

export interface ClientLogBody {
  event: string;
  level?: "debug" | "info" | "warning" | "error";
  correlationId?: string | null;
  data?: Record<string, unknown>;
}

export interface EditorFile {
  key: string;
  role: "source" | "target";
  filename: string;
  content?: string;
  revision?: string;
  error?: string;
}

export interface EditorFiles {
  sessionId: string;
  files: EditorFile[];
}

export interface SubtitleEdits {
  sessionId: string;
  revisions: Record<string, string>;
  files: { key: string; format: "srt" | "vtt"; content: string }[];
}

export const api = {
  getEditorFiles: (sessionId: string) =>
    request<EditorFiles>("GET", `/api/subtitle-editor/${encodeURIComponent(sessionId)}`),
  saveSubtitleEdits: (body: SubtitleEdits) =>
    request<{ session: BackendSnapshot["prepared_session"]; state: BackendSnapshot }>(
      "POST",
      "/api/subtitle-editor/save",
      body,
    ),
  getState: () => request<BackendSnapshot>("GET", "/api/state"),
  getRuntimeDiagnostics: () =>
    request<Record<string, unknown> | null>("GET", "/api/runtime-diagnostics"),
  getConfig: () => request<BackendSnapshot["config"]>("GET", "/api/config"),
  // The backend merges what it is given against the config it holds, so a
  // caller changing one setting sends that setting rather than the whole file.
  putConfig: (payload: Partial<BackendSnapshot["config"]>) =>
    request<BackendSnapshot["config"]>("PUT", "/api/config", payload),
  getDefaultConfig: () => request<BackendSnapshot["config"]>("GET", "/api/config/defaults"),
  getLanguages: () => request<LanguagesPayload>("GET", "/api/languages"),
  getEngineStatus: () => request<EngineStatus>("GET", "/api/engine/status"),
  checkRepair: (
    operationId: string,
    allowDownload: boolean,
    requireTranslation: boolean,
    ocrPack?: string,
  ) =>
    request<RepairResult>("POST", "/api/engine/repair", {
      allowDownload,
      requireTranslation,
      ocrPack,
      operationId,
    }),
  getRepairProgress: (id: string, signal: AbortSignal) =>
    request<RepairProgress | null>(
      "GET",
      `/api/engine/repair/progress?operationId=${encodeURIComponent(id)}`,
      undefined,
      signal,
    ),
  installEngine: () => request<EngineStatus>("POST", "/api/engine/install"),
  getAutomaticProfile: () => request<AutomaticProfile | null>("GET", "/api/engine/automatic"),
  configureAutomatic: (action: AutomaticAction, intent?: StartIntent, operationId?: string) =>
    request<AutomaticProfile | null>("POST", "/api/engine/automatic", {
      action,
      ...intent,
      operationId,
    }),
  installOcrLanguage: (languageTag: string) =>
    request<{ status: string }>("POST", "/api/ocr/install", { languageTag }),
  search: (
    title: string,
    sourceLanguage?: string,
    targetLanguage?: string,
    correlationId?: string,
  ): Promise<SearchResponse> =>
    request("POST", "/api/search", { title, sourceLanguage, targetLanguage, correlationId }),
  hydrateEpisode: (
    workId: string,
    title: string,
    season: number,
    episode: number,
    correlationId?: string,
  ): Promise<HydrateEpisodeResponse> =>
    request("POST", "/api/search/episode", { workId, title, season, episode, correlationId }),
  hydrateSeason: (
    workId: string,
    title: string,
    season: number,
    correlationId?: string,
  ): Promise<HydrateSeasonResponse> =>
    request("POST", "/api/search/season", { workId, title, season, correlationId }),
  logClient: (body: ClientLogBody, signal?: AbortSignal) =>
    request<{ status: string }>("POST", "/api/log/client", body, signal),
  inspectSource: (body: { sourceResultId: string; matchId?: string | null }) =>
    request<SourceInspection>("POST", "/api/source/inspect", body),
  prepareSession: (body: PrepareBody) =>
    request<{ session: BackendSnapshot["prepared_session"] }>("POST", "/api/session/prepare", body),
  getWatchHistory: () => request<WatchedTitle[]>("GET", "/api/watch-history"),
  removeWatchedTitle: (id: string) =>
    request<WatchedTitle[]>("DELETE", `/api/watch-history/${encodeURIComponent(id)}`),
  startSession: (intent: StartIntent) =>
    request<{ status: string }>("POST", "/api/session/start", intent),
  changeTargetLanguage: (language: string) =>
    request<{ targetFileId: string | null; usesFile: boolean }>(
      "POST",
      "/api/session/target-language",
      { language },
    ),
  previewStyle: (overlay: Record<string, unknown>, sample: boolean) =>
    request<{ status: string }>("POST", "/api/overlay/style-preview", { overlay, sample }),
  stopSession: () => request<{ status: string }>("POST", "/api/session/stop"),
};
