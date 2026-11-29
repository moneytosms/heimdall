from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import RuntimeScope, require_runtime_scope_dependency
from app.dependencies import get_session
from app.errors import ApiError
from app.integrations.flagsmith import EnvironmentBinding
from app.models import Experiment, Release, Run, TraceEvent
from app.schemas import RuntimeResolveRequest, RuntimeRunInput
from app.services.common import canonical_hash, isoformat

router = APIRouter()
runtime_scope = require_runtime_scope_dependency(get_session)


def _verified_experiment(session: Session, scope: RuntimeScope, flagsmith) -> Experiment | None:
    experiments = list(
        session.scalars(
            select(Experiment)
            .where(
                Experiment.environment_id == scope.environment.id, Experiment.status == "running"
            )
            .order_by(Experiment.created_at.desc())
        )
    )
    if len(experiments) != 1:
        return None
    experiment = experiments[0]
    variations = experiment.flagsmith_variations
    if (
        experiment.flagsmith_experiment_id is None
        or type(experiment.flagsmith_experiment_id) is not int
        or experiment.flagsmith_experiment_id < 1
        or not experiment.flagsmith_metric_key
        or not variations
    ):
        return None
    if not all(
        isinstance(item, dict)
        and isinstance(item.get("key"), str)
        and item.get("key") != "control"
        and isinstance(item.get("release_id"), str)
        and item.get("release_id") == str(experiment.treatment_release_id)
        for item in variations
    ):
        return None
    if (
        experiment.agent_id != scope.agent.id
        or experiment.control_release_id != scope.environment.stable_release_id
    ):
        return None
    binding = EnvironmentBinding(
        id=scope.environment.id,
        agent_slug=scope.agent.slug,
        name=scope.environment.name,
        flagsmith_project_id=scope.environment.flagsmith_project_id,
        environment_key_ref=scope.environment.environment_key_ref,
        flag_name=scope.environment.flag_name,
        stable_release_id=scope.environment.stable_release_id,
    )
    try:
        state = flagsmith.get_state(binding)
    except Exception:
        return None
    if not isinstance(state, dict):
        return None
    observed_variations = state.get("variations")
    if not isinstance(observed_variations, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("key"), str)
        and isinstance(item.get("release_id"), str)
        for item in observed_variations
    ):
        return None
    normalized = sorted((item.get("key"), item.get("release_id")) for item in observed_variations)
    stored = sorted((item["key"], item["release_id"]) for item in variations)
    if (
        state.get("active_experiment_id") != experiment.flagsmith_experiment_id
        or state.get("experiment_status") != "running"
        or state.get("stable_release_id") != str(experiment.control_release_id)
        or normalized != stored
    ):
        return None
    return experiment


def runtime_descriptor(session: Session, scope: RuntimeScope, flagsmith) -> dict:
    experiment = _verified_experiment(session, scope, flagsmith)
    experiment_data = None
    if experiment is not None:
        experiment_data = {
            "id": str(experiment.id),
            "flagsmith_experiment_id": str(experiment.flagsmith_experiment_id),
            "metric_key": experiment.flagsmith_metric_key,
            "variations": [
                {"key": "control", "release_id": str(experiment.control_release_id)},
                *(experiment.flagsmith_variations or []),
            ],
        }
    return {
        "agent_slug": scope.agent.slug,
        "environment": scope.environment.name,
        "flag_name": scope.environment.flag_name,
        "stable_release_id": str(scope.environment.stable_release_id)
        if scope.environment.stable_release_id
        else None,
        "experiment": experiment_data,
    }


def _release_is_deployed(request: Request, scope: RuntimeScope, release_id: UUID) -> bool:
    try:
        binding = EnvironmentBinding(
            id=scope.environment.id,
            agent_slug=scope.agent.slug,
            name=scope.environment.name,
            flagsmith_project_id=scope.environment.flagsmith_project_id,
            environment_key_ref=scope.environment.environment_key_ref,
            flag_name=scope.environment.flag_name,
            stable_release_id=scope.environment.stable_release_id,
        )
        state = request.app.state.flagsmith.get_state(binding)
    except Exception:
        return False
    allocations = state.get("allocations")
    if not isinstance(allocations, dict):
        return False
    percentage = allocations.get(str(release_id), 0)
    return type(percentage) is int and 0 < percentage <= 100


@router.post("/runtime/resolve")
def resolve_runtime(
    body: RuntimeResolveRequest,
    request: Request,
    session: Session = Depends(get_session),
    scope: RuntimeScope = Depends(runtime_scope),
):
    if body.agent_slug != scope.agent.slug or body.environment != scope.environment.name:
        raise ApiError(403, "runtime_scope_mismatch", "Runtime request is outside token scope")
    descriptor = runtime_descriptor(session, scope, request.app.state.flagsmith)
    if body.evaluated_release_id is None:
        return descriptor

    release = session.get(Release, body.evaluated_release_id)
    if release is None or release.agent_id != scope.agent.id:
        raise ApiError(
            403, "release_out_of_scope", "Evaluated release is not available to this agent"
        )

    source = body.assignment_source
    assert source is not None
    local_experiment_id: str | None = None
    if source == "fallback":
        if body.evaluated_release_id != scope.environment.stable_release_id:
            raise ApiError(
                403, "fallback_release_invalid", "Fallback must use the configured stable release"
            )
    elif source == "experiment":
        experiment = _verified_experiment(session, scope, request.app.state.flagsmith)
        selected_release = None
        if experiment is not None and body.variant_key == "control":
            selected_release = experiment.control_release_id
        elif experiment is not None:
            selected_release = next(
                (
                    UUID(item["release_id"])
                    for item in experiment.flagsmith_variations or []
                    if item["key"] == body.variant_key
                ),
                None,
            )
        if (
            experiment is None
            or body.flagsmith_experiment_id != experiment.flagsmith_experiment_id
            or selected_release != body.evaluated_release_id
        ):
            raise ApiError(
                403, "experiment_assignment_invalid", "Experiment assignment is not verified"
            )
        local_experiment_id = str(experiment.id)
    elif (
        body.evaluated_release_id != scope.environment.stable_release_id
        and not _release_is_deployed(request, scope, body.evaluated_release_id)
    ):
        raise ApiError(
            403, "release_not_deployed", "Release is not stable or in a verified allocation"
        )

    return {
        **descriptor,
        "release": _serialize_runtime_release(release),
        "assignment": {
            "source": source,
            "release_id": str(release.id),
            "variant_key": body.variant_key,
            "experiment_id": local_experiment_id,
            "flagsmith_experiment_id": body.flagsmith_experiment_id,
        },
    }


@router.get("/runtime/releases/{release_id}")
def read_runtime_release(
    release_id: UUID,
    session: Session = Depends(get_session),
    scope: RuntimeScope = Depends(runtime_scope),
):
    release = session.get(Release, release_id)
    if release is None or release.agent_id != scope.agent.id:
        raise ApiError(404, "release_not_found", "Release not found")
    return _serialize_runtime_release(release)


def _serialize_runtime_release(release: Release) -> dict:
    return {"id": str(release.id), "manifest": release.manifest, "sha256": release.sha256}


@router.post("/runtime/runs", status_code=201)
def ingest_run(
    body: RuntimeRunInput,
    response: Response,
    session: Session = Depends(get_session),
    scope: RuntimeScope = Depends(runtime_scope),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if idempotency_key is None or idempotency_key != body.client_run_id:
        raise ApiError(422, "idempotency_key_mismatch", "Idempotency-Key must match client_run_id")
    if body.agent_slug != scope.agent.slug or body.environment != scope.environment.name:
        raise ApiError(403, "runtime_scope_mismatch", "Run is outside token scope")
    release = session.get(Release, body.release_id)
    if release is None or release.agent_id != scope.agent.id:
        raise ApiError(403, "release_out_of_scope", "Run release is not available to this agent")
    if release.sha256 != body.release_hash:
        raise ApiError(
            409, "release_hash_mismatch", "Run release hash does not match immutable manifest"
        )
    request_payload = body.model_dump(mode="json")
    request_hash = canonical_hash(request_payload)
    existing = session.scalar(
        select(Run).where(Run.agent_id == scope.agent.id, Run.client_run_id == body.client_run_id)
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "client_run_id was used with another payload"
            )
        response.status_code = 200
        return _run_ack(existing)
    run = Run(
        client_run_id=body.client_run_id,
        request_hash=request_hash,
        agent_id=scope.agent.id,
        environment_id=scope.environment.id,
        identity_hash=body.identity_hash,
        release_id=release.id,
        release_hash=release.sha256,
        mode=body.mode,
        assignment=body.assignment.model_dump(mode="json"),
        status=body.status,
        success=body.success,
        input_tokens=body.input_tokens,
        output_tokens=body.output_tokens,
        cost=body.cost_usd,
        latency_ms=body.latency_ms,
        error_code=body.error_code,
        evaluation=body.evaluation,
    )
    session.add(run)
    session.flush()
    for event in body.trace_events:
        session.add(
            TraceEvent(
                run_id=run.id,
                sequence=event.sequence,
                type=event.type,
                payload=event.payload,
            )
        )
    session.commit()
    return _run_ack(run)


def _run_ack(run: Run) -> dict:
    return {
        "id": str(run.id),
        "client_run_id": run.client_run_id,
        "status": run.status,
        "created_at": isoformat(run.created_at),
    }
