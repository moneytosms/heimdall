"use client";

import { ResourcePage } from "@/components/resources";
import { recordId } from "@/lib/records";

export default function ExperimentsPage() {
  return (
    <ResourcePage
      eyebrow="EVIDENCE"
      title="Experiments"
      description="Native experiment state and local evaluation records. Native analytics remain pending until the upstream reports them."
      path="/api/v1/experiments"
      hrefFor={(row) => {
        const id = recordId(row);
        return id ? `/experiments/${encodeURIComponent(id)}` : null;
      }}
    />
  );
}
