// @vitest-environment jsdom

import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import {
  ExperimentDraftForm,
  InspectorQueryCard,
} from "@/components/experiment-workflows";
import { PreviewContext } from "@/components/preview-context";
import {
  AgentCreateForm,
  ReleaseCreateForm,
} from "@/components/registry-workflows";
import { OperationDetailPage } from "@/components/operation-page";
import { createFixtures } from "@/lib/create-fixtures";

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fixture preview create workflows", () => {
  it("renders contract examples while disabling every write and Inspector call", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    render(
      <PreviewContext.Provider value={true}>
        <AgentCreateForm />
        <ReleaseCreateForm agentId={createFixtures.agentDetail.id} />
        <ExperimentDraftForm />
        <InspectorQueryCard />
        <OperationDetailPage id={createFixtures.operationDetail.operation_id} />
      </PreviewContext.Provider>,
    );

    const writeButtons = [
      screen.getByRole("button", { name: "Register agent" }),
      screen.getByRole("button", { name: "Create release" }),
      screen.getByRole("button", { name: "Create draft" }),
      screen.getByRole("button", { name: "Ask Inspector" }),
    ];
    expect(
      writeButtons.every((button) => (button as HTMLButtonElement).disabled),
    ).toBe(true);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(
      screen.getByText("The proposal is ready for operator review."),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Review proposal" })
        .getAttribute("href"),
    ).toBe(
      `/operations/${createFixtures.operationDetail.operation_id}?preview=fixtures`,
    );
    expect(
      screen.queryByRole("button", { name: "Review and approve" }),
    ).toBeNull();

    for (const button of writeButtons) fireEvent.click(button);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
