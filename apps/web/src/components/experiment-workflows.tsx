"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { CreateResult } from "@/components/create-result";
import { usePreviewMode } from "@/components/preview-context";
import { JsonValue, RawResponse } from "@/components/json-view";
import { Page, PageHeader, SectionCard, StateMessage } from "@/components/page";
import { createFixtures } from "@/lib/create-fixtures";
import {
  errorMessage,
  isRecord,
  isUuid,
  requestJson,
  stableIdempotencyKey,
  type IdempotencySlot,
} from "@/lib/api";

const exampleExperiment = createFixtures.experimentRequest;

function guardrailObject(text: string): {
  value: Record<string, unknown> | null;
  error: string | null;
} {
  try {
    const value: unknown = JSON.parse(text);
    return isRecord(value)
      ? { value, error: null }
      : { value: null, error: "Guardrails must be a JSON object." };
  } catch {
    return { value: null, error: "Enter valid JSON for guardrails." };
  }
}

export function ExperimentDraftForm() {
  const preview = usePreviewMode();
  const [agentId, setAgentId] = useState(
    preview ? exampleExperiment.agent_id : "",
  );
  const [environmentId, setEnvironmentId] = useState(
    preview ? exampleExperiment.environment_id : "",
  );
  const [controlReleaseId, setControlReleaseId] = useState(
    preview ? exampleExperiment.control_release_id : "",
  );
  const [treatmentReleaseId, setTreatmentReleaseId] = useState(
    preview ? exampleExperiment.treatment_release_id : "",
  );
  const [datasetId, setDatasetId] = useState(
    preview ? exampleExperiment.dataset_id : "",
  );
  const [hypothesis, setHypothesis] = useState(
    preview ? exampleExperiment.hypothesis : "",
  );
  const [direction, setDirection] = useState<"increase" | "decrease" | "">(
    preview
      ? exampleExperiment.expected_direction === "decrease"
        ? "decrease"
        : "increase"
      : "",
  );
  const [sampleSize, setSampleSize] = useState(
    preview ? String(exampleExperiment.planned_sample_size) : "",
  );
  const [primaryMetric, setPrimaryMetric] = useState(
    preview ? exampleExperiment.primary_metric : "",
  );
  const [guardrails, setGuardrails] = useState(
    JSON.stringify(exampleExperiment.guardrails, null, 2),
  );
  const [result, setResult] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const createKey = useRef<IdempotencySlot["current"]>(null);
  const parsedGuardrails = guardrailObject(guardrails);
  const idsValid = [
    agentId,
    environmentId,
    controlReleaseId,
    treatmentReleaseId,
    datasetId,
  ].every(isUuid);
  const sampleSizeValid =
    Number.isInteger(Number(sampleSize)) && Number(sampleSize) > 0;
  const canCreate =
    idsValid &&
    controlReleaseId !== treatmentReleaseId &&
    hypothesis.trim().length > 0 &&
    direction !== "" &&
    sampleSizeValid &&
    primaryMetric.trim().length > 0 &&
    parsedGuardrails.value !== null;

  async function createDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || busy || !canCreate || !parsedGuardrails.value) return;
    const request = {
      agent_id: agentId,
      environment_id: environmentId,
      control_release_id: controlReleaseId,
      treatment_release_id: treatmentReleaseId,
      dataset_id: datasetId,
      hypothesis: hypothesis.trim(),
      expected_direction: direction,
      planned_sample_size: Number(sampleSize),
      primary_metric: primaryMetric.trim(),
      guardrails: parsedGuardrails.value,
    };
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const created = await requestJson<unknown>("/api/v1/experiments", {
        method: "POST",
        headers: {
          "Idempotency-Key": stableIdempotencyKey(
            createKey,
            JSON.stringify(request),
          ),
        },
        body: JSON.stringify(request),
      });
      setResult(created);
      createKey.current = null;
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SectionCard
        title="Create experiment draft"
        description="This creates a local draft record only. It does not create or start a Flagsmith experiment."
      >
        {preview && (
          <StateMessage kind="info" title="Fixture preview is read-only">
            Values and response below come from shared fixtures. Nothing was
            created and no provider was called.
          </StateMessage>
        )}
        {error && (
          <div className="panel-content">
            <StateMessage kind="error" title="Draft was not created">
              {error}
            </StateMessage>
          </div>
        )}
        <form
          className="job-form"
          onSubmit={createDraft}
          onChange={() => {
            setResult(null);
            setError(null);
          }}
        >
          <div className="field-grid">
            <label className="field-label" htmlFor="experiment-agent">
              Agent ID
              <input
                id="experiment-agent"
                className="text-input"
                value={agentId}
                onChange={(event) => setAgentId(event.target.value.trim())}
                placeholder="UUID from Agents"
                required
              />
            </label>
            <label className="field-label" htmlFor="experiment-environment">
              Environment ID
              <input
                id="experiment-environment"
                className="text-input"
                value={environmentId}
                onChange={(event) =>
                  setEnvironmentId(event.target.value.trim())
                }
                placeholder="UUID from the agent record"
                required
              />
            </label>
          </div>
          <div className="field-grid">
            <label className="field-label" htmlFor="experiment-control-release">
              Control release ID
              <input
                id="experiment-control-release"
                className="text-input"
                value={controlReleaseId}
                onChange={(event) =>
                  setControlReleaseId(event.target.value.trim())
                }
                required
              />
            </label>
            <label
              className="field-label"
              htmlFor="experiment-treatment-release"
            >
              Treatment release ID
              <input
                id="experiment-treatment-release"
                className="text-input"
                value={treatmentReleaseId}
                onChange={(event) =>
                  setTreatmentReleaseId(event.target.value.trim())
                }
                required
              />
            </label>
          </div>
          <div className="field-grid">
            <label className="field-label" htmlFor="experiment-dataset">
              Dataset ID
              <input
                id="experiment-dataset"
                className="text-input"
                value={datasetId}
                onChange={(event) => setDatasetId(event.target.value.trim())}
                required
              />
            </label>
            <label className="field-label" htmlFor="experiment-sample-size">
              Planned sample size
              <input
                id="experiment-sample-size"
                className="text-input"
                type="number"
                min="1"
                step="1"
                value={sampleSize}
                onChange={(event) => setSampleSize(event.target.value)}
                required
              />
            </label>
          </div>
          {controlReleaseId &&
            treatmentReleaseId &&
            controlReleaseId === treatmentReleaseId && (
              <StateMessage kind="error" title="Use two distinct releases">
                Control and treatment must refer to different immutable
                releases.
              </StateMessage>
            )}
          {(!idsValid || !sampleSizeValid) && (
            <div className="form-hint">
              All five identifiers must be UUIDs and planned sample size must be
              a positive integer.
            </div>
          )}
          <label className="field-label" htmlFor="experiment-hypothesis">
            Hypothesis
            <textarea
              id="experiment-hypothesis"
              className="text-area"
              value={hypothesis}
              onChange={(event) => setHypothesis(event.target.value)}
              rows={3}
              required
            />
          </label>
          <div className="field-grid">
            <label className="field-label" htmlFor="experiment-direction">
              Expected direction
              <select
                id="experiment-direction"
                className="select-input"
                value={direction}
                onChange={(event) =>
                  setDirection(
                    event.target.value as "increase" | "decrease" | "",
                  )
                }
                required
              >
                <option value="">Choose expected direction</option>
                <option value="increase">Increase</option>
                <option value="decrease">Decrease</option>
              </select>
            </label>
            <label className="field-label" htmlFor="experiment-primary-metric">
              Primary metric
              <input
                id="experiment-primary-metric"
                className="text-input"
                value={primaryMetric}
                onChange={(event) => setPrimaryMetric(event.target.value)}
                required
              />
            </label>
          </div>
          <label className="field-label" htmlFor="experiment-guardrails">
            Guardrails · JSON object
            <textarea
              id="experiment-guardrails"
              className="text-area code-editor"
              value={guardrails}
              onChange={(event) => setGuardrails(event.target.value)}
              rows={4}
              spellCheck={false}
              required
            />
          </label>
          {parsedGuardrails.error && (
            <StateMessage kind="error" title="Guardrails are invalid">
              {parsedGuardrails.error}
            </StateMessage>
          )}
          <div className="form-footer">
            <span className="quiet-copy">
              Direction is explicit; Heimdall does not infer a desired outcome.
            </span>
            <button
              className="button button-primary"
              type="submit"
              disabled={preview || busy || !canCreate || result !== null}
            >
              {busy ? "Creating draft…" : "Create draft"}
            </button>
          </div>
        </form>
      </SectionCard>
      {preview ? (
        <CreateResult
          title="Experiment response fixture"
          value={createFixtures.experimentResponse}
          preview
          hrefFor={(id) =>
            `/experiments/${encodeURIComponent(id)}?preview=fixtures`
          }
        />
      ) : result !== null ? (
        <CreateResult
          title="Created experiment draft"
          value={result}
          hrefFor={(id) => `/experiments/${encodeURIComponent(id)}`}
        />
      ) : null}
    </>
  );
}

export function ExperimentResultsLookup({
  experimentId,
}: {
  experimentId: string;
}) {
  const preview = usePreviewMode();
  const [jobId, setJobId] = useState("");
  const [report, setReport] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadReport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || busy || !isUuid(jobId)) return;
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      const query = new URLSearchParams({ job_id: jobId });
      setReport(
        await requestJson<unknown>(
          `/api/v1/experiments/${encodeURIComponent(experimentId)}/results?${query}`,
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
      title="Load job-scoped results"
      description="Every report belongs to one job; Heimdall does not aggregate results across jobs."
    >
      {preview && (
        <StateMessage kind="info" title="Fixture preview is read-only">
          Entering a job ID cannot query the API from fixture preview.
        </StateMessage>
      )}
      <form className="lookup-row" onSubmit={loadReport}>
        <label className="field-label" htmlFor="results-job-id">
          Job ID
          <input
            id="results-job-id"
            className="text-input"
            value={jobId}
            onChange={(event) => {
              setJobId(event.target.value.trim());
              setReport(null);
              setError(null);
            }}
            placeholder="UUID returned by a benchmark job"
            pattern="[0-9a-fA-F-]{36}"
            required
          />
        </label>
        <button
          className="button button-secondary"
          type="submit"
          disabled={preview || busy || !isUuid(jobId)}
        >
          {busy ? "Loading…" : "Load results"}
        </button>
      </form>
      {error && (
        <div className="panel-content">
          <StateMessage kind="error" title="Could not load results">
            {error}
          </StateMessage>
        </div>
      )}
      {report !== null && (
        <div className="panel-content">
          <RawResponse value={report} />
        </div>
      )}
    </SectionCard>
  );
}

export function InspectorQueryCard() {
  const preview = usePreviewMode();
  const fixture = createFixtures.inspectorRequest;
  const [agentId, setAgentId] = useState(preview ? fixture.agent_id : "");
  const [environmentId, setEnvironmentId] = useState(
    preview ? fixture.environment_id : "",
  );
  const [query, setQuery] = useState(preview ? fixture.query : "");
  const [response, setResponse] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function askInspector(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      preview ||
      busy ||
      !isUuid(agentId) ||
      !isUuid(environmentId) ||
      !query.trim()
    )
      return;
    setBusy(true);
    setError(null);
    setResponse(null);
    try {
      setResponse(
        await requestJson<unknown>("/api/v1/inspector/query", {
          method: "POST",
          body: JSON.stringify({
            agent_id: agentId,
            environment_id: environmentId,
            query: query.trim(),
          }),
        }),
      );
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const displayResponse = preview ? createFixtures.inspectorResponse : response;
  const displayAnswer = isRecord(displayResponse)
    ? displayResponse.answer
    : null;
  const displayEvidence =
    isRecord(displayResponse) && Array.isArray(displayResponse.evidence)
      ? displayResponse.evidence.filter(
          (item): item is string => typeof item === "string",
        )
      : [];
  const displayUncertainties =
    isRecord(displayResponse) && Array.isArray(displayResponse.uncertainties)
      ? displayResponse.uncertainties.filter(
          (item): item is string => typeof item === "string",
        )
      : [];
  const displayPendingOperation =
    isRecord(displayResponse) &&
    typeof displayResponse.pending_operation_id === "string"
      ? displayResponse.pending_operation_id
      : null;

  return (
    <>
      <SectionCard
        title="Ask Release Inspector"
        description="Ask about observed state or request a bounded proposal. Inspector cannot approve or apply an operation."
      >
        {preview && (
          <StateMessage kind="info" title="Fixture preview is read-only">
            This query and response are shared examples. No Inspector or
            provider request was sent.
          </StateMessage>
        )}
        {error && (
          <div className="panel-content">
            <StateMessage kind="error" title="Inspector request failed">
              {error}
            </StateMessage>
          </div>
        )}
        <form className="job-form" onSubmit={askInspector}>
          <div className="field-grid">
            <label className="field-label" htmlFor="inspector-agent">
              Agent ID
              <input
                id="inspector-agent"
                className="text-input"
                value={agentId}
                onChange={(event) => setAgentId(event.target.value.trim())}
                placeholder="UUID"
                required
              />
            </label>
            <label className="field-label" htmlFor="inspector-environment">
              Environment ID
              <input
                id="inspector-environment"
                className="text-input"
                value={environmentId}
                onChange={(event) =>
                  setEnvironmentId(event.target.value.trim())
                }
                placeholder="UUID"
                required
              />
            </label>
          </div>
          <label className="field-label" htmlFor="inspector-query">
            Request
            <textarea
              id="inspector-query"
              className="text-area"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              rows={4}
              required
            />
          </label>
          <div className="form-footer">
            <span className="quiet-copy">
              Evidence and pending operations come from dispatcher results.
            </span>
            <button
              className="button button-primary"
              type="submit"
              disabled={
                preview ||
                busy ||
                !isUuid(agentId) ||
                !isUuid(environmentId) ||
                !query.trim()
              }
            >
              {busy ? "Checking…" : "Ask Inspector"}
            </button>
          </div>
        </form>
      </SectionCard>
      {displayResponse !== null && displayResponse !== undefined && (
        <SectionCard
          title={preview ? "Inspector response fixture" : "Inspector response"}
          description={
            preview
              ? "Synthetic contract example. It was not generated by an Inspector request."
              : "Answer, evidence and uncertainties returned by the API."
          }
        >
          {typeof displayAnswer === "string" ? (
            <div className="inspector-answer">
              <p>{displayAnswer}</p>
              {displayEvidence.length > 0 && (
                <div>
                  <h3>Evidence references</h3>
                  <ul>
                    {displayEvidence.map((item, index) => (
                      <li key={`${item}-${index}`}>
                        <code>{item}</code>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {displayUncertainties.length > 0 && (
                <div>
                  <h3>Uncertainties</h3>
                  <ul>
                    {displayUncertainties.map((item, index) => (
                      <li key={`${item}-${index}`}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <StateMessage kind="info" title="No answer returned">
              The API response did not include an answer field.
            </StateMessage>
          )}
          {displayPendingOperation && (
            <div className="panel-content">
              {isUuid(displayPendingOperation) ? (
                <StateMessage
                  kind="info"
                  title="Proposal awaiting operator review"
                >
                  Inspector prepared a proposal. Review the current snapshot and
                  checks in Governance before deciding.
                  <div className="operation-link">
                    <code>{displayPendingOperation}</code>
                    <Link
                      className="button button-secondary button-small"
                      href={`/operations/${encodeURIComponent(displayPendingOperation)}${preview ? "?preview=fixtures" : ""}`}
                    >
                      Review proposal
                    </Link>
                  </div>
                </StateMessage>
              ) : (
                <StateMessage kind="info" title="Proposal reference returned">
                  <code>{displayPendingOperation}</code>
                </StateMessage>
              )}
            </div>
          )}
          {!displayPendingOperation && (
            <div className="panel-content">
              <StateMessage kind="empty" title="No proposal prepared">
                The Inspector response did not include a pending operation.
              </StateMessage>
            </div>
          )}
          {response !== null && !preview && (
            <div className="panel-content">
              <div className="eyebrow">RAW RESPONSE</div>
              <JsonValue value={response} />
            </div>
          )}
        </SectionCard>
      )}
    </>
  );
}

export default function InspectorPage() {
  return (
    <Page>
      <PageHeader
        eyebrow="RELEASE INSPECTOR"
        title="Inspector"
        description="Ask bounded questions about registered agents and prepare proposals for separate operator review."
      />
      <InspectorQueryCard />
    </Page>
  );
}
