"use client";

import { useParams } from "next/navigation";
import { OperationReview } from "@/components/operation-workflow";
import { Page, PageHeader, StateMessage } from "@/components/page";
import { usePreviewMode } from "@/components/preview-context";
import { useResource } from "@/components/resources";
import { createFixtures } from "@/lib/create-fixtures";
import { isRecord, isUuid } from "@/lib/api";
import { useState } from "react";

export function OperationDetailPage({ id }: { id: string }) {
  const preview = usePreviewMode();
  const fixture =
    preview && id === createFixtures.operationDetail.operation_id
      ? createFixtures.operationDetail
      : undefined;
  const resource = useResource(
    `/api/v1/operations/${encodeURIComponent(id)}`,
    fixture,
  );
  const [updatedOperation, setUpdatedOperation] = useState<unknown>(undefined);

  if (!isUuid(id))
    return (
      <StateMessage kind="error" title="Invalid operation ID">
        Operation IDs use the UUID format.
      </StateMessage>
    );

  return (
    <Page>
      <PageHeader
        eyebrow="GOVERNANCE REVIEW"
        title="Operation review"
        description="Inspect the server snapshot and policy checks. Approval or rejection is a separate explicit operator action."
      />
      {resource.status === "loading" && (
        <StateMessage kind="loading" title="Loading operation">
          Reading the current operation and checks from the operator API.
        </StateMessage>
      )}
      {resource.status === "error" && (
        <StateMessage
          kind="error"
          title="Could not load operation"
          action={
            <button
              className="button button-secondary button-small"
              onClick={resource.retry}
              type="button"
            >
              Retry
            </button>
          }
        >
          {resource.error instanceof Error
            ? resource.error.message
            : "The operation request failed."}
        </StateMessage>
      )}
      {resource.status === "ready" && resource.data === undefined && (
        <StateMessage kind="empty" title="No fixture for this operation">
          Fixture preview does not invent operation records.
        </StateMessage>
      )}
      {resource.status === "ready" && isRecord(resource.data) && (
        <OperationReview
          operation={updatedOperation ?? resource.data}
          onChange={setUpdatedOperation}
        />
      )}
    </Page>
  );
}

export default function OperationRoute() {
  const params = useParams<{ id: string }>();
  return <OperationDetailPage key={params.id} id={params.id} />;
}
