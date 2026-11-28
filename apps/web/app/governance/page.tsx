"use client";

import { useState, type FormEvent } from "react";
import { Page, PageHeader, SectionCard, StateMessage } from "@/components/page";
import { OperationProposalForm } from "@/components/operation-workflow";
import { ResourcePanel } from "@/components/resources";
import { ObjectFields } from "@/components/json-view";
import { errorMessage, isUuid, requestJson } from "@/lib/api";
import { usePreviewMode } from "@/components/preview-context";

function PolicyLookup() {
  const preview = usePreviewMode();
  const [environmentId, setEnvironmentId] = useState("");
  const [policy, setPolicy] = useState<unknown>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadPolicy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || !isUuid(environmentId)) return;
    setBusy(true);
    setError(null);
    setPolicy(undefined);
    try {
      setPolicy(
        await requestJson<unknown>(
          `/api/v1/environments/${encodeURIComponent(environmentId)}/policy`,
        ),
      );
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard
      title="Read policy"
      description="Policy changes are not available in this P0 interface."
    >
      {preview && (
        <StateMessage kind="info" title="Fixture preview is read-only">
          No policy fixture is defined.
        </StateMessage>
      )}
      <form className="lookup-row" onSubmit={loadPolicy}>
        <label className="field-label" htmlFor="policy-environment-id">
          Environment ID
          <input
            id="policy-environment-id"
            className="text-input"
            value={environmentId}
            onChange={(event) => setEnvironmentId(event.target.value.trim())}
            placeholder="UUID from the API"
            required
            pattern="[0-9a-fA-F-]{36}"
          />
        </label>
        <button
          className="button button-secondary"
          type="submit"
          disabled={preview || busy || !isUuid(environmentId)}
        >
          {busy ? "Loading…" : "Read policy"}
        </button>
      </form>
      {error && (
        <div className="panel-content">
          <StateMessage kind="error" title="Could not load policy">
            {error}
          </StateMessage>
        </div>
      )}
      {policy !== undefined && (
        <div className="panel-content">
          <ObjectFields value={policy} />
        </div>
      )}
    </SectionCard>
  );
}

export default function GovernancePage() {
  return (
    <Page>
      <PageHeader
        eyebrow="CHANGE CONTROL"
        title="Governance"
        description="Read policy and audit evidence. Every rollout proposal needs its own exact, human-approved operation."
      />
      <OperationProposalForm />
      <div className="dashboard-grid">
        <PolicyLookup />
        <ResourcePanel
          title="Audit timeline"
          description="Recorded operator actions and outcomes returned by the API."
          path="/api/v1/audit"
          emptyTitle="No audit records returned"
          emptyDescription="The API returned no audit entries."
        />
      </div>
    </Page>
  );
}
