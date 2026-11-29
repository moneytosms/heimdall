"use client";

import {
  ArrowUpRight,
  FileDiff,
  FlaskConical,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { usePreviewMode } from "@/components/preview-context";
import { ObjectFields, RawResponse } from "@/components/json-view";
import { Page, PageHeader, SectionCard, StateMessage } from "@/components/page";
import {
  ApiReadinessCard,
  ResourceCount,
  ResourcePanel,
} from "@/components/resources";
import { OperationReview } from "@/components/operation-workflow";
import { contractFixtures } from "@/lib/fixtures";

function FixtureHome() {
  const operation = { ...contractFixtures.operationResponse, snapshot: null };
  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="FIXTURE PREVIEW"
        title="Contract examples"
        description="Synthetic contract payloads for checking the interface. No live state, measured results or operational counts are shown."
      />
      <div className="dashboard-grid">
        <SectionCard
          title="Control release fixture"
          description="Shared immutable manifest example."
        >
          <ObjectFields value={contractFixtures.releaseControl} />
          <RawResponse value={contractFixtures.releaseControl} />
        </SectionCard>
        <SectionCard
          title="Treatment release fixture"
          description="Shared immutable manifest example."
        >
          <ObjectFields value={contractFixtures.releaseTreatment} />
          <RawResponse value={contractFixtures.releaseTreatment} />
        </SectionCard>
      </div>
      <div className="dashboard-grid">
        <OperationReview
          operation={operation}
          proposalFallback={contractFixtures.operationProposal}
          onChange={() => {}}
        />
        <SectionCard
          title="Queued job fixture"
          description="An example response only. It was not executed."
        >
          <ObjectFields value={contractFixtures.jobResponse} />
          <RawResponse value={contractFixtures.jobResponse} />
        </SectionCard>
      </div>
      <SectionCard
        title="Approval request fixture"
        description="The exact request shape uses a proposal hash and explicit confirmation."
      >
        <ObjectFields value={contractFixtures.approvalRequest} />
      </SectionCard>
    </div>
  );
}

export default function OverviewPage() {
  const preview = usePreviewMode();
  if (preview) return <FixtureHome />;

  return (
    <Page>
      <PageHeader
        eyebrow="CONTROL ROOM"
        title="Overview"
        description="Current agents, experiments and run records from the configured Heimdall API."
      />
      <div className="count-grid">
        <ResourceCount
          label="Agents returned"
          path="/api/v1/agents"
          href="/agents"
        />
        <ResourceCount
          label="Experiments returned"
          path="/api/v1/experiments"
          href="/experiments"
        />
        <ResourceCount
          label="Run records returned"
          path="/api/v1/runs"
          href="/runs"
        />
      </div>
      <div className="dashboard-grid">
        <ApiReadinessCard />
        <SectionCard
          title="Quick access"
          description="Read real state and prepare bounded operator actions."
        >
          <div className="quick-links">
            <Link className="quick-link" href="/agents">
              <span>Inspect agents and releases</span>
              <ArrowUpRight size={15} aria-hidden="true" />
            </Link>
            <Link className="quick-link" href="/experiments">
              <span>Review experiment evidence</span>
              <FlaskConical size={15} aria-hidden="true" />
            </Link>
            <Link className="quick-link" href="/agents">
              <span>Compare immutable releases</span>
              <FileDiff size={15} aria-hidden="true" />
            </Link>
            <Link className="quick-link" href="/governance">
              <span>Prepare a governed rollout</span>
              <ShieldCheck size={15} aria-hidden="true" />
            </Link>
          </div>
        </SectionCard>
      </div>
      <div className="dashboard-grid">
        <ResourcePanel
          title="Experiments"
          description="Latest records returned by the API."
          path="/api/v1/experiments"
          hrefFor={(row) => {
            const id = typeof row.id === "string" ? row.id : null;
            return id ? `/experiments/${encodeURIComponent(id)}` : null;
          }}
        />
        <ResourcePanel
          title="Recent runs"
          description="Run IDs and outcomes reported by the API."
          path="/api/v1/runs"
          hrefFor={(row) => {
            const id = typeof row.id === "string" ? row.id : null;
            return id ? `/runs/${encodeURIComponent(id)}` : null;
          }}
        />
      </div>
      <StateMessage kind="info" title="Observed data only">
        Counts reflect the latest API responses. Metrics, spend and run outcomes
        appear only when returned by the backend.
      </StateMessage>
    </Page>
  );
}
