"use client";

import { ArrowLeftRight } from "lucide-react";
import { useState, type FormEvent } from "react";
import { usePreviewMode } from "@/components/preview-context";
import { PageHeader, SectionCard, StateMessage } from "@/components/page";
import { ResourcePanel } from "@/components/resources";
import { ReleaseCreateForm } from "@/components/registry-workflows";
import { errorMessage, isRecord, isUuid, requestJson } from "@/lib/api";
import { JsonValue } from "@/components/json-view";
import { createFixtures } from "@/lib/create-fixtures";

type ReleaseChange = { path?: string; before?: unknown; after?: unknown };

export function ReleaseDiffForm() {
  const preview = usePreviewMode();
  const [candidateId, setCandidateId] = useState("");
  const [baselineId, setBaselineId] = useState("");
  const [data, setData] = useState<unknown>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function compare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || !isUuid(candidateId) || !isUuid(baselineId)) return;
    setBusy(true);
    setError(null);
    setData(undefined);
    try {
      const query = new URLSearchParams({ against: baselineId });
      const result = await requestJson<unknown>(
        `/api/v1/releases/${encodeURIComponent(candidateId)}/diff?${query}`,
      );
      setData(result);
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const changes =
    isRecord(data) && Array.isArray(data.changes)
      ? (data.changes.filter(isRecord) as ReleaseChange[])
      : null;

  return (
    <SectionCard
      title="Compare releases"
      description="Field-level differences returned by the immutable release API."
    >
      {preview && (
        <StateMessage kind="info" title="Fixture preview is read-only">
          No diff fixture is defined, so this form is disabled.
        </StateMessage>
      )}
      <form className="diff-form" onSubmit={compare}>
        <label className="field-label" htmlFor="diff-candidate">
          Candidate release ID
          <input
            id="diff-candidate"
            className="text-input"
            value={candidateId}
            onChange={(event) => setCandidateId(event.target.value.trim())}
            placeholder="UUID"
            required
            pattern="[0-9a-fA-F-]{36}"
          />
        </label>
        <label className="field-label" htmlFor="diff-baseline">
          Compare against
          <input
            id="diff-baseline"
            className="text-input"
            value={baselineId}
            onChange={(event) => setBaselineId(event.target.value.trim())}
            placeholder="Baseline UUID"
            required
            pattern="[0-9a-fA-F-]{36}"
          />
        </label>
        <button
          className="button button-secondary"
          type="submit"
          disabled={
            preview || busy || !isUuid(candidateId) || !isUuid(baselineId)
          }
        >
          <ArrowLeftRight size={15} aria-hidden="true" />{" "}
          {busy ? "Comparing…" : "Compare"}
        </button>
      </form>
      {error && (
        <div className="panel-content">
          <StateMessage kind="error" title="Release comparison failed">
            {error}
          </StateMessage>
        </div>
      )}
      {data !== undefined &&
        (changes ? (
          changes.length === 0 ? (
            <div className="panel-content">
              <StateMessage kind="empty" title="No field changes returned">
                The API found no differences between these releases.
              </StateMessage>
            </div>
          ) : (
            <div className="diff-results">
              <table className="diff-table">
                <thead>
                  <tr>
                    <th scope="col">Field path</th>
                    <th scope="col">Before</th>
                    <th scope="col">After</th>
                  </tr>
                </thead>
                <tbody>
                  {changes.map((change, index) => (
                    <tr key={`${change.path ?? "field"}-${index}`}>
                      <td>
                        <code>{change.path ?? "Unlabeled field"}</code>
                      </td>
                      <td className="diff-before">
                        <JsonValue value={change.before} />
                      </td>
                      <td className="diff-after">
                        <JsonValue value={change.after} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : (
          <div className="panel-content">
            <StateMessage kind="info" title="Structured response returned">
              The response did not include a `changes` array.
            </StateMessage>
          </div>
        ))}
    </SectionCard>
  );
}

export function AgentDetailPage({ id }: { id: string }) {
  if (!isUuid(id)) {
    return (
      <StateMessage kind="error" title="Invalid agent ID">
        Agent IDs use the UUID format.
      </StateMessage>
    );
  }
  const isFixtureAgent = id === createFixtures.agentDetail.id;
  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="AGENT REGISTRY"
        title="Agent details"
        description="Immutable release history and observed environment assignments."
      />
      <ResourcePanel
        title="Agent record"
        description={`Agent ID · ${id}`}
        path={`/api/v1/agents/${encodeURIComponent(id)}`}
        fixture={isFixtureAgent ? createFixtures.agentDetail : undefined}
      />
      <ResourcePanel
        title="Release history"
        description="Server-generated identifiers and digests for immutable releases."
        path={`/api/v1/agents/${encodeURIComponent(id)}/releases`}
        fixture={isFixtureAgent ? createFixtures.releaseList : undefined}
        hrefFor={(row) => {
          const releaseId = typeof row.id === "string" ? row.id : null;
          return releaseId && isUuid(releaseId)
            ? `/releases/${encodeURIComponent(releaseId)}`
            : null;
        }}
      />
      <ResourcePanel
        title="Environments"
        description="Observed and desired assignment state returned by the API."
        path={`/api/v1/agents/${encodeURIComponent(id)}/environments`}
        fixture={isFixtureAgent ? createFixtures.environmentList : undefined}
      />
      <ReleaseCreateForm agentId={id} />
      <ReleaseDiffForm />
    </div>
  );
}
