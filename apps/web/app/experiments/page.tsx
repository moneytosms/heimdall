"use client";

import { Page, PageHeader } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { ExperimentDraftForm } from "@/components/experiment-workflows";
import { recordId } from "@/lib/records";

export default function ExperimentsPage() {
  return (
    <Page>
      <PageHeader
        eyebrow="EVIDENCE"
        title="Experiments"
        description="Create local drafts and read native state and evaluation records. Native analytics remain pending until the upstream reports them."
      />
      <ExperimentDraftForm />
      <ResourcePanel
        title="Experiment records"
        description="Current records returned by the operator API."
        path="/api/v1/experiments"
        hrefFor={(row) => {
          const id = recordId(row);
          return id ? `/experiments/${encodeURIComponent(id)}` : null;
        }}
      />
    </Page>
  );
}
