import { describe, expect, it } from "vitest";
import { canApproveOperation } from "@/lib/operations";
import { jobProgress, shouldPollJob } from "@/lib/jobs";

const validProposal = {
  state: "proposed",
  proposal_hash: "a".repeat(64),
  snapshot: { revision: 4 },
  checks: [{ rule: "max_initial_rollout", passed: true }],
};

describe("canApproveOperation", () => {
  it("allows only a proposed operation with a snapshot and passing checks", () => {
    expect(canApproveOperation(validProposal)).toBe(true);
  });

  it("blocks fixture preview actions", () => {
    expect(canApproveOperation(validProposal, true)).toBe(false);
  });

  it("blocks blocked, failed, stale, and incomplete proposals", () => {
    expect(canApproveOperation({ ...validProposal, state: "blocked" })).toBe(
      false,
    );
    expect(
      canApproveOperation({
        ...validProposal,
        checks: [{ rule: "fresh_snapshot", passed: false }],
      }),
    ).toBe(false);
    expect(canApproveOperation({ ...validProposal, snapshot: null })).toBe(
      false,
    );
    expect(
      canApproveOperation({ ...validProposal, proposal_hash: "short" }),
    ).toBe(false);
  });
});

describe("job progress", () => {
  it("uses returned progress and polls queued or running jobs", () => {
    expect(jobProgress({ progress: { completed: 3, total: 10 } })).toBe(30);
    expect(shouldPollJob({ status: "queued" })).toBe(true);
    expect(shouldPollJob({ status: "running" })).toBe(true);
    expect(shouldPollJob({ status: "completed" })).toBe(false);
  });

  it("does not invent progress when counts are unavailable", () => {
    expect(jobProgress({ progress: { completed: 0, total: 0 } })).toBeNull();
  });
});
