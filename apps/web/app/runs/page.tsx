"use client";

import { ResourcePage } from "@/components/resources";
import { recordId } from "@/lib/records";

export default function RunsPage() {
  return (
    <ResourcePage
      eyebrow="EXECUTION"
      title="Runs"
      description="Sanitized run records with release, assignment and evaluation provenance from the operator API."
      path="/api/v1/runs"
      hrefFor={(row) => {
        const id = recordId(row);
        return id ? `/runs/${encodeURIComponent(id)}` : null;
      }}
    />
  );
}
