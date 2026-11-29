export type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

export type JsonRecord = Record<string, unknown>;

export function isRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function requestJson<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  const method = (options.method ?? "GET").toUpperCase();
  if (
    method !== "GET" &&
    method !== "HEAD" &&
    typeof document !== "undefined"
  ) {
    const csrfPair = document.cookie
      .split(";")
      .map((part) => part.trim())
      .find((part) => part.startsWith("heimdall_csrf="));
    if (csrfPair)
      headers.set(
        "x-csrf-token",
        decodeURIComponent(csrfPair.split("=").slice(1).join("=")),
      );
  }
  if (options.body !== undefined && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }

  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    method,
    headers,
    cache: "no-store",
  });
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text) as unknown;
    } catch {
      body = null;
    }
  }

  if (!response.ok) {
    const envelope = isRecord(body) && isRecord(body.error) ? body.error : null;
    const code = typeof envelope?.code === "string" ? envelope.code : null;
    const message =
      typeof envelope?.message === "string"
        ? envelope.message
        : `The API returned HTTP ${response.status}.`;
    throw new ApiError(message, response.status, code);
  }

  return body as T;
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export type IdempotencySlot = {
  current: { fingerprint: string; key: string } | null;
};

export function stableIdempotencyKey(
  slot: IdempotencySlot,
  fingerprint: string,
): string {
  if (slot.current?.fingerprint === fingerprint) return slot.current.key;
  const key = newIdempotencyKey();
  slot.current = { fingerprint, key };
  return key;
}

export function isUuid(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
    value,
  );
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "The request failed. Try again.";
}
