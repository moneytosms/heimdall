"use client";

import { ResourcePage } from "@/components/resources";
import { recordId } from "@/lib/records";

export default function AgentsPage() {
  return (
    <ResourcePage
      eyebrow="REGISTRY"
      title="Agents"
      description="Registered agents and their operator-visible identifiers from the live API."
      path="/api/v1/agents"
      hrefFor={(row) => {
        const id = recordId(row);
        return id ? `/agents/${encodeURIComponent(id)}` : null;
      }}
    />
  );
}
