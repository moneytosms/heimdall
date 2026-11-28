import { isRecord } from "@/lib/api";

export function canApproveOperation(value: unknown, preview = false): boolean {
  if (preview || !isRecord(value)) return false;
  if (value.state !== "proposed") return false;
  if (typeof value.proposal_hash !== "string") return false;
  if (!/^[0-9a-f]{64}$/i.test(value.proposal_hash)) return false;
  if (value.snapshot === null || value.snapshot === undefined) return false;
  if (!Array.isArray(value.checks) || value.checks.length === 0) return false;

  return value.checks.every(
    (check) => isRecord(check) && check.passed === true,
  );
}

export function operationState(value: unknown): string {
  if (!isRecord(value) || typeof value.state !== "string") return "Unknown";
  return value.state;
}

export function operationId(value: unknown): string | null {
  if (!isRecord(value) || typeof value.operation_id !== "string") return null;
  return value.operation_id;
}
