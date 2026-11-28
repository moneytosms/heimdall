// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { JobRunForm } from "@/components/job-workflow";
import { PreviewContext } from "@/components/preview-context";

describe("job launch acknowledgement", () => {
  beforeEach(() => {
    document.cookie = "heimdall_csrf=csrf-test; path=/";
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("requires a budget acknowledgement and sends hard execution ceilings", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          id: "11111111-1111-4111-8111-111111111111",
          status: "completed",
          progress: { completed: 0, attempted: 0, total: 0 },
          error: null,
        }),
        { status: 201, headers: { "content-type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(
      <PreviewContext.Provider value={false}>
        <JobRunForm experimentId="22222222-2222-4222-8222-222222222222" />
      </PreviewContext.Provider>,
    );

    const launch = screen.getByRole("button", { name: "Start offline job" });
    expect((launch as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Maximum cost (USD)"), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByLabelText("Maximum provider calls"), {
      target: { value: "10" },
    });
    fireEvent.click(
      screen.getByRole("checkbox", { name: /I authorize live model work/i }),
    );
    expect((launch as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(launch);

    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toMatchObject({
      mode: "offline",
      confirm_live: true,
      max_provider_calls: 10,
      max_cost_usd: 5,
    });
    expect(new Headers(init.headers).get("idempotency-key")).toBeTruthy();
    expect(new Headers(init.headers).get("x-csrf-token")).toBe("csrf-test");
  });
});
