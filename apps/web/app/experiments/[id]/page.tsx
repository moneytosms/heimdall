"use client";

import { useParams } from "next/navigation";
import { Page, PageHeader, StateMessage } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { JobRunForm } from "@/components/job-workflow";
import { ExperimentResultsLookup } from "@/components/experiment-workflows";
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
      <JobRunForm experimentId={id} />
      <ExperimentResultsLookup experimentId={id} />
    </Page>
  );
}
