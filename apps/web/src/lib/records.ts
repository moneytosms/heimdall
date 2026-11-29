import { isRecord } from "@/lib/api";

export function listItems(value: unknown): unknown[] | null {
  if (Array.isArray(value)) return value;
  if (!isRecord(value) || !Array.isArray(value.items)) return null;
  return value.items;
}

export function displayValue(value: unknown): string {
  if (value === null) return "null";
  if (value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

export function labelForKey(value: string): string {
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function recordId(value: unknown): string | null {
  if (!isRecord(value)) return null;
  for (const key of ["id", "agent_id", "experiment_id", "run_id"]) {
    const candidate = value[key];
    if (typeof candidate === "string" && candidate.length > 0) return candidate;
  }
  return null;
}

const sensitiveKey = /(token|secret|password|api.?key|authorization)/i;

export function redactedJson(value: unknown): string {
  return JSON.stringify(
    value,
    (key, child: unknown) =>
      key && sensitiveKey.test(key) ? "[redacted]" : child,
    2,
  );
}
