"use client";

import { CircleDollarSign, Play } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { usePreviewMode } from "@/components/preview-context";
import { JsonValue, RawResponse } from "@/components/json-view";
import { SectionCard, StateMessage } from "@/components/page";
import {
  errorMessage,
  requestJson,
  stableIdempotencyKey,
  type IdempotencySlot,
} from "@/lib/api";
import { contractFixtures } from "@/lib/fixtures";
import { jobProgress, shouldPollJob, type JobResponse } from "@/lib/jobs";

function JobStatus({ value }: { value: JobResponse }) {
  const progress = jobProgress(value);
  const attempted = value.progress?.attempted;
  const completed = value.progress?.completed;
  const total = value.progress?.total;
  return (
    <div className="job-status" aria-live="polite">
      <div className="job-status-head">
        <span
          className={`status-pill status-${(value.status ?? "unknown").toLowerCase()}`}
        >
          {value.status ?? "Unknown"}
        </span>
        {value.id && <code>{value.id}</code>}
      </div>
      {progress !== null && (
        <div>
          <div
            className="progress-track"
            role="progressbar"
            aria-label="Job progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(progress)}
          >
            <span style={{ width: `${progress}%` }} />
          </div>
          <div className="job-progress-label">
            <span>
              {completed} persisted rows of {total} planned
            </span>
            <span>{Math.round(progress)}%</span>
          </div>
          {typeof attempted === "number" && (
            <div className="job-progress-label">
              <span>{attempted} dispatched attempts</span>
            </div>
          )}
        </div>
      )}
      {value.error !== null && value.error !== undefined && (
        <StateMessage kind="error" title="Job reported an error">
          <JsonValue value={value.error} />
        </StateMessage>
      )}
      <RawResponse value={value} />
    </div>
  );
}

export function JobRunForm({ experimentId }: { experimentId: string }) {
  const preview = usePreviewMode();
  const [mode, setMode] = useState<"offline" | "online">("offline");
  const [limit, setLimit] = useState("5");
  const [concurrency, setConcurrency] = useState("1");
  const [maxProviderCalls, setMaxProviderCalls] = useState("");
  const [maxTokens, setMaxTokens] = useState("20000");
  const [maxCost, setMaxCost] = useState("");
  const [seed, setSeed] = useState("42");
  const [approvedBudget, setApprovedBudget] = useState(false);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const jobKey = useRef<IdempotencySlot["current"]>(null);

  useEffect(() => {
    if (!job?.id || !shouldPollJob(job) || preview) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      requestJson<JobResponse>(`/api/v1/jobs/${encodeURIComponent(job.id!)}`)
        .then((nextJob) => {
          if (!cancelled) {
            setJob(nextJob);
            setPollError(null);
          }
        })
        .catch((requestError: unknown) => {
          if (!cancelled) setPollError(errorMessage(requestError));
        });
    }, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [job, preview]);

  async function startJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parsedLimit = Number(limit);
    const parsedConcurrency = Number(concurrency);
    const parsedProviderCalls = Number(maxProviderCalls);
    const parsedTokens = Number(maxTokens);
    const parsedCost = Number(maxCost);
    const parsedSeed = Number(seed);
    if (
      preview ||
      !approvedBudget ||
      !Number.isInteger(parsedLimit) ||
      parsedLimit < 1 ||
      !Number.isInteger(parsedConcurrency) ||
      parsedConcurrency < 1 ||
      parsedConcurrency > 8 ||
      !Number.isInteger(parsedProviderCalls) ||
      parsedProviderCalls < 1 ||
      !Number.isInteger(parsedTokens) ||
      parsedTokens < 1 ||
      !Number.isFinite(parsedCost) ||
      parsedCost <= 0 ||
      !Number.isInteger(parsedSeed)
    )
      return;

    const request = {
      mode,
      confirm_live: true,
      limit: parsedLimit,
      concurrency: parsedConcurrency,
      max_provider_calls: parsedProviderCalls,
      max_total_tokens: parsedTokens,
      max_cost_usd: parsedCost,
      seed: parsedSeed,
      ...(mode === "online" ? { experiment_id: experimentId } : {}),
    };
    setBusy(true);
    setError(null);
    setPollError(null);
    setJob(null);
    try {
      const created = await requestJson<JobResponse>(
        `/api/v1/experiments/${encodeURIComponent(experimentId)}/jobs`,
        {
          method: "POST",
          headers: {
            "Idempotency-Key": stableIdempotencyKey(
              jobKey,
              JSON.stringify(request),
            ),
          },
          body: JSON.stringify(request),
        },
      );
      setJob(created);
      setApprovedBudget(false);
      jobKey.current = null;
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const tokenValue = Number(maxTokens);
  const providerCallsValue = Number(maxProviderCalls);
  const costValue = Number(maxCost);
  const formValid =
    Number.isInteger(Number(limit)) &&
    Number(limit) > 0 &&
    Number.isInteger(Number(concurrency)) &&
    Number(concurrency) >= 1 &&
    Number(concurrency) <= 8 &&
    Number.isInteger(providerCallsValue) &&
    providerCallsValue > 0 &&
    Number.isInteger(tokenValue) &&
    tokenValue > 0 &&
    Number.isInteger(Number(seed)) &&
    Number.isFinite(costValue) &&
    costValue > 0;
  const displayJob = preview
    ? (contractFixtures.jobResponse as JobResponse)
    : job;

  return (
    <SectionCard
      title="Start a benchmark job"
      description="Offline and online modes both call an LLM. Jobs require explicit call, token and cost ceilings, plus server-side opt-in."
    >
      {preview && (
        <StateMessage kind="info" title="Fixture preview is read-only">
          This queued job is a shared contract example. It was not run and
          cannot be started from preview.
        </StateMessage>
      )}
      <form className="job-form" onSubmit={startJob}>
        <div className="field-grid">
          <label className="field-label" htmlFor="job-mode">
            Run mode
            <select
              id="job-mode"
              className="select-input"
              value={mode}
              onChange={(event) =>
                setMode(event.target.value as "offline" | "online")
              }
            >
              <option value="offline">Offline paired evaluation</option>
              <option value="online">Native online experiment</option>
            </select>
          </label>
          <label className="field-label" htmlFor="job-limit">
            Task limit
            <input
              id="job-limit"
              className="text-input"
              type="number"
              min="1"
              step="1"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              required
            />
          </label>
        </div>
        <div className="field-grid">
          <label className="field-label" htmlFor="job-concurrency">
            Concurrency
            <input
              id="job-concurrency"
              className="text-input"
              type="number"
              min="1"
              max="8"
              step="1"
              value={concurrency}
              onChange={(event) => setConcurrency(event.target.value)}
              required
            />
          </label>
          <label className="field-label" htmlFor="job-tokens">
            Maximum total tokens
            <input
              id="job-tokens"
              className="text-input"
              type="number"
              min="1"
              step="1"
              value={maxTokens}
              onChange={(event) => setMaxTokens(event.target.value)}
              required
            />
          </label>
        </div>
        <div className="field-grid">
          <label className="field-label" htmlFor="job-provider-calls">
            Maximum provider calls
            <input
              id="job-provider-calls"
              className="text-input"
              type="number"
              min="1"
              step="1"
              value={maxProviderCalls}
              onChange={(event) => setMaxProviderCalls(event.target.value)}
              placeholder="Required call ceiling"
              required
            />
          </label>
          <label className="field-label" htmlFor="job-cost">
            Maximum cost (USD)
            <input
              id="job-cost"
              className="text-input"
              type="number"
              min="0.01"
              step="0.01"
              value={maxCost}
              onChange={(event) => setMaxCost(event.target.value)}
              placeholder="Required budget cap"
              required
            />
          </label>
          <label className="field-label" htmlFor="job-seed">
            Shuffle seed
            <input
              id="job-seed"
              className="text-input"
              type="number"
              step="1"
              value={seed}
              onChange={(event) => setSeed(event.target.value)}
              required
            />
          </label>
        </div>
        <div className="job-budget-confirm">
          <label className="confirm-row" htmlFor="job-budget-approval">
            <input
              id="job-budget-approval"
              type="checkbox"
              checked={approvedBudget}
              onChange={(event) => setApprovedBudget(event.target.checked)}
            />
            <span>
              I authorize live model work up to{" "}
              <strong>
                {Number.isFinite(providerCallsValue)
                  ? providerCallsValue.toLocaleString()
                  : "—"}{" "}
                provider calls
              </strong>
              ,{" "}
              <strong>
                {Number.isFinite(tokenValue)
                  ? tokenValue.toLocaleString()
                  : "—"}{" "}
                tokens
              </strong>{" "}
              and{" "}
              <strong>
                $
                {Number.isFinite(costValue) && costValue > 0
                  ? costValue.toFixed(2)
                  : "—"}{" "}
                USD
              </strong>
              .
            </span>
          </label>
          <span className="job-note">
            <CircleDollarSign size={13} aria-hidden="true" /> Provider-call and
            cost ceilings are required. No pricing or results are assumed by
            this form.
          </span>
        </div>
        {error && (
          <StateMessage kind="error" title="Job was not started">
            {error}
          </StateMessage>
        )}
        {pollError && (
          <StateMessage kind="error" title="Job status refresh failed">
            {pollError}{" "}
            <button
              className="button button-secondary button-small"
              type="button"
              onClick={() =>
                job?.id &&
                requestJson<JobResponse>(
                  `/api/v1/jobs/${encodeURIComponent(job.id)}`,
                )
                  .then(setJob)
                  .catch((requestError: unknown) =>
                    setPollError(errorMessage(requestError)),
                  )
              }
            >
              Retry status
            </button>
          </StateMessage>
        )}
        <div className="form-footer">
          <span className="quiet-copy">
            Online mode requires this experiment to be running in Flagsmith.
          </span>
          <button
            className="button button-primary"
            type="submit"
            disabled={preview || busy || !approvedBudget || !formValid}
          >
            <Play size={14} aria-hidden="true" />{" "}
            {busy
              ? "Submitting…"
              : mode === "offline"
                ? "Start offline job"
                : "Start online job"}
          </button>
        </div>
      </form>
      {displayJob && (
        <div className="panel-content">
          <div className="job-title-line">
            <h3>Job status</h3>
            {preview && <span className="status-pill">fixture</span>}
          </div>
          <JobStatus value={displayJob} />
        </div>
      )}
    </SectionCard>
  );
}
