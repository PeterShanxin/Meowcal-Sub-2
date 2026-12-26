import { api } from "../hooks/use-api";

export function clientEventId(prefix: string): string {
  if (crypto.randomUUID) return `${prefix}-${crypto.randomUUID()}`;
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const random = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${prefix}-${random}`;
}

export function logClientEvent(
  event: string,
  data: Record<string, unknown> = {},
  correlationId?: string,
): void {
  void api.logClient({ event, correlationId, data }).catch(() => undefined);
}
