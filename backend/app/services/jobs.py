from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.errors import ApiError
from app.models import (
    Agent,
    Dataset,
    DatasetTask,
    Environment,
    Experiment,
    Job,
    Release,
    Run,
    TraceEvent,
)
from app.schemas import JobCreate, WorkerRunInput
from app.services.common import canonical_hash


def job_total(mode: str, limit: int) -> int:
    return limit * 2 if mode == "offline" else limit


def serialize_job(job: Job) -> dict:
    return {
        "id": str(job.id),
        "status": job.status,
        "progress": {
            "completed": job.progress.get("completed", 0),
            "attempted": job.progress.get("attempted", 0),
            "total": job.progress.get("total", 0),
        },
        "error": job.error,
    }


def create_job(
    session: Session,
    experiment: Experiment,
    body: JobCreate,
    idempotency_key: str,
    flagsmith,
) -> Job:
    parameters = body.model_dump(mode="json")
    request_hash = canonical_hash(parameters)
    existing = session.scalar(
        select(Job).where(
            Job.experiment_id == experiment.id,
            Job.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(409, "idempotency_conflict", "Idempotency-Key was used with another job")
        return existing
    if body.limit > experiment.planned_sample_size:
        raise ApiError(
            422,
            "sample_limit_exceeded",
            "Job limit exceeds the experiment's planned sample size",
            {"planned_sample_size": experiment.planned_sample_size},
        )
    dataset = session.get(Dataset, experiment.dataset_id)
    if dataset is None or dataset.task_count < body.limit:
        raise ApiError(422, "dataset_too_small", "Dataset does not contain enough tasks")
    if body.mode == "online":
        if experiment.status != "running" or experiment.flagsmith_experiment_id is None:
            raise ApiError(
                409,
                "native_experiment_not_running",
                "Online jobs require a running native experiment",
            )
        if not experiment.flagsmith_metric_key or not experiment.flagsmith_variations:
            raise ApiError(
                409, "native_experiment_unverified", "Online experiment mapping is not verified"
            )
        environment = session.get(Environment, experiment.environment_id)
        agent = session.get(Agent, experiment.agent_id)
        if environment is None or agent is None:
            raise ApiError(409, "job_scope_missing", "Experiment environment is unavailable")
        if environment.name.casefold() != "staging":
            raise ApiError(
                403, "online_jobs_staging_only", "Online benchmark jobs are restricted to staging"
            )
        try:
            state = flagsmith.get_state(_binding(environment, agent))
        except Exception as exc:
            raise ApiError(
                503, "flagsmith_unavailable", "Native experiment state could not be verified"
            ) from exc
        observed_variations = state.get("variations")
        if not isinstance(observed_variations, list) or not all(
            isinstance(item, dict)
            and isinstance(item.get("key"), str)
            and isinstance(item.get("release_id"), str)
            for item in observed_variations
        ):
            raise ApiError(
                503,
                "native_experiment_mapping_unavailable",
                "Native experiment variation mapping could not be verified",
            )
        stored_variations = experiment.flagsmith_variations or []
        mappings_match = sorted(
            (item["key"], item["release_id"]) for item in stored_variations
        ) == sorted((item["key"], item["release_id"]) for item in observed_variations)
        if (
            state.get("active_experiment_id") != experiment.flagsmith_experiment_id
            or state.get("experiment_status") != "running"
            or state.get("stable_release_id") != str(experiment.control_release_id)
            or not mappings_match
        ):
            raise ApiError(
                409, "native_experiment_drift", "Native experiment is not running as recorded"
            )
    job = Job(
        experiment_id=experiment.id,
        mode=body.mode,
        status="queued",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        parameters=parameters,
        progress={"completed": 0, "attempted": 0, "total": job_total(body.mode, body.limit)},
    )
    session.add(job)
    session.flush()
    job.input_snapshot = _build_job_spec(session, job)
    return job


def _binding(environment: Environment, agent: Agent):
    from app.integrations.flagsmith import EnvironmentBinding

    return EnvironmentBinding(
        id=environment.id,
        agent_slug=agent.slug,
        name=environment.name,
        flagsmith_project_id=environment.flagsmith_project_id,
        environment_key_ref=environment.environment_key_ref,
        flag_name=environment.flag_name,
        stable_release_id=environment.stable_release_id,
    )


def build_job_spec(session: Session, job_id: UUID) -> dict[str, Any]:
    job = session.get(Job, job_id)
    if job is None or job.experiment_id is None:
        raise ApiError(404, "job_not_found", "Benchmark job not found")
    if job.input_snapshot is not None:
        return dict(job.input_snapshot)
    return _build_job_spec(session, job)


def _build_job_spec(session: Session, job: Job) -> dict[str, Any]:
    if job.experiment_id is None:
        raise ApiError(404, "job_not_found", "Benchmark job not found")
    experiment = session.get(Experiment, job.experiment_id)
    if experiment is None:
        raise ApiError(409, "job_experiment_missing", "Job experiment no longer exists")
    agent = session.get(Agent, experiment.agent_id)
    environment = session.get(Environment, experiment.environment_id)
    dataset = session.get(Dataset, experiment.dataset_id)
    control = session.get(Release, experiment.control_release_id)
    treatment = session.get(Release, experiment.treatment_release_id)
    if any(value is None for value in (agent, environment, dataset, control, treatment)):
        raise ApiError(409, "job_snapshot_missing", "Job inputs are incomplete")
    parameters = dict(job.parameters)
    limit = int(parameters["limit"])
    total = job_total(job.mode, limit)
    maximum_calls = parameters.get("max_provider_calls")
    if maximum_calls is None:
        control_steps = control.manifest.get("harness", {}).get("max_steps")
        treatment_steps = treatment.manifest.get("harness", {}).get("max_steps")
        if not isinstance(control_steps, int) or not isinstance(treatment_steps, int):
            raise ApiError(409, "job_call_bound_missing", "Legacy job has no provider-call bound")
        maximum_calls = total * min(control_steps, treatment_steps)
    if not isinstance(maximum_calls, int) or maximum_calls < 1:
        raise ApiError(409, "job_call_bound_invalid", "Job provider-call bound is invalid")
    tasks = list(
        session.scalars(
            select(DatasetTask)
            .where(DatasetTask.dataset_id == dataset.id)
            .order_by(DatasetTask.external_id)
            .limit(limit)
        )
    )
    if len(tasks) < limit:
        raise ApiError(409, "job_dataset_changed", "Dataset no longer contains enough tasks")
    generator = dataset.generator_metadata or {}
    return {
        "job_id": str(job.id),
        "experiment_id": str(experiment.id),
        "agent_id": str(agent.id),
        "environment_id": str(environment.id),
        "mode": job.mode,
        "limit": limit,
        "concurrency": parameters["concurrency"],
        "max_total_tokens": parameters["max_total_tokens"],
        "max_provider_calls": maximum_calls,
        "max_cost_usd": parameters.get("max_cost_usd"),
        "seed": parameters["seed"],
        "agent_slug": agent.slug,
        "environment": environment.name,
        "control": {
            "release_id": str(control.id),
            "sha256": control.sha256,
            "manifest": control.manifest,
        },
        "treatment": {
            "release_id": str(treatment.id),
            "sha256": treatment.sha256,
            "manifest": treatment.manifest,
        },
        "dataset": {
            "id": str(dataset.id),
            "checksum": dataset.checksum,
            "generator_version": generator.get("generator_version", generator.get("version")),
            "generator_seed": generator.get("generator_seed", generator.get("seed")),
            "tasks": [
                {
                    "id": task.external_id,
                    "task_id": str(task.id),
                    "external_id": task.external_id,
                    "category": task.category,
                    "input": task.input["task_input"]
                    if {"task_input", "tool_fixtures", "required_tools"}.issubset(task.input)
                    else task.input,
                    "tool_fixtures": task.input.get("tool_fixtures", {})
                    if {"task_input", "tool_fixtures", "required_tools"}.issubset(task.input)
                    else {},
                    "required_tools": task.input.get("required_tools", [])
                    if {"task_input", "tool_fixtures", "required_tools"}.issubset(task.input)
                    else [],
                    "expected": task.expected,
                }
                for task in tasks
            ],
        },
    }


def claim_next_job(
    factory: sessionmaker[Session], worker_id: str, lease_seconds: int = 60
) -> UUID | None:
    now = datetime.now(UTC)
    with factory.begin() as session:
        expired = list(
            session.scalars(
                select(Job).where(Job.status == "running", Job.lease_until < now).with_for_update()
            )
        )
        for job in expired:
            job.status = "failed"
            job.error = "worker lease expired; stopped for reconciliation"
            job.ended_at = now
            job.worker_id = None
            job.lease_until = None
        job = session.scalar(
            select(Job)
            .where(Job.status == "queued", Job.cancel_requested.is_(False))
            .order_by(Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        job.status = "running"
        job.worker_id = worker_id
        job.lease_until = now + timedelta(seconds=lease_seconds)
        return job.id


def report_job_progress(
    factory: sessionmaker[Session],
    job_id: UUID,
    completed: int,
    total: int,
    attempted: int,
    lease_seconds: int = 60,
) -> dict[str, int]:
    now = datetime.now(UTC)
    with factory.begin() as session:
        job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job is None:
            raise ApiError(404, "job_not_found", "Benchmark job not found")
        count = session.scalar(select(func.count(Run.id)).where(Run.job_id == job.id)) or 0
        if total != job.progress["total"] or completed != count:
            raise ApiError(
                409, "job_progress_mismatch", "Worker progress does not match persisted run rows"
            )
        if attempted < count or attempted > total:
            raise ApiError(
                409, "job_attempt_count_invalid", "Attempt count is outside the job bound"
            )
        job.progress = {"completed": count, "attempted": attempted, "total": total}
        if job.status == "running":
            job.lease_until = now + timedelta(seconds=lease_seconds)
        return {
            "completed": job.progress["completed"],
            "attempted": job.progress["attempted"],
            "total": job.progress["total"],
        }


def job_cancelled(factory: sessionmaker[Session], job_id: UUID) -> bool:
    with factory() as session:
        job = session.get(Job, job_id)
        return job is None or job.cancel_requested or job.status != "running"


def finish_job(
    factory: sessionmaker[Session], job_id: UUID, status: str, error: str | None = None
) -> None:
    if status not in {"completed", "failed", "cancelled"}:
        raise ValueError("invalid terminal job status")
    now = datetime.now(UTC)
    with factory.begin() as session:
        job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job is None:
            return
        if job.status != "running":
            return
        count = session.scalar(select(func.count(Run.id)).where(Run.job_id == job.id)) or 0
        job.progress = {
            "completed": count,
            "attempted": max(job.progress.get("attempted", 0), count),
            "total": job.progress["total"],
        }
        job.status = "cancelled" if job.cancel_requested else status
        job.error = error[:2000] if error else None
        job.ended_at = now
        job.lease_until = None
        job.worker_id = None


def persist_worker_run(factory: sessionmaker[Session], payload: dict[str, Any]) -> UUID:
    value = WorkerRunInput.model_validate(payload)
    normalized = value.model_dump(mode="json")
    request_hash = canonical_hash(normalized)
    with factory.begin() as session:
        job = session.get(Job, value.job_id)
        experiment = session.get(Experiment, value.experiment_id)
        if job is None or experiment is None or job.experiment_id != experiment.id:
            raise ApiError(409, "worker_run_job_mismatch", "Run job and experiment do not match")
        if (
            value.agent_id != experiment.agent_id
            or value.environment_id != experiment.environment_id
        ):
            raise ApiError(
                403, "worker_run_scope_mismatch", "Run is outside job agent/environment scope"
            )
        task = session.get(DatasetTask, value.task_id)
        if task is None or task.dataset_id != experiment.dataset_id:
            raise ApiError(
                409, "worker_run_task_mismatch", "Run task is outside experiment dataset"
            )
        release = session.get(Release, value.release_id) if value.release_id else None
        if value.release_id is not None:
            if (
                release is None
                or release.agent_id != experiment.agent_id
                or release.sha256 != value.release_hash
                or release.id
                not in {experiment.control_release_id, experiment.treatment_release_id}
            ):
                raise ApiError(
                    409,
                    "worker_run_release_mismatch",
                    "Run release does not match experiment snapshot",
                )
        existing = session.scalar(
            select(Run).where(
                Run.agent_id == value.agent_id, Run.client_run_id == value.client_run_id
            )
        )
        if existing is not None:
            if (
                existing.request_hash != request_hash
                or existing.job_id != value.job_id
                or existing.experiment_id != value.experiment_id
                or existing.task_id != value.task_id
            ):
                raise ApiError(
                    409,
                    "worker_run_idempotency_conflict",
                    "client_run_id already has different evidence",
                )
            return existing.id
        lease_until = job.lease_until
        if lease_until is not None and lease_until.tzinfo is None:
            lease_until = lease_until.replace(tzinfo=UTC)
        if job.status != "running" or lease_until is None or lease_until < datetime.now(UTC):
            raise ApiError(
                409, "worker_job_lease_lost", "Worker job lease expired or is no longer active"
            )
        if value.mode != job.mode:
            raise ApiError(409, "worker_run_mode_mismatch", "Run mode does not match its job")
        snapshot = job.input_snapshot or {}
        snapshot_releases = {
            release.get("release_id"): release.get("sha256")
            for release in (snapshot.get("control"), snapshot.get("treatment"))
            if isinstance(release, dict)
        }
        if (
            value.release_id is not None
            and snapshot_releases.get(str(value.release_id)) != value.release_hash
        ):
            raise ApiError(
                409, "worker_run_snapshot_mismatch", "Run release differs from the job snapshot"
            )
        run = Run(
            client_run_id=value.client_run_id,
            request_hash=request_hash,
            agent_id=value.agent_id,
            environment_id=value.environment_id,
            experiment_id=value.experiment_id,
            job_id=value.job_id,
            task_id=value.task_id,
            identity_hash=value.identity_hash,
            release_id=value.release_id,
            release_hash=value.release_hash,
            mode=value.mode,
            assignment=normalized["assignment"],
            status=value.status,
            success=value.success,
            input_tokens=value.tokens_in,
            output_tokens=value.tokens_out,
            provider_calls=value.provider_calls,
            provider_http_requests=value.provider_http_requests,
            preflight_input_tokens_estimate=value.preflight_input_tokens_estimate,
            cost=value.cost,
            latency_ms=value.latency_ms,
            error_code=value.error_code,
            evaluation=value.evaluation,
        )
        session.add(run)
        session.flush()
        for event in value.trace_events:
            session.add(
                TraceEvent(
                    run_id=run.id,
                    sequence=event.sequence,
                    type=event.type,
                    payload=event.payload,
                )
            )
        count = session.scalar(select(func.count(Run.id)).where(Run.job_id == job.id)) or 0
        job.progress = {
            "completed": count,
            "attempted": max(job.progress.get("attempted", 0), count),
            "total": job.progress["total"],
        }
        return run.id
