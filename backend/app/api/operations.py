from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.dependencies import get_session
from app.errors import ApiError
from app.models import AuditEvent, Environment, Policy
from app.schemas import PolicyRules, RejectRequest
from app.services.common import canonical_hash
from app.services.operations import (
    approve_operation,
    get_operation,
    operation_detail,
    operation_response,
    propose_operation,
    reconcile_native_create,
    reconcile_orphan_execution,
    reject_operation,
)
from app.services.policies import (
    current_policy,
    default_policy_rules,
    serialize_policy,
    update_policy,
)

router = APIRouter()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RolloutProposal(StrictModel):
    kind: Literal["rollout"]
    candidate_release_id: UUID
    percentage: int = Field(ge=1, le=100)
    reason: str = Field(min_length=1, max_length=1000)


class RollbackProposal(StrictModel):
    kind: Literal["rollback"]
    snapshot_operation_id: UUID
    reason: str = Field(min_length=1, max_length=1000)


class ExperimentCreateProposal(StrictModel):
    kind: Literal["create_experiment"]
    experiment_id: UUID
    treatment_key: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)


class ExperimentStartProposal(StrictModel):
    kind: Literal["start_experiment"]
    experiment_id: UUID
    reason: str = Field(min_length=1, max_length=1000)


class ExperimentPauseProposal(StrictModel):
    kind: Literal["pause_experiment"]
    experiment_id: UUID
    reason: str = Field(min_length=1, max_length=1000)


OperationProposal = Annotated[
    RolloutProposal
    | RollbackProposal
    | ExperimentCreateProposal
    | ExperimentStartProposal
    | ExperimentPauseProposal,
    Field(discriminator="kind"),
]


class ApprovalRequest(StrictModel):
    proposal_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: Literal[True]


class ReconcileRequest(StrictModel):
    confirm: Literal[True]


class PolicyUpdateRequest(StrictModel):
    rules: dict[str, Any]


def _idempotency_key(value: str | None) -> str:
    if value is None or not value.strip() or len(value) > 200:
        raise ApiError(
            422,
            "idempotency_key_required",
            "A 1-200 character Idempotency-Key is required",
        )
    return value.strip()


def _policy_response(policy: Policy | None, environment: Environment) -> dict[str, Any]:
    if policy is None:
        return {
            "environment_id": str(environment.id),
            "revision": 0,
            "rules": {"environment": environment.name, **default_policy_rules()},
            "created_at": environment.created_at.isoformat().replace("+00:00", "Z"),
        }
    result = serialize_policy(policy)
    result["rules"] = {"environment": environment.name, **policy.rules}
    return result


@router.get("/environments/{environment_id}/policy")
def read_policy(
    environment_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    environment = session.get(Environment, environment_id)
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")
    return _policy_response(current_policy(session, environment), environment)


@router.put("/environments/{environment_id}/policy")
def write_policy(
    environment_id: UUID,
    body: PolicyUpdateRequest,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    environment = session.get(Environment, environment_id)
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")
    key = _idempotency_key(idempotency_key)
    input_rules = dict(body.rules)
    policy_environment = input_rules.pop("environment", environment.name)
    if policy_environment != environment.name:
        raise ApiError(422, "policy_environment_mismatch", "Policy environment must match the path")
    try:
        rules = PolicyRules.model_validate(input_rules)
    except ValidationError as exc:
        raise ApiError(
            422,
            "validation_error",
            "Policy rules are invalid",
            {
                "errors": [
                    {"loc": list(item["loc"]), "type": item["type"], "message": item["msg"]}
                    for item in exc.errors()
                ]
            },
        ) from None

    request_hash = canonical_hash({"rules": rules.model_dump(mode="json")})
    replay = session.scalar(
        select(Policy).where(
            Policy.environment_id == environment_id,
            Policy.idempotency_key == key,
        )
    )
    policy = update_policy(session, environment_id, rules, key)
    if replay is None:
        session.add(
            AuditEvent(
                agent_id=environment.agent_id,
                actor=actor,
                action="policy_updated",
                before={"revision": policy.revision - 1},
                after={"revision": policy.revision, "rules": policy.rules},
                evidence={"request_hash": request_hash},
            )
        )
        session.commit()
    return _policy_response(policy, environment)


@router.post("/environments/{environment_id}/operations", status_code=201)
def create_operation(
    environment_id: UUID,
    body: OperationProposal,
    request: Request,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    operation = propose_operation(
        session,
        environment_id,
        body.model_dump(mode="json"),
        _idempotency_key(idempotency_key),
        request.app.state.flagsmith,
    )
    session.commit()
    return operation_response(operation)


@router.get("/operations/{operation_id}")
def read_operation(
    operation_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    return operation_detail(get_operation(session, operation_id))


@router.post("/operations/{operation_id}/approve")
def approve(
    operation_id: UUID,
    body: ApprovalRequest,
    request: Request,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    operation = approve_operation(
        session,
        operation_id,
        body.proposal_hash,
        body.confirm,
        _idempotency_key(idempotency_key),
        actor,
        request.app.state.flagsmith,
    )
    return operation_detail(operation)


@router.post("/operations/{operation_id}/reconcile")
def reconcile(
    operation_id: UUID,
    body: ReconcileRequest,
    request: Request,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    existing = get_operation(session, operation_id)
    reconcile = (
        reconcile_native_create
        if existing.kind == "create_experiment"
        and (existing.state == "needs_reconciliation" or existing.state == "verified")
        and "orphan_reconciliation" not in (existing.execution or {})
        else reconcile_orphan_execution
    )
    operation = reconcile(
        session,
        operation_id,
        body.confirm,
        _idempotency_key(idempotency_key),
        actor,
        request.app.state.flagsmith,
    )
    return operation_detail(operation)


@router.post("/operations/{operation_id}/reject")
def reject(
    operation_id: UUID,
    body: RejectRequest,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    operation = reject_operation(
        session,
        operation_id,
        body.reason,
        _idempotency_key(idempotency_key),
        actor,
    )
    return operation_detail(operation)
