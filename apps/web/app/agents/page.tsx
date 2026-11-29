"use client";

import { PageHeader } from "@/components/page";
import { AgentCreateForm } from "@/components/registry-workflows";
import { ResourcePanel } from "@/components/resources";
import { createFixtures } from "@/lib/create-fixtures";
import { recordId } from "@/lib/records";

export default function AgentsPage() {
  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="REGISTRY"
        title="Agents"
        description="Register agents and inspect operator-visible identifiers from the live API."
      />
      <AgentCreateForm />
      <ResourcePanel
        title="Registered agents"
        description="Agent records returned by the operator API."
        path="/api/v1/agents"
        fixture={createFixtures.agentList}
        hrefFor={(row) => {
          const id = recordId(row);
          return id ? `/agents/${encodeURIComponent(id)}` : null;
        }}
      />
    </div>
  );
}
