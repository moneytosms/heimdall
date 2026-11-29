import { isRecord } from "@/lib/api";

export type JobResponse = {
  id?: string;
  status?: string;
  progress?: { attempted?: number; completed?: number; total?: number };
  error?: unknown;
  [key: string]: unknown;
};

export function isJobResponse(value: unknown): value is JobResponse {
  return isRecord(value) && typeof value.id === "string";
}

export function jobProgress(value: JobResponse): number | null {
  const completed = value.progress?.completed;
  const total = value.progress?.total;
  if (
    typeof completed !== "number" ||
    typeof total !== "number" ||
    total <= 0
  ) {
    return null;
  }
  return Math.max(0, Math.min(100, (completed / total) * 100));
}

export function shouldPollJob(value: JobResponse): boolean {
  return value.status === "queued" || value.status === "running";
}
