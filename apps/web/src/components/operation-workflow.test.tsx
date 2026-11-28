// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { OperationReview } from "@/components/operation-workflow";
import { PreviewContext } from "@/components/preview-context";

const operation = {
  operation_id: "22222222-2222-4222-8222-222222222222",
  state: "proposed",
  proposal_hash: "a".repeat(64),
  expected_revision: 4,
  policy_revision: 2,
  snapshot: { revision: 4, fingerprint: "observed" },
  checks: [
    { rule: "max_initial_rollout", passed: true, message: "10% <= 10%" },
  ],
  proposal: {
    kind: "rollout",
    candidate_release_id: "11111111-1111-4111-8111-111111111111",
    percentage: 10,
  },
};

describe("operation approval interaction", () => {
  beforeEach(() => {
    document.cookie = "heimdall_csrf=csrf-test; path=/";
    HTMLDialogElement.prototype.showModal = function showModal() {
      this.open = true;
    };
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("requires review and the matching hash, then posts exact approval and reads back state", async () => {
    const approved = {
      ...operation,
      state: "approved",
      approved_by: "operator",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(approved), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(approved), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const onChange = vi.fn();

    render(
      <PreviewContext.Provider value={false}>
        <OperationReview operation={operation} onChange={onChange} />
      </PreviewContext.Provider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Review and approve" }));
    expect(
      screen.getByRole("dialog", { name: "Review exact operation" }),
    ).toBeTruthy();
    const approveButton = screen.getByRole("button", {
      name: "Approve this operation",
    }) as HTMLButtonElement;
    expect(approveButton.disabled).toBe(true);

    fireEvent.click(
      screen.getByRole("checkbox", { name: /reviewed this exact mutation/i }),
    );
    fireEvent.change(
      screen.getByLabelText("Type the last 8 characters of the proposal hash"),
      { target: { value: "aaaaaaaa" } },
    );
    expect(approveButton.disabled).toBe(false);
    fireEvent.click(approveButton);

    await waitFor(() => expect(onChange).toHaveBeenCalledWith(approved));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(
      "/api/v1/operations/22222222-2222-4222-8222-222222222222/approve",
    );
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      proposal_hash: operation.proposal_hash,
      confirm: true,
    });
    expect(new Headers(init.headers).get("x-csrf-token")).toBe("csrf-test");
    expect(new Headers(init.headers).get("idempotency-key")).toBeTruthy();
  });
});
