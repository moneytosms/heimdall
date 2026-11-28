from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.agents import _audit, _idempotency_key
from app.auth import require_operator
from app.dependencies import get_session
from app.errors import ApiError
from app.models import (
    Agent,
    AuditEvent,
    Dataset,
    Environment,
    Experiment,
    Job,
    Release,
    Run,
    TraceEvent,
)
from app.schemas import ExperimentCreate, JobCreate
from app.services.common import canonical_hash, isoformat
from app.services.jobs import create_job, serialize_job

router = APIRouter()


def serialize_experiment(experiment: Experiment) -> dict:
    return {
        "id": str(experiment.id),
        "agent_id": str(experiment.agent_id),
        "environment_id": str(experiment.environment_id),
        "control_release_id": str(experiment.control_release_id),
        "treatment_release_id": str(experiment.treatment_release_id),
        "dataset_id": str(experiment.dataset_id),
        "hypothesis": experiment.hypothesis,
        "expected_direction": experiment.expected_direction,
        "planned_sample_size": experiment.planned_sample_size,
        "primary_metric": experiment.primary_metric,
        "guardrails": experiment.guardrails,
        "status": experiment.status,
        "flagsmith_experiment_id": experiment.flagsmith_experiment_id,
        "flagsmith_metric_id": experiment.flagsmith_metric_id,
        "result_snapshot": experiment.result_snapshot,
        "created_at": isoformat(experiment.created_at),
    }


def serialize_run(run: Run) -> dict:
    return {
        "id": str(run.id),
        "agent_id": str(run.agent_id),
        "environment_id": str(run.environment_id) if run.environment_id else None,
        "experiment_id": str(run.experiment_id) if run.experiment_id else None,
        "job_id": str(run.job_id) if run.job_id else None,
        "task_id": str(run.task_id) if run.task_id else None,
        "identity_hash": run.identity_hash,
        "release_id": str(run.release_id) if run.release_id else None,
        "release_hash": run.release_hash,
        "mode": run.mode,
        "assignment": run.assignment,
        "status": run.status,
        "success": run.success,
        "tokens_in": run.input_tokens,
        "tokens_out": run.output_tokens,
        "cost": float(run.cost) if run.cost is not None else None,
        "latency_ms": run.latency_ms,
        "error_code": run.error_code,
        "evaluation": run.evaluation,
        "created_at": isoformat(run.created_at),
    }


@router.get("/experiments")
def list_experiments(
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    statement = select(Experiment).order_by(Experiment.id).limit(limit + 1)
    if cursor is not None:
        statement = statement.where(Experiment.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_experiment(row) for row in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.post("/experiments", status_code=201)
def register_experiment(
    body: ExperimentCreate,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    agent = session.get(Agent, body.agent_id)
    environment = session.get(Environment, body.environment_id)
    if agent is None or environment is None or environment.agent_id != body.agent_id:
        raise ApiError(404, "experiment_scope_not_found", "Agent or environment not found")
    request_value = body.model_dump(mode="json")
    request_hash = canonical_hash(request_value)
    existing = session.scalar(
        select(Experiment).where(Experiment.agent_id == agent.id, Experiment.idempotency_key == key)
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another experiment"
            )
        return serialize_experiment(existing)
    control = session.get(Release, body.control_release_id)
    treatment = session.get(Release, body.treatment_release_id)
    dataset = session.get(Dataset, body.dataset_id)
    if (
        control is None
        or treatment is None
        or control.agent_id != agent.id
        or treatment.agent_id != agent.id
    ):
        raise ApiError(422, "experiment_release_mismatch", "Both releases must belong to the agent")
    if dataset is None or dataset.task_count < body.planned_sample_size:
        raise ApiError(
            422,
            "experiment_dataset_too_small",
            "Dataset must contain at least the planned sample size",
        )
    experiment = Experiment(
        agent_id=agent.id,
        environment_id=environment.id,
        control_release_id=control.id,
        treatment_release_id=treatment.id,
        dataset_id=dataset.id,
        hypothesis=body.hypothesis,
        expected_direction=body.expected_direction,
        status="draft",
        idempotency_key=key,
        request_hash=request_hash,
        planned_sample_size=body.planned_sample_size,
        primary_metric=body.primary_metric,
        guardrails=body.guardrails,
    )
    session.add(experiment)
    session.flush()
    _audit(session, agent.id, actor, "experiment_created", serialize_experiment(experiment))
    session.commit()
    return serialize_experiment(experiment)


@router.get("/experiments/{experiment_id}")
def read_experiment(
    experiment_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise ApiError(404, "experiment_not_found", "Experiment not found")
    return serialize_experiment(experiment)


def _runtime_ready(request: Request, session: Session, experiment: Experiment, body: JobCreate):
    settings = request.app.state.settings
    if not settings.benchmark_enabled:
        raise ApiError(
            503,
            "benchmark_execution_disabled",
            "Benchmark execution is disabled; explicit operator opt-in is required",
        )
    if body.max_cost_usd is not None:
        raise ApiError(
            422,
            "cost_ceiling_unverifiable",
            "This provider cannot prove a pre-call cost ceiling",
        )
    control = session.get(Release, experiment.control_release_id)
    treatment = session.get(Release, experiment.treatment_release_id)
    if control is None or treatment is None:
        raise ApiError(409, "benchmark_release_missing", "Experiment releases are unavailable")
    configured_models = {
        control.manifest.get("model", {}).get("name"),
        treatment.manifest.get("model", {}).get("name"),
    }
    if configured_models != {settings.gemini_model}:
        raise ApiError(
            409,
            "benchmark_model_mismatch",
            "Both experiment releases must use the configured Gemini model",
        )
    if body.mode == "online":
        environment = session.get(Environment, experiment.environment_id)
        if environment is None or environment.name.casefold() != "staging":
            raise ApiError(
                403, "online_jobs_staging_only", "Online benchmark jobs are restricted to staging"
            )


@router.post("/experiments/{experiment_id}/jobs", status_code=201)
def enqueue_job(
    experiment_id: UUID,
    body: JobCreate,
    request: Request,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise ApiError(404, "experiment_not_found", "Experiment not found")
    existing = session.scalar(
        select(Job).where(Job.experiment_id == experiment.id, Job.idempotency_key == key)
    )
    if existing is None:
        _runtime_ready(request, session, experiment, body)
    job = create_job(session, experiment, body, key, request.app.state.flagsmith)
    session.commit()
    return serialize_job(job)


@router.get("/jobs/{job_id}")
def read_job(
    job_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    job = session.get(Job, job_id)
    if job is None:
        raise ApiError(404, "job_not_found", "Benchmark job not found")
    return serialize_job(job)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(
    job_id: UUID,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    job = session.get(Job, job_id)
    if job is None:
        raise ApiError(404, "job_not_found", "Benchmark job not found")
    request_hash = canonical_hash({})
    if job.cancel_idempotency_key is not None:
        if job.cancel_idempotency_key != key or job.cancel_request_hash != request_hash:
            raise ApiError(409, "idempotency_conflict", "Job already has a cancel request")
    else:
        job.cancel_idempotency_key = key
        job.cancel_request_hash = request_hash
        if job.status == "queued":
            job.status = "cancelled"
            job.ended_at = datetime.now(UTC)
        elif job.status == "running":
            job.cancel_requested = True
        experiment = session.get(Experiment, job.experiment_id) if job.experiment_id else None
        if experiment is None:
            raise ApiError(409, "job_experiment_missing", "Job experiment is unavailable")
        session.add(
            AuditEvent(
                agent_id=experiment.agent_id,
                actor=actor,
                action="job_cancel_requested",
                after={"job_id": str(job.id), "status": job.status},
            )
        )
    session.commit()
    return serialize_job(job)


@router.get("/experiments/{experiment_id}/results")
def read_results(
    experiment_id: UUID,
    job_id: UUID = Query(),
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    experiment = session.get(Experiment, experiment_id)
    job = session.get(Job, job_id)
    if experiment is None or job is None or job.experiment_id != experiment_id:
        raise ApiError(404, "job_not_found", "Job not found for this experiment")
    if job.input_snapshot is None:
        raise ApiError(409, "job_snapshot_missing", "Job has no immutable input snapshot")
    from experiments.harness.evaluator import build_job_report

    rows = list(session.scalars(select(Run).where(Run.job_id == job.id).order_by(Run.created_at)))
    run_values = [
        {
            "task_id": str(run.task_id) if run.task_id else None,
            "release_id": str(run.release_id) if run.release_id else None,
            "release_hash": run.release_hash,
            "identity_hash": run.identity_hash,
            "mode": run.mode,
            "assignment": run.assignment,
            "status": run.status,
            "success": run.success,
            "tokens_in": run.input_tokens,
            "tokens_out": run.output_tokens,
            "cost": float(run.cost) if run.cost is not None else None,
            "latency_ms": run.latency_ms,
            "error_code": run.error_code,
            "evaluation": run.evaluation,
            "provider_calls": run.provider_calls,
            "provider_http_requests": run.provider_http_requests,
            "preflight_input_tokens_estimate": run.preflight_input_tokens_estimate,
        }
        for run in rows
    ]
    report = build_job_report(
        job.input_snapshot,
        run_values,
        job.status,
        job.progress,
        job_id=str(job.id),
        incomplete_reason=job.error,
        native_result_snapshot=experiment.result_snapshot if job.mode == "online" else None,
        native_results_status=("available" if experiment.result_snapshot is not None else "pending")
        if job.mode == "online"
        else None,
    )
    return report


@router.get("/runs")
def list_runs(
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
    agent_id: UUID | None = None,
    experiment_id: UUID | None = None,
    job_id: UUID | None = None,
):
    statement = select(Run).order_by(Run.id).limit(limit + 1)
    if cursor is not None:
        statement = statement.where(Run.id > cursor)
    if agent_id is not None:
        statement = statement.where(Run.agent_id == agent_id)
    if experiment_id is not None:
        statement = statement.where(Run.experiment_id == experiment_id)
    if job_id is not None:
        statement = statement.where(Run.job_id == job_id)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_run(row) for row in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.get("/runs/{run_id}")
def read_run(
    run_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    run = session.get(Run, run_id)
    if run is None:
        raise ApiError(404, "run_not_found", "Run not found")
    traces = list(
        session.scalars(
            select(TraceEvent).where(TraceEvent.run_id == run.id).order_by(TraceEvent.sequence)
        )
    )
    return {
        **serialize_run(run),
        "trace_events": [
            {
                "sequence": event.sequence,
                "type": event.type,
                "payload": event.payload,
                "timestamp": isoformat(event.timestamp),
            }
            for event in traces
        ],
    }


@router.get("/audit")
def list_audit_events(
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    statement = select(AuditEvent).order_by(AuditEvent.id).limit(limit + 1)
    if cursor is not None:
        statement = statement.where(AuditEvent.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [
            {
                "id": str(event.id),
                "operation_id": str(event.operation_id) if event.operation_id else None,
                "agent_id": str(event.agent_id),
                "actor": event.actor,
                "action": event.action,
                "before": event.before,
                "after": event.after,
                "evidence": event.evidence,
                "timestamp": isoformat(event.timestamp),
            }
            for event in rows
        ],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }
