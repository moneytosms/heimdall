"use client";

import { useParams } from "next/navigation";
import { Page, PageHeader, StateMessage } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { ReleaseDiffForm } from "@/components/release-diff";
import { isUuid } from "@/lib/api";
import { createFixtures } from "@/lib/create-fixtures";

export default function ReleaseRoute() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  if (!isUuid(id))
    return (
      <StateMessage kind="error" title="Invalid release ID">
        Release IDs use the UUID format.
      </StateMessage>
    );
  return (
    <Page>
      <PageHeader
        eyebrow="IMMUTABLE RELEASE"
        title="Release detail"
        description={`Release ID · ${id}. The manifest and digest are read from the API.`}
      />
      <ResourcePanel
        title="Release manifest and digest"
        description="Published release content is immutable."
        path={`/api/v1/releases/${encodeURIComponent(id)}`}
        fixture={
          id === createFixtures.releaseResponse.id
            ? createFixtures.releaseResponse
            : undefined
        }
      />
      <ReleaseDiffForm />
    </Page>
  );
}
