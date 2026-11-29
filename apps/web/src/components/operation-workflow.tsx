"use client";

import { Check, RotateCcw, X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { usePreviewMode } from "@/components/preview-context";
import { ObjectFields } from "@/components/json-view";
import { SectionCard, StateMessage } from "@/components/page";
import {
  ApiError,
  errorMessage,
  isRecord,
  isUuid,
  requestJson,
  stableIdempotencyKey,
  type IdempotencySlot,
} from "@/lib/api";
import {
  canApproveOperation,
  operationId,
  operationState,
} from "@/lib/operations";
import { redactedJson } from "@/lib/records";

function OperationStatus({ value }: { value: unknown }) {
  const state = operationState(value);
  return (
    <span className={`status-pill status-${state.toLowerCase()}`}>{state}</span>
  );
}

function checkList(value: unknown): unknown[] {
  return isRecord(value) && Array.isArray(value.checks) ? value.checks : [];
}

function approvalBlockReason(value: unknown, preview: boolean): string {
  if (preview)
    return "Fixture preview is read-only; no operation can be approved.";
  if (!isRecord(value) || value.state !== "proposed") {
    return "Only an operation in proposed state can be approved.";
  }
  if (value.snapshot === null || value.snapshot === undefined) {
    return "The server did not return a snapshot. Approval is blocked.";
  }
  if (!Array.isArray(value.checks) || value.checks.length === 0) {
    return "The server did not return policy checks. Approval is blocked.";
  }
  if (
    !value.checks.every((check) => isRecord(check) && check.passed === true)
  ) {
    return "At least one policy check did not pass. Prepare a fresh proposal after resolving it.";
  }
  if (
    typeof value.proposal_hash !== "string" ||
    !/^[0-9a-f]{64}$/i.test(value.proposal_hash)
  ) {
    return "A valid proposal hash was not returned. Approval is blocked.";
  }
  return "Approval is unavailable for this operation.";
}

function ApprovalDialog({
  operation,
  proposalFallback,
  onClose,
  onApproved,
}: {
  operation: unknown;
  proposalFallback: unknown;
  onClose: () => void;
  onApproved: (value: unknown) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [typedHash, setTypedHash] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [readbackNeeded, setReadbackNeeded] = useState(false);
  const approvalKey = useRef<IdempotencySlot["current"]>(null);
  const id = operationId(operation);
  const hash =
    isRecord(operation) && typeof operation.proposal_hash === "string"
      ? operation.proposal_hash
      : "";

  async function approve() {
    if (
      !id ||
      typedHash.toLowerCase() !== hash.slice(-8).toLowerCase() ||
      !reviewed
    )
      return;
    setBusy(true);
    setError(null);
    setReadbackNeeded(false);
    try {
      await requestJson<unknown>(
        `/api/v1/operations/${encodeURIComponent(id)}/approve`,
        {
          method: "POST",
          headers: {
            "Idempotency-Key": stableIdempotencyKey(
              approvalKey,
              `approve:${id}:${hash}`,
            ),
          },
          body: JSON.stringify({ proposal_hash: hash, confirm: true }),
        },
      );
      try {
        const current = await requestJson<unknown>(
          `/api/v1/operations/${encodeURIComponent(id)}`,
        );
        onApproved(current);
        approvalKey.current = null;
        onClose();
      } catch {
        setReadbackNeeded(true);
        setError(
          "The approval request was accepted, but current state could not be read back. Do not resubmit; load this operation again.",
        );
      }
    } catch (requestError) {
      const statusMessage =
        requestError instanceof ApiError && requestError.status === 409
          ? "The operation is stale. Prepare a new proposal from the current observed state."
          : errorMessage(requestError);
      if (requestError instanceof ApiError && requestError.status === 409)
        setReadbackNeeded(true);
      setError(statusMessage);
    } finally {
      setBusy(false);
    }
  }

  return (
    <dialog
      className="approval-dialog"
      ref={(element) => {
        dialogRef.current = element;
        if (element && !element.open) element.showModal();
      }}
      aria-labelledby="approval-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClose={onClose}
    >
      <div className="dialog-header">
        <div className="dialog-icon">
          <ShieldIcon />
        </div>
        <button
          className="icon-button"
          type="button"
          aria-label="Close approval dialog"
          onClick={onClose}
        >
          <X size={18} aria-hidden="true" />
        </button>
      </div>
      <h2 id="approval-title">Review exact operation</h2>
      <p className="dialog-intro">
        The API will recheck the proposal hash, policy revision, observed state
        and snapshot before it applies anything.
      </p>

      <div className="approval-summary">
        <div className="approval-summary-row">
          <span>Operation</span>
          <code>{id ?? "Not returned"}</code>
        </div>
        <div className="approval-summary-row">
          <span>Proposal SHA-256</span>
          <code className="hash-value">{hash || "Not returned"}</code>
        </div>
        <div className="approval-summary-block">
          <strong>Exact proposed mutation</strong>
          <pre>
            {redactedJson(
              isRecord(operation) && operation.proposal !== undefined
                ? operation.proposal
                : proposalFallback,
            )}
          </pre>
        </div>
        <div className="approval-summary-block">
          <strong>Observed snapshot</strong>
          {isRecord(operation) &&
          operation.snapshot !== undefined &&
          operation.snapshot !== null ? (
            <pre>{redactedJson(operation.snapshot)}</pre>
          ) : (
            <p className="state-inline-warning">
              No snapshot was returned. Do not approve.
            </p>
          )}
        </div>
      </div>

      {error && (
        <StateMessage kind="error" title="Approval was not completed">
          {error}
        </StateMessage>
      )}
      <label className="confirm-row">
        <input
          type="checkbox"
          checked={reviewed}
          onChange={(event) => setReviewed(event.target.checked)}
        />
        <span>I reviewed this exact mutation and its observed snapshot.</span>
      </label>
      <label className="field-label" htmlFor="confirm-hash">
        Type the last 8 characters of the proposal hash
      </label>
      <input
        id="confirm-hash"
        className="text-input hash-input"
        value={typedHash}
        onChange={(event) => setTypedHash(event.target.value.trim())}
        autoComplete="off"
        spellCheck={false}
      />
      <div className="dialog-actions">
        <button
          className="button button-secondary"
          type="button"
          onClick={onClose}
        >
          Cancel
        </button>
        <button
          className="button button-danger"
          type="button"
          disabled={
            busy ||
            readbackNeeded ||
            !reviewed ||
            typedHash.toLowerCase() !== hash.slice(-8).toLowerCase() ||
            !canApproveOperation(operation)
          }
          onClick={approve}
        >
          {busy
            ? "Rechecking…"
            : readbackNeeded
              ? "Reload required"
              : "Approve this operation"}
        </button>
      </div>
    </dialog>
  );
}

function ShieldIcon() {
  return <Check size={18} aria-hidden="true" />;
}

export function OperationReview({
  operation,
  proposalFallback,
  onChange,
}: {
  operation: unknown;
  proposalFallback?: unknown;
  onChange: (value: unknown) => void;
}) {
  const preview = usePreviewMode();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const rejectKey = useRef<IdempotencySlot["current"]>(null);
  const id = operationId(operation);
  const approvable = Boolean(id) && canApproveOperation(operation, preview);
  const state = operationState(operation);

  async function reject() {
    if (!id || preview || state !== "proposed") return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await requestJson<unknown>(
        `/api/v1/operations/${encodeURIComponent(id)}/reject`,
        {
          method: "POST",
          headers: {
            "Idempotency-Key": stableIdempotencyKey(rejectKey, `reject:${id}`),
          },
        },
      );
      const current = await requestJson<unknown>(
        `/api/v1/operations/${encodeURIComponent(id)}`,
      );
      onChange(current);
      rejectKey.current = null;
      setMessage(`Current operation state: ${operationState(current)}.`);
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard
      title="Operation proposal"
      description="Observed state and policy checks returned by the API."
    >
      <div className="operation-heading">
        <div>
          <span className="eyebrow">OPERATION STATE</span>
          <div className="operation-state-line">
            <OperationStatus value={operation} />
            {id && <code>{id}</code>}
          </div>
        </div>
        <div className="operation-actions">
          {approvable && (
            <button
              className="button button-primary"
              type="button"
              onClick={() => setDialogOpen(true)}
            >
              Review and approve
            </button>
          )}
          {!preview && state === "proposed" && id && (
            <button
              className="button button-secondary"
              type="button"
              disabled={busy}
              onClick={reject}
            >
              <X size={15} aria-hidden="true" /> Reject
            </button>
          )}
        </div>
      </div>

      {!approvable && (
        <StateMessage
          kind={state === "blocked" ? "error" : "info"}
          title={
            state === "blocked" ? "Approval blocked" : "Approval unavailable"
          }
        >
          {approvalBlockReason(operation, preview)}
        </StateMessage>
      )}
      {message && <StateMessage kind="success" title={message} />}
      {error && (
        <StateMessage kind="error" title="Operation request failed">
          {error}
        </StateMessage>
      )}

      <div className="operation-checks">
        <h3>Policy checks</h3>
        {checkList(operation).length === 0 ? (
          <p className="quiet-copy">No policy checks were returned.</p>
        ) : (
          <ul>
            {checkList(operation).map((check, index) => {
              const passed = isRecord(check) && check.passed === true;
              const rule =
                isRecord(check) && typeof check.rule === "string"
                  ? check.rule
                  : "Policy check";
              const detail =
                isRecord(check) && typeof check.message === "string"
                  ? check.message
                  : "No explanation returned.";
              return (
                <li
                  className={passed ? "check-passed" : "check-failed"}
                  key={`${rule}-${index}`}
                >
                  <span className="check-mark" aria-hidden="true">
                    {passed ? "✓" : "!"}
                  </span>
                  <div>
                    <strong>{rule.replaceAll("_", " ")}</strong>
                    <span>{detail}</span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <details className="operation-evidence">
        <summary>Proposal, snapshot and execution evidence</summary>
        <ObjectFields value={operation} />
        {proposalFallback !== undefined && (
          <div className="proposal-fallback">
            <span>Submitted proposal</span>
            <pre>{redactedJson(proposalFallback)}</pre>
          </div>
        )}
      </details>

      {dialogOpen && (
        <ApprovalDialog
          operation={operation}
          proposalFallback={proposalFallback}
          onClose={() => setDialogOpen(false)}
          onApproved={(value) => {
            onChange(value);
            setMessage("Approval accepted by the API.");
          }}
        />
      )}
    </SectionCard>
  );
}

export function OperationProposalForm() {
  const preview = usePreviewMode();
  const [environmentId, setEnvironmentId] = useState("");
  const [candidateReleaseId, setCandidateReleaseId] = useState("");
  const [percentage, setPercentage] = useState("10");
  const [reason, setReason] = useState("");
  const [operationIdInput, setOperationIdInput] = useState("");
  const [operation, setOperation] = useState<unknown>(null);
  const [submittedProposal, setSubmittedProposal] =
    useState<unknown>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const proposalKey = useRef<IdempotencySlot["current"]>(null);

  async function submitProposal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || !isUuid(environmentId) || !isUuid(candidateReleaseId))
      return;
    const amount = Number(percentage);
    if (
      !Number.isInteger(amount) ||
      amount < 1 ||
      amount > 100 ||
      !reason.trim()
    )
      return;
    const proposal = {
      kind: "rollout",
      candidate_release_id: candidateReleaseId,
      percentage: amount,
      reason: reason.trim(),
    };
    setBusy(true);
    setError(null);
    setOperation(null);
    setSubmittedProposal(proposal);
    try {
      const result = await requestJson<unknown>(
        `/api/v1/environments/${encodeURIComponent(environmentId)}/operations`,
        {
          method: "POST",
          headers: {
            "Idempotency-Key": stableIdempotencyKey(
              proposalKey,
              JSON.stringify(proposal),
            ),
          },
          body: JSON.stringify(proposal),
        },
      );
      setOperation(result);
      const createdId = operationId(result);
      if (createdId) setOperationIdInput(createdId);
      proposalKey.current = null;
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.status === 409) {
        proposalKey.current = null;
      }
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function loadOperation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (preview || !isUuid(operationIdInput)) return;
    setBusy(true);
    setError(null);
    try {
      const result = await requestJson<unknown>(
        `/api/v1/operations/${encodeURIComponent(operationIdInput)}`,
      );
      setOperation(result);
      setSubmittedProposal(undefined);
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const canSubmit =
    !preview &&
    isUuid(environmentId) &&
    isUuid(candidateReleaseId) &&
    reason.trim().length > 0 &&
    !busy;

  return (
    <div className="workflow-grid">
      <SectionCard
        title="Prepare rollout proposal"
        description="The backend snapshots observed state and runs deterministic policy checks. This form does not mutate Flagsmith."
      >
        {preview && (
          <StateMessage kind="info" title="Fixture preview is read-only">
            Live proposals and approvals are disabled.
          </StateMessage>
        )}
        <form className="form-stack" onSubmit={submitProposal}>
          <div className="field-grid">
            <label className="field-label" htmlFor="environment-id">
              Environment ID
              <input
                id="environment-id"
                className="text-input"
                value={environmentId}
                onChange={(event) =>
                  setEnvironmentId(event.target.value.trim())
                }
                placeholder="UUID from the API"
                required
                pattern="[0-9a-fA-F-]{36}"
              />
            </label>
            <label className="field-label" htmlFor="candidate-release-id">
              Candidate release ID
              <input
                id="candidate-release-id"
                className="text-input"
                value={candidateReleaseId}
                onChange={(event) =>
                  setCandidateReleaseId(event.target.value.trim())
                }
                placeholder="UUID from the release list"
                required
                pattern="[0-9a-fA-F-]{36}"
              />
            </label>
          </div>
          <div className="field-grid field-grid-bottom">
            <label className="field-label" htmlFor="rollout-percentage">
              Initial allocation (%)
              <input
                id="rollout-percentage"
                className="text-input"
                type="number"
                min="1"
                max="100"
                step="1"
                value={percentage}
                onChange={(event) => setPercentage(event.target.value)}
                required
              />
            </label>
            <label className="field-label" htmlFor="rollout-reason">
              Reason
              <input
                id="rollout-reason"
                className="text-input"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                placeholder="Why is this proposal being prepared?"
                required
                maxLength={500}
              />
            </label>
          </div>
          <div className="form-footer">
            <span className="quiet-copy">
              Only a separate approved operation can change live allocation.
            </span>
            <button
              className="button button-primary"
              type="submit"
              disabled={!canSubmit}
            >
              {busy ? "Preparing…" : "Prepare proposal"}
            </button>
          </div>
        </form>
      </SectionCard>

      <SectionCard
        title="Review an existing proposal"
        description="Load current checks and snapshot before deciding."
      >
        <form className="lookup-row" onSubmit={loadOperation}>
          <label className="field-label" htmlFor="operation-id">
            Operation ID
            <input
              id="operation-id"
              className="text-input"
              value={operationIdInput}
              onChange={(event) =>
                setOperationIdInput(event.target.value.trim())
              }
              placeholder="UUID returned by the API"
              required
              pattern="[0-9a-fA-F-]{36}"
            />
          </label>
          <button
            className="button button-secondary"
            type="submit"
            disabled={preview || busy || !isUuid(operationIdInput)}
          >
            <RotateCcw size={15} aria-hidden="true" /> Load
          </button>
        </form>
      </SectionCard>

      {error && (
        <StateMessage kind="error" title="Operation request failed">
          {error}
        </StateMessage>
      )}
      {isRecord(operation) && (
        <OperationReview
          operation={operation}
          proposalFallback={submittedProposal}
          onChange={setOperation}
        />
      )}
      {operation === null && submittedProposal !== undefined && !error && (
        <StateMessage kind="info" title="Proposal submitted">
          The response did not include an operation record. Check the API
          response before taking any action.
        </StateMessage>
      )}
    </div>
  );
}
