"use client";

import { useParams } from "next/navigation";
import { Page, PageHeader, StateMessage } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { JobRunForm } from "@/components/job-workflow";
import { isUuid } from "@/lib/api";

export default function ExperimentRoute() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  if (!isUuid(id))
    return (
      <StateMessage kind="error" title="Invalid experiment ID">
        Experiment IDs use the UUID format.
      </StateMessage>
    );

  const experimentPath = `/api/v1/experiments/${encodeURIComponent(id)}`;
  return (
    <Page>
      <PageHeader
        eyebrow="EXPERIMENT"
        title="Experiment detail"
        description={`Experiment ID · ${id}. Evidence and native status come from the API response.`}
      />
      <ResourcePanel
        title="Experiment and upstream state"
        description="Observed experiment configuration and status."
        path={experimentPath}
      />
      <ResourcePanel
        title="Measured results"
        description="Backend results only. Pending native analytics are not replaced with local estimates."
        path={`${experimentPath}/results`}
        emptyTitle="No result report returned"
        emptyDescription="This experiment has no result report yet."
      />
      <JobRunForm experimentId={id} />
    </Page>
  );
}
