from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.integrations.flagsmith import (
    EnvironmentBinding,
    FlagsmithOperations,
    UnsupportedOperation,
)
from app.models import (
    Agent,
    AuditEvent,
    Environment,
    Experiment,
    Operation,
    Release,
)
from app.services.common import canonical_hash, isoformat
from app.services.policies import (
    policy_snapshot,
    release_checks,
    rollback_checks,
    rollout_checks,
)

_POLICY_RULE_NAMES = {
    "release_binding",
    "allowed_model_profile",
    "allowed_tools",
    "max_total_tokens_per_run",
    "no_active_experiment",
    "observed_allocations",
    "max_initial_rollout",
    "max_rollout_step",
    "promotion_evidence",
    "min_evaluated_runs_per_arm",
    "min_candidate_success_rate",
    "max_success_drop_pp",
    "rollback_target",
    "require_rollback_target",
    "experiment_binding",
    "verified_creation",
    "control_release_binding",
    "control_allowed_model_profile",
    "control_allowed_tools",
    "control_max_total_tokens_per_run",
    "treatment_release_binding",
    "treatment_allowed_model_profile",
    "treatment_allowed_tools",
    "treatment_max_total_tokens_per_run",
    "native_plan",
    "pause_preserves_allocation",
}


def operation_response(operation: Operation) -> dict[str, Any]:
    return {
        "operation_id": str(operation.id),
        "state": operation.state,
        "proposal_hash": operation.proposal_hash,
        "checks": operation.checks,
        "expected_revision": operation.expected_revision,
        "policy_revision": operation.policy_revision,
        "snapshot": operation.snapshot,
    }


def operation_detail(operation: Operation) -> dict[str, Any]:
    return {
        **operation_response(operation),
        "kind": operation.kind,
        "proposal": operation.proposal,
        "approved_by": operation.approved_by,
        "approved_at": isoformat(operation.approved_at),
        "execution": operation.execution,
        "created_at": isoformat(operation.created_at),
    }


def get_operation(session: Session, operation_id: UUID) -> Operation:
    operation = session.get(Operation, operation_id)
    if operation is None:
        raise ApiError(404, "operation_not_found", "Operation not found")
    return operation


def _check(rule: str, passed: bool, message: str) -> dict[str, Any]:
    return {"rule": rule, "passed": passed, "message": message}


def _binding(session: Session, environment: Environment) -> EnvironmentBinding:
    agent = session.get(Agent, environment.agent_id)
    if agent is None:
        raise ApiError(404, "agent_not_found", "Environment agent not found")
    return EnvironmentBinding(
        id=environment.id,
        agent_slug=agent.slug,
        name=environment.name,
        flagsmith_project_id=environment.flagsmith_project_id,
        environment_key_ref=environment.environment_key_ref,
        flag_name=environment.flag_name,
        stable_release_id=environment.stable_release_id,
    )


def _client_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in proposal.items()
        if key not in {"native_plan", "restore_snapshot", "restore_stable_release_id"}
    }


def _proposal_hash(
    proposal: dict[str, Any],
    snapshot: dict[str, Any] | None,
    revision: int,
    policy_revision: int,
    checks: list[dict[str, Any]],
) -> str:
    return canonical_hash(
        {
            "proposal": proposal,
            "snapshot": snapshot,
            "expected_revision": revision,
            "policy_revision": policy_revision,
            "checks": checks,
        }
    )


def _policy_check_signature(checks: list[dict[str, Any]]) -> str:
    return canonical_hash([item for item in checks if item.get("rule") in _POLICY_RULE_NAMES])


def _audit(
    session: Session,
    environment: Environment,
    actor: str,
    action: str,
    operation: Operation,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    evidence: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            operation_id=operation.id,
            agent_id=environment.agent_id,
            actor=actor,
            action=action,
            before=before,
            after=after,
            evidence=evidence,
        )
    )


def _experiment(
    session: Session, environment: Environment, experiment_id: UUID
) -> Experiment | None:
    experiment = session.get(Experiment, experiment_id)
    if (
        experiment is None
        or experiment.environment_id != environment.id
        or experiment.agent_id != environment.agent_id
    ):
        return None
    return experiment


def _native_plan_valid(plan: Any, experiment: Experiment, treatment_key: str) -> bool:
    if not isinstance(plan, dict) or set(plan) != {"body", "binding"}:
        return False
    binding = plan.get("binding")
    body = plan.get("body")
    if not isinstance(binding, dict) or not isinstance(body, dict):
        return False
    expected_binding = {
        "control_release_id": str(experiment.control_release_id),
        "treatment_release_id": str(experiment.treatment_release_id),
        "treatment_key": treatment_key,
        "primary_metric": experiment.primary_metric,
        "expected_direction": getattr(experiment, "expected_direction", None),
    }
    rollout = body.get("experiment_rollout")
    variants = (
        rollout.get("multivariate_feature_state_values") if isinstance(rollout, dict) else None
    )
    return (
        binding == expected_binding
        and expected_binding["expected_direction"] in {"increase", "decrease"}
        and isinstance(rollout, dict)
        and rollout.get("enabled") is False
        and rollout.get("rollout_percentage") == 100
        and isinstance(variants, list)
        and len(variants) == 1
        and isinstance(variants[0], dict)
        and variants[0].get("percentage_allocation") == 50
    )


def _experiment_checks(
    session: Session,
    environment: Environment,
    rules: dict[str, Any],
    snapshot: dict[str, Any],
    proposal: dict[str, Any],
) -> list[dict[str, Any]]:
    kind = proposal["kind"]
    experiment = _experiment(session, environment, UUID(proposal["experiment_id"]))
    if experiment is None:
        return [
            _check("experiment_binding", False, "Experiment does not belong to this environment")
        ]

    if kind == "create_experiment":
        control = session.get(Release, experiment.control_release_id)
        treatment = session.get(Release, experiment.treatment_release_id)
        releases_valid = (
            control is not None
            and treatment is not None
            and control.agent_id == environment.agent_id
            and treatment.agent_id == environment.agent_id
            and control.id != treatment.id
            and environment.stable_release_id == control.id
        )
        checks = [
            _check(
                "experiment_binding",
                releases_valid and experiment.status == "draft",
                "Draft experiment releases are bound to this environment"
                if releases_valid and experiment.status == "draft"
                else (
                    "Experiment must be a draft with distinct same-agent releases "
                    "and stable control"
                ),
            ),
            _check(
                "no_active_experiment",
                snapshot.get("active_experiment_id") is None,
                "No native experiment currently targets this flag"
                if snapshot.get("active_experiment_id") is None
                else "A native experiment already targets this flag",
            ),
            _check(
                "native_plan",
                _native_plan_valid(
                    proposal.get("native_plan"), experiment, proposal["treatment_key"]
                ),
                "Native plan binds the exact releases, metric, key, and 100/50 allocation"
                if _native_plan_valid(
                    proposal.get("native_plan"), experiment, proposal["treatment_key"]
                )
                else "Native plan is missing or differs from the pinned experiment",
            ),
        ]
        for label, release_id in (
            ("control", experiment.control_release_id),
            ("treatment", experiment.treatment_release_id),
        ):
            _, release_policy = release_checks(session, environment, rules, release_id)
            checks.extend({**item, "rule": f"{label}_{item['rule']}"} for item in release_policy)
        return checks

    native_id = experiment.flagsmith_experiment_id
    variations = experiment.flagsmith_variations
    expected_status = "created" if kind == "start_experiment" else "running"
    mapping_ok = (
        isinstance(variations, list)
        and len(variations) == 1
        and variations[0]
        == {
            "key": proposal.get("treatment_key"),
            "release_id": str(experiment.treatment_release_id),
        }
    )
    if not proposal.get("treatment_key"):
        mapping_ok = isinstance(variations, list) and len(variations) == 1
    state_mapping = snapshot.get("variations")
    if isinstance(state_mapping, list):
        state_mapping_ok = any(
            isinstance(item, dict)
            and item.get("release_id") == str(experiment.treatment_release_id)
            and (not proposal.get("treatment_key") or item.get("key") == proposal["treatment_key"])
            for item in state_mapping
        )
    else:
        state_mapping_ok = False
    native_matches = (
        isinstance(native_id, int)
        and not isinstance(native_id, bool)
        and snapshot.get("active_experiment_id") == native_id
        and snapshot.get("experiment_status") == expected_status
        and snapshot.get("experiment_rollout_enabled")
        is (expected_status in {"running", "paused"})
        and mapping_ok
        and state_mapping_ok
    )
    local_status = "draft" if kind == "start_experiment" else "running"
    verified_creation = any(
        item.state == "verified"
        and item.kind == "create_experiment"
        and item.proposal.get("experiment_id") == str(experiment.id)
        and (item.execution or {}).get("verified") is True
        for item in session.scalars(
            select(Operation).where(Operation.environment_id == environment.id)
        )
    )
    checks = [
        _check(
            "verified_creation",
            verified_creation,
            "Experiment creation was verified by a prior approved operation"
            if verified_creation
            else "A verified native create operation is required",
        ),
        _check(
            "experiment_binding",
            experiment.status == local_status and native_matches,
            "Verified native experiment ID, status, and treatment mapping match"
            if experiment.status == local_status and native_matches
            else "Experiment requires a verified native ID, expected state, and treatment mapping",
        ),
    ]
    if kind == "pause_experiment":
        checks.append(
            _check(
                "pause_preserves_allocation",
                isinstance(snapshot.get("allocations"), dict),
                "Current allocation snapshot is available for pause readback"
                if isinstance(snapshot.get("allocations"), dict)
                else "Current allocation snapshot is unavailable",
            )
        )
    return checks


def _read_state(
    flagsmith: FlagsmithOperations, binding: EnvironmentBinding
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        value = flagsmith.get_state(binding)
    except Exception:
        return None, "Flagsmith state could not be read"
    if not isinstance(value, dict):
        return None, "Flagsmith state response is invalid"
    return value, None


def _lock_execution_scope(
    session: Session, operation_id: UUID, environment_id: UUID
) -> tuple[Environment | None, Operation | None]:
    environment = session.scalar(
        select(Environment)
        .where(Environment.id == environment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    operation = session.scalar(
        select(Operation)
        .where(Operation.id == operation_id, Operation.environment_id == environment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return environment, operation


def _operation_checks(
    session: Session,
    environment: Environment,
    rules: dict[str, Any],
    proposal: dict[str, Any],
    snapshot: dict[str, Any],
) -> list[dict[str, Any]]:
    kind = proposal["kind"]
    if kind == "rollout":
        return rollout_checks(
            session,
            environment,
            rules,
            snapshot,
            UUID(proposal["candidate_release_id"]),
            proposal["percentage"],
        )
    if kind == "rollback":
        _, checks = rollback_checks(
            session,
            environment,
            rules,
            UUID(proposal["snapshot_operation_id"]),
        )
        no_active_experiment = snapshot.get("active_experiment_id") is None
        checks.append(
            _check(
                "no_active_experiment",
                no_active_experiment,
                "No native experiment locks snapshot restore"
                if no_active_experiment
                else (
                    "Pause is not rollback; native experiment must be reconciled "
                    "before snapshot restore"
                ),
            )
        )
        return checks
    return _experiment_checks(session, environment, rules, snapshot, proposal)


def propose_operation(
    session: Session,
    environment_id: UUID,
    client_proposal: dict[str, Any],
    idempotency_key: str,
    flagsmith: FlagsmithOperations,
) -> Operation:
    environment = session.scalar(
        select(Environment).where(Environment.id == environment_id).with_for_update()
    )
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")

    kind = client_proposal["kind"]
    executing = session.scalar(
        select(Operation.id)
        .where(Operation.environment_id == environment.id, Operation.state == "executing")
        .limit(1)
    )
    if executing is not None:
        raise ApiError(409, "operation_in_progress", "Another operation is executing")
    unresolved = session.scalar(
        select(Operation.id)
        .where(
            Operation.environment_id == environment.id,
            Operation.state == "needs_reconciliation",
        )
        .limit(1)
    )
    if unresolved is not None and kind != "rollback":
        raise ApiError(
            409,
            "operation_reconciliation_required",
            "A verified rollback is required before proposing another mutation",
        )
    request_hash = canonical_hash(client_proposal)
    existing = session.scalar(
        select(Operation).where(
            Operation.environment_id == environment.id,
            Operation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if canonical_hash(_client_proposal(existing.proposal)) != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used for another request"
            )
        return existing

    binding = _binding(session, environment)
    policy_revision, rules = policy_snapshot(session, environment)
    snapshot, read_error = _read_state(flagsmith, binding)
    stored_proposal = dict(client_proposal)
    checks: list[dict[str, Any]] = [
        _check(
            "fresh_upstream_snapshot",
            snapshot is not None,
            "Fresh Flagsmith snapshot captured"
            if snapshot is not None
            else read_error or "Flagsmith state unavailable",
        )
    ]
    if snapshot is not None:
        environment.observed_state = snapshot
        environment.observed_at = datetime.now(UTC)
        if kind == "rollback":
            target, target_checks = rollback_checks(
                session,
                environment,
                rules,
                UUID(client_proposal["snapshot_operation_id"]),
            )
            if target is not None and target.state == "verified" and target.snapshot is not None:
                stored_proposal["restore_snapshot"] = target.snapshot
                before_stable = (target.execution or {}).get("before_stable_release_id")
                stored_proposal["restore_stable_release_id"] = before_stable or target.snapshot.get(
                    "stable_release_id"
                )
        elif kind == "create_experiment":
            experiment = _experiment(session, environment, UUID(client_proposal["experiment_id"]))
            if experiment is not None:
                expected_direction = getattr(experiment, "expected_direction", None)
                snapshot_for_adapter = {
                    "experiment_id": str(experiment.id),
                    "name": f"heimdall-{experiment.id}",
                    "hypothesis": experiment.hypothesis,
                    "primary_metric": experiment.primary_metric,
                    "expected_direction": expected_direction,
                    "control_release_id": str(experiment.control_release_id),
                    "treatment_release_id": str(experiment.treatment_release_id),
                    "treatment_key": client_proposal["treatment_key"],
                }
                prepare = getattr(flagsmith, "prepare_experiment", None)
                if callable(prepare):
                    try:
                        native_plan = prepare(binding, snapshot_for_adapter)
                    except Exception:
                        checks.append(
                            _check(
                                "native_preparation",
                                False,
                                "Flagsmith could not verify native experiment prerequisites",
                            )
                        )
                    else:
                        stored_proposal["native_plan"] = native_plan
                        checks.append(
                            _check(
                                "native_preparation",
                                _native_plan_valid(
                                    native_plan, experiment, client_proposal["treatment_key"]
                                ),
                                "Flagsmith returned a verified pinned native plan"
                                if _native_plan_valid(
                                    native_plan, experiment, client_proposal["treatment_key"]
                                )
                                else "Flagsmith native plan did not match the required contract",
                            )
                        )
                else:
                    checks.append(
                        _check(
                            "native_preparation",
                            False,
                            "Native experiment preparation is not configured",
                        )
                    )

        checks.extend(_operation_checks(session, environment, rules, stored_proposal, snapshot))
    if read_error is not None:
        snapshot = None

    state = "proposed" if all(check["passed"] for check in checks) else "blocked"
    operation = Operation(
        environment_id=environment.id,
        kind=kind,
        proposal=stored_proposal,
        proposal_hash=_proposal_hash(
            stored_proposal,
            snapshot,
            environment.revision,
            policy_revision,
            checks,
        ),
        expected_revision=environment.revision,
        policy_revision=policy_revision,
        snapshot=snapshot,
        checks=checks,
        state=state,
        idempotency_key=idempotency_key,
    )
    session.add(operation)
    session.flush()
    _audit(
        session,
        environment,
        "operator",
        "operation_proposed",
        operation,
        after={"state": state, "proposal_hash": operation.proposal_hash},
        evidence={"checks": checks, "snapshot": snapshot},
    )
    session.flush()
    return operation


def _fresh_checks(
    session: Session,
    environment: Environment,
    operation: Operation,
    state: dict[str, Any],
    policy_revision: int,
    rules: dict[str, Any],
) -> list[dict[str, Any]]:
    checks = _operation_checks(session, environment, rules, operation.proposal, state)
    if operation.kind == "create_experiment":
        experiment = _experiment(session, environment, UUID(operation.proposal["experiment_id"]))
        checks.append(
            _check(
                "native_plan_integrity",
                experiment is not None
                and _native_plan_valid(
                    operation.proposal.get("native_plan"),
                    experiment,
                    operation.proposal.get("treatment_key", ""),
                ),
                "Pinned native plan still matches the experiment"
                if experiment is not None
                and _native_plan_valid(
                    operation.proposal.get("native_plan"),
                    experiment,
                    operation.proposal.get("treatment_key", ""),
                )
                else "Pinned native plan no longer matches the experiment",
            )
        )
    checks.append(
        _check(
            "policy_revision",
            policy_revision == operation.policy_revision,
            "Policy revision is unchanged"
            if policy_revision == operation.policy_revision
            else "Policy changed after proposal; create a new operation",
        )
    )
    return checks


def _expire_operation(
    session: Session,
    environment: Environment,
    operation: Operation,
    actor: str,
    checks: list[dict[str, Any]],
    message: str,
    before_state: str = "proposed",
) -> None:
    operation.state = "expired"
    operation.checks = checks
    operation.error = message
    _audit(
        session,
        environment,
        actor,
        "operation_expired",
        operation,
        before={"state": before_state},
        after={"state": "expired"},
        evidence={"checks": checks},
    )
    session.commit()


def _state_matches_rollout(
    state: dict[str, Any], stable_release_id: UUID, candidate_release_id: UUID, percentage: int
) -> bool:
    allocations = state.get("allocations")
    if not isinstance(allocations, dict):
        return False
    expected = {
        str(stable_release_id): 100 - percentage,
        str(candidate_release_id): percentage,
    }
    normalized = {str(key): value for key, value in allocations.items() if value != 0}
    expected = {key: value for key, value in expected.items() if value != 0}
    return normalized == expected and sum(allocations.values()) == 100


def _experiment_readback_matches(
    operation: Operation, experiment: Experiment, state: dict[str, Any], expected_status: str
) -> bool:
    binding = operation.proposal.get("native_plan", {}).get("binding", {})
    native_id = experiment.flagsmith_experiment_id
    if operation.kind != "create_experiment":
        native_id = experiment.flagsmith_experiment_id
    if operation.kind == "create_experiment":
        native_id = (operation.execution or {}).get("flagsmith_experiment_id")
    local_variations = experiment.flagsmith_variations
    local_key = (
        local_variations[0].get("key")
        if isinstance(local_variations, list)
        and len(local_variations) == 1
        and isinstance(local_variations[0], dict)
        else None
    )
    variation_key = (
        binding.get("treatment_key") or operation.proposal.get("treatment_key") or local_key
    )
    treatment_release_id = str(experiment.treatment_release_id)
    native_variations = state.get("variations")
    return (
        state.get("active_experiment_id") == native_id
        and state.get("experiment_status") == expected_status
        and state.get("experiment_rollout_enabled")
        is (expected_status in {"running", "paused"})
        and isinstance(native_variations, list)
        and any(
            isinstance(item, dict)
            and item.get("key") == variation_key
            and item.get("release_id") == treatment_release_id
            for item in native_variations
        )
    )


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _create_result_valid(result: dict[str, Any], plan_binding: dict[str, Any]) -> bool:
    expected_variations = [
        {
            "key": plan_binding["treatment_key"],
            "release_id": plan_binding["treatment_release_id"],
        }
    ]
    return (
        result.get("verified") is True
        and result.get("reconciliation_required") is False
        and _positive_int(result.get("flagsmith_experiment_id"))
        and result.get("status") == "created"
        and result.get("rollout_enabled") is False
        and _positive_int(result.get("flagsmith_metric_id"))
        and result.get("metric_key") == plan_binding["primary_metric"]
        and result.get("variations") == expected_variations
    )


def _execute(
    session: Session,
    operation: Operation,
    environment: Environment,
    flagsmith: FlagsmithOperations,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None, bool]:
    binding = _binding(session, environment)
    proposal = operation.proposal
    try:
        if operation.kind == "rollout":
            candidate = UUID(proposal["candidate_release_id"])
            percentage = proposal["percentage"]
            flagsmith.set_allocation(binding, candidate, percentage)
            after = flagsmith.get_state(binding)
            if environment.stable_release_id is None or not _state_matches_rollout(
                after, environment.stable_release_id, candidate, percentage
            ):
                return None, after, "Flagsmith rollout readback did not match the proposal", True
            return after, after, None, True

        if operation.kind == "rollback":
            target_snapshot = proposal.get("restore_snapshot")
            if not isinstance(target_snapshot, dict):
                raise UnsupportedOperation("Rollback snapshot is unavailable")
            restore_stable_text = proposal.get("restore_stable_release_id")
            restore_stable = UUID(restore_stable_text) if restore_stable_text else None
            rollback_binding = EnvironmentBinding(
                id=binding.id,
                agent_slug=binding.agent_slug,
                name=binding.name,
                flagsmith_project_id=binding.flagsmith_project_id,
                environment_key_ref=binding.environment_key_ref,
                flag_name=binding.flag_name,
                stable_release_id=restore_stable,
            )
            flagsmith.restore_snapshot(rollback_binding, target_snapshot)
            after = flagsmith.get_state(rollback_binding)
            if canonical_hash(after) != canonical_hash(target_snapshot):
                return (
                    None,
                    after,
                    "Flagsmith rollback readback did not match the stored snapshot",
                    True,
                )
            environment.stable_release_id = restore_stable
            return after, after, None, True

        experiment = _experiment(session, environment, UUID(proposal["experiment_id"]))
        if experiment is None:
            raise UnsupportedOperation("Experiment is no longer bound to this environment")

        if operation.kind == "create_experiment":
            result = flagsmith.create_experiment(binding, proposal["native_plan"])
            operation.execution = {**(operation.execution or {}), **result}
            native_id = result.get("flagsmith_experiment_id")
            if isinstance(native_id, int) and not isinstance(native_id, bool) and native_id > 0:
                experiment.flagsmith_experiment_id = native_id
            if not _create_result_valid(result, proposal["native_plan"]["binding"]):
                experiment.status = "failed"
                return None, None, "Native experiment creation requires reconciliation", True
            experiment.flagsmith_metric_id = result["flagsmith_metric_id"]
            experiment.flagsmith_metric_key = result["metric_key"]
            experiment.flagsmith_variations = result["variations"]
            after = flagsmith.get_state(binding)
            if not _experiment_readback_matches(operation, experiment, after, "created"):
                return (
                    None,
                    after,
                    "Native experiment readback did not match the approved plan",
                    True,
                )
            return result, after, None, True

        native_id = experiment.flagsmith_experiment_id
        if native_id is None:
            raise UnsupportedOperation("Native experiment ID is unavailable")
        if operation.kind == "start_experiment":
            result = flagsmith.start_experiment(binding, native_id)
            after = flagsmith.get_state(binding)
            if (
                result.get("flagsmith_experiment_id") != native_id
                or result.get("status") != "running"
                or result.get("rollout_enabled") is not True
                or not _experiment_readback_matches(operation, experiment, after, "running")
            ):
                return result, after, "Native experiment start readback did not match", True
            experiment.status = "running"
            return result, after, None, True

        if operation.kind == "pause_experiment":
            prior_allocations = (
                operation.snapshot.get("allocations") if operation.snapshot else None
            )
            result = flagsmith.pause_experiment(binding, native_id)
            after = flagsmith.get_state(binding)
            if (
                result.get("status") != "paused"
                or result.get("flagsmith_experiment_id") != native_id
                or result.get("rollout_enabled") is not True
                or result.get("rollout_override_retained") is not True
                or not _experiment_readback_matches(operation, experiment, after, "paused")
                or after.get("allocations") != prior_allocations
            ):
                return (
                    result,
                    after,
                    "Native experiment pause readback did not preserve the allocation",
                    True,
                )
            experiment.status = "paused"
            return result, after, None, True

        raise UnsupportedOperation("Operation kind is unsupported")
    except UnsupportedOperation:
        return None, None, "Configured Flagsmith adapter does not support this mutation", False
    except Exception:
        return None, None, "Upstream mutation could not be verified", True


def approve_operation(
    session: Session,
    operation_id: UUID,
    proposal_hash: str,
    confirm: bool,
    idempotency_key: str,
    actor: str,
    flagsmith: FlagsmithOperations,
) -> Operation:
    operation = get_operation(session, operation_id)
    environment = session.scalar(
        select(Environment).where(Environment.id == operation.environment_id).with_for_update()
    )
    operation = session.scalar(
        select(Operation).where(Operation.id == operation_id).with_for_update()
    )
    if operation is None or environment is None:
        raise ApiError(404, "operation_not_found", "Operation not found")

    other_execution = session.scalar(
        select(Operation.id)
        .where(
            Operation.environment_id == environment.id,
            Operation.state == "executing",
            Operation.id != operation.id,
        )
        .limit(1)
    )
    if other_execution is not None:
        raise ApiError(409, "operation_in_progress", "Another operation is executing")
    unresolved = session.scalar(
        select(Operation.id)
        .where(
            Operation.environment_id == environment.id,
            Operation.state == "needs_reconciliation",
            Operation.id != operation.id,
        )
        .limit(1)
    )
    if unresolved is not None and operation.kind != "rollback":
        raise ApiError(
            409,
            "operation_reconciliation_required",
            "A verified rollback is required before another mutation",
        )

    request_hash = canonical_hash({"proposal_hash": proposal_hash, "confirm": confirm})
    if operation.approval_idempotency_key == idempotency_key:
        if operation.approval_request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used for another request"
            )
        return operation
    if proposal_hash != operation.proposal_hash or not confirm:
        raise ApiError(
            409, "proposal_hash_mismatch", "Approval must confirm the exact proposal hash"
        )
    if operation.state in {"approved", "executing", "verified", "failed", "needs_reconciliation"}:
        return operation
    if operation.state != "proposed":
        raise ApiError(409, "operation_not_approvable", "Only a proposed operation can be approved")

    expected_hash = _proposal_hash(
        operation.proposal,
        operation.snapshot,
        operation.expected_revision,
        operation.policy_revision,
        operation.checks,
    )
    if expected_hash != operation.proposal_hash:
        raise ApiError(
            409, "operation_integrity_error", "Stored operation proposal hash is invalid"
        )

    policy_revision, rules = policy_snapshot(session, environment)
    binding = _binding(session, environment)
    state, read_error = _read_state(flagsmith, binding)
    if state is None:
        operation.state = "blocked"
        operation.checks = [
            _check("fresh_upstream_snapshot", False, read_error or "Flagsmith state unavailable")
        ]
        operation.error = "Fresh Flagsmith state is required for approval"
        _audit(
            session,
            environment,
            actor,
            "operation_blocked",
            operation,
            before={"state": "proposed"},
            after={"state": "blocked"},
            evidence={"checks": operation.checks},
        )
        session.commit()
        return operation

    checks = _fresh_checks(session, environment, operation, state, policy_revision, rules)
    if environment.revision != operation.expected_revision:
        checks.append(
            _check(
                "environment_revision",
                False,
                "Environment revision changed after proposal; create a new operation",
            )
        )
    else:
        checks.append(_check("environment_revision", True, "Environment revision is unchanged"))
    if canonical_hash(state) != canonical_hash(operation.snapshot):
        checks.append(_check("upstream_snapshot", False, "Flagsmith state changed after proposal"))
    else:
        checks.append(
            _check("upstream_snapshot", True, "Flagsmith state matches the proposal snapshot")
        )

    if _policy_check_signature(operation.checks) != _policy_check_signature(checks):
        checks.append(_check("policy_evidence", False, "Policy evidence changed after proposal"))
    else:
        checks.append(_check("policy_evidence", True, "Policy evidence matches the proposal"))

    stale = (
        environment.revision != operation.expected_revision
        or policy_revision != operation.policy_revision
        or canonical_hash(state) != canonical_hash(operation.snapshot)
        or _policy_check_signature(operation.checks) != _policy_check_signature(checks)
    )
    if stale:
        _expire_operation(
            session,
            environment,
            operation,
            actor,
            checks,
            "Environment, policy, or Flagsmith state changed after proposal",
        )
        raise ApiError(
            409,
            "operation_stale",
            "Environment, policy, or Flagsmith state changed; create a new proposal",
            {"operation_id": str(operation.id), "state": operation.state},
        )

    if not all(check["passed"] for check in checks):
        operation.state = "blocked"
        operation.checks = checks
        operation.error = "A required policy or upstream check failed"
        _audit(
            session,
            environment,
            actor,
            "operation_blocked",
            operation,
            before={"state": "proposed"},
            after={"state": "blocked"},
            evidence={"checks": checks},
        )
        session.commit()
        return operation

    operation.checks = checks
    operation.approval_idempotency_key = idempotency_key
    operation.approval_request_hash = request_hash
    operation.approved_by = actor
    operation.approved_at = datetime.now(UTC)
    operation.state = "executing"
    operation.error = None
    _audit(
        session,
        environment,
        actor,
        "operation_approved",
        operation,
        before={"state": "proposed"},
        after={"state": "executing"},
        evidence={"proposal_hash": operation.proposal_hash},
    )
    session.commit()

    environment, operation = _lock_execution_scope(session, operation.id, operation.environment_id)
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")
    if operation is None:
        raise ApiError(404, "operation_not_found", "Operation not found")
    if operation.state != "executing":
        session.rollback()
        return get_operation(session, operation_id)

    post_policy_revision, post_rules = policy_snapshot(session, environment)
    post_binding = _binding(session, environment)
    post_state, post_read_error = _read_state(flagsmith, post_binding)
    if post_state is None:
        post_checks = [
            _check(
                "pre_execution_readback",
                False,
                post_read_error or "Fresh Flagsmith state is unavailable",
            )
        ]
    else:
        post_checks = _fresh_checks(
            session,
            environment,
            operation,
            post_state,
            post_policy_revision,
            post_rules,
        )
        post_checks.extend(
            [
                _check(
                    "environment_revision",
                    environment.revision == operation.expected_revision,
                    "Environment revision is unchanged"
                    if environment.revision == operation.expected_revision
                    else "Environment revision changed before execution",
                ),
                _check(
                    "upstream_snapshot",
                    canonical_hash(post_state) == canonical_hash(operation.snapshot),
                    "Flagsmith state matches the approved snapshot"
                    if canonical_hash(post_state) == canonical_hash(operation.snapshot)
                    else "Flagsmith state changed before execution",
                ),
                _check(
                    "policy_evidence",
                    _policy_check_signature(operation.checks)
                    == _policy_check_signature(post_checks),
                    "Policy evidence matches the approved proposal"
                    if _policy_check_signature(operation.checks)
                    == _policy_check_signature(post_checks)
                    else "Policy evidence changed before execution",
                ),
            ]
        )

    pre_execution_stale = (
        post_state is None
        or environment.revision != operation.expected_revision
        or post_policy_revision != operation.policy_revision
        or canonical_hash(post_state) != canonical_hash(operation.snapshot)
        or _policy_check_signature(operation.checks) != _policy_check_signature(post_checks)
        or not all(check["passed"] for check in post_checks)
    )
    if pre_execution_stale:
        operation.execution = {
            **(operation.execution or {}),
            "attempted": False,
            "verified": False,
            "pre_execution_readback": post_state,
            "pre_execution_error": post_read_error,
        }
        _expire_operation(
            session,
            environment,
            operation,
            actor,
            post_checks,
            "Approval became stale before upstream execution",
            before_state="executing",
        )
        return operation

    before_stable = str(environment.stable_release_id) if environment.stable_release_id else None
    execution, after, error, mutation_attempted = _execute(
        session, operation, environment, flagsmith
    )
    if error is not None:
        operation.state = "needs_reconciliation" if mutation_attempted else "failed"
        operation.error = error
        operation.execution = {
            **(operation.execution or {}),
            "attempted": mutation_attempted,
            "verified": False,
            "error": error,
        }
        operation.executed_at = datetime.now(UTC)
        _audit(
            session,
            environment,
            actor,
            "operation_execution_failed",
            operation,
            before=operation.snapshot,
            after=after,
            evidence={"error": error, "attempted": mutation_attempted},
        )
        session.commit()
        return operation

    operation.state = "verified"
    operation.error = None
    operation.executed_at = datetime.now(UTC)
    if operation.kind == "create_experiment":
        operation.execution = {
            **(operation.execution or {}),
            **(execution or {}),
            "attempted": True,
            "verified": True,
        }
    else:
        operation.execution = {
            "attempted": True,
            "verified": True,
            "before_stable_release_id": before_stable,
            "after_stable_release_id": str(environment.stable_release_id)
            if environment.stable_release_id
            else None,
            "result": execution,
        }
    if after is not None:
        environment.observed_state = after
        environment.observed_at = datetime.now(UTC)
        environment.revision += 1
    if operation.kind == "rollback":
        unresolved_operations = session.scalars(
            select(Operation).where(
                Operation.environment_id == environment.id,
                Operation.state == "needs_reconciliation",
                Operation.id != operation.id,
            )
        )
        for unresolved_operation in unresolved_operations:
            unresolved_operation.state = "failed"
            unresolved_operation.error = "Partial mutation reconciled by verified rollback"
            unresolved_operation.execution = {
                **(unresolved_operation.execution or {}),
                "reconciled_by": str(operation.id),
            }
            _audit(
                session,
                environment,
                actor,
                "operation_reconciled",
                unresolved_operation,
                before={"state": "needs_reconciliation"},
                after={"state": "failed"},
                evidence={
                    "rollback_operation_id": str(operation.id),
                    "verified_snapshot": operation.execution,
                },
            )
    _audit(
        session,
        environment,
        actor,
        "operation_verified",
        operation,
        before=operation.snapshot,
        after=after,
        evidence={"proposal_hash": operation.proposal_hash, "execution": operation.execution},
    )
    session.commit()
    return operation


def reconcile_orphan_execution(
    session: Session,
    operation_id: UUID,
    confirm: bool,
    idempotency_key: str,
    actor: str,
    flagsmith: FlagsmithOperations,
) -> Operation:
    initial = get_operation(session, operation_id)
    environment, operation = _lock_execution_scope(session, operation_id, initial.environment_id)
    if environment is None or operation is None:
        raise ApiError(404, "operation_not_found", "Operation not found")

    request_hash = canonical_hash({"confirm": confirm})
    idempotency_key_hash = canonical_hash({"idempotency_key": idempotency_key})
    execution = dict(operation.execution or {})
    previous = execution.get("orphan_reconciliation")
    if isinstance(previous, dict):
        if previous.get("idempotency_key_hash") == idempotency_key_hash:
            if previous.get("request_hash") != request_hash:
                raise ApiError(
                    409,
                    "idempotency_conflict",
                    "Idempotency-Key was used for another reconciliation request",
                )
            return operation
        raise ApiError(
            409,
            "operation_already_reconciled",
            "An orphan execution reconciliation is already recorded",
        )
    if operation.state != "executing":
        raise ApiError(
            409,
            "operation_not_reconcilable",
            "Only an interrupted executing operation can be reconciled",
        )
    if not confirm:
        raise ApiError(422, "reconciliation_confirmation_required", "Confirm reconciliation")

    binding = _binding(session, environment)
    readback, read_error = _read_state(flagsmith, binding)
    observed_at = datetime.now(UTC)
    reconciliation = {
        "idempotency_key_hash": idempotency_key_hash,
        "request_hash": request_hash,
        "fresh_readback": readback,
        "readback_hash": canonical_hash(readback) if readback is not None else None,
        "read_error": read_error,
        "mutation_replayed": False,
        "recorded_at": isoformat(observed_at),
    }
    operation.state = "needs_reconciliation"
    operation.error = (
        "Executing operation was interrupted; verify with a separate approved rollback"
    )
    operation.checks = [
        *(operation.checks or []),
        _check(
            "orphan_execution",
            False,
            "Execution outcome is unknown; no mutation was retried",
        ),
        _check(
            "fresh_readback",
            readback is not None,
            "Fresh Flagsmith state was captured"
            if readback is not None
            else read_error or "Fresh Flagsmith state is unavailable",
        ),
    ]
    operation.execution = {**execution, "orphan_reconciliation": reconciliation}
    if readback is not None:
        if canonical_hash(readback) != canonical_hash(environment.observed_state):
            environment.revision += 1
        environment.observed_state = readback
        environment.observed_at = observed_at
    _audit(
        session,
        environment,
        actor,
        "operation_reconciliation_required",
        operation,
        before={"state": "executing", "snapshot": operation.snapshot},
        after={"state": "needs_reconciliation", "readback": readback},
        evidence={
            "proposal_hash": operation.proposal_hash,
            "readback_hash": reconciliation["readback_hash"],
            "read_error": read_error,
            "mutation_replayed": False,
        },
    )
    session.commit()
    return operation


def reconcile_native_create(
    session: Session,
    operation_id: UUID,
    confirm: bool,
    idempotency_key: str,
    actor: str,
    flagsmith: FlagsmithOperations,
) -> Operation:
    initial = get_operation(session, operation_id)
    environment, operation = _lock_execution_scope(session, operation_id, initial.environment_id)
    if environment is None or operation is None:
        raise ApiError(404, "operation_not_found", "Operation not found")

    request_hash = canonical_hash({"confirm": confirm})
    idempotency_key_hash = canonical_hash({"idempotency_key": idempotency_key})
    execution = dict(operation.execution or {})
    previous = execution.get("create_reconciliation")
    if isinstance(previous, dict) and previous.get("idempotency_key_hash") == idempotency_key_hash:
        if previous.get("request_hash") != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "Idempotency-Key was used for another reconciliation request",
            )
        return operation
    native_id = execution.get("flagsmith_experiment_id")
    if (
        operation.kind != "create_experiment"
        or operation.state != "needs_reconciliation"
        or not _positive_int(native_id)
    ):
        raise ApiError(
            409,
            "operation_not_reconcilable",
            "Only a created native experiment awaiting reconciliation can be verified",
        )
    if not confirm:
        raise ApiError(422, "reconciliation_confirmation_required", "Confirm reconciliation")
    experiment = _experiment(session, environment, UUID(operation.proposal["experiment_id"]))
    if experiment is None:
        raise ApiError(409, "operation_not_reconcilable", "Experiment is no longer bound")

    binding = _binding(session, environment)
    plan = operation.proposal["native_plan"]
    result: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    read_error: str | None = None
    try:
        result = flagsmith.verify_created_experiment(binding, plan, native_id)
        after = flagsmith.get_state(binding)
    except Exception:
        read_error = "Fresh native experiment readback is unavailable"
    verified = (
        result is not None
        and after is not None
        and result.get("flagsmith_experiment_id") == native_id
        and _create_result_valid(result, plan["binding"])
    )
    if verified:
        experiment.flagsmith_experiment_id = native_id
        experiment.flagsmith_metric_id = result["flagsmith_metric_id"]
        experiment.flagsmith_metric_key = result["metric_key"]
        experiment.flagsmith_variations = result["variations"]
        verified = _experiment_readback_matches(operation, experiment, after, "created")
    recorded_at = datetime.now(UTC)
    reconciliation = {
        "idempotency_key_hash": idempotency_key_hash,
        "request_hash": request_hash,
        "readback": result,
        "readback_hash": canonical_hash(result) if result is not None else None,
        "read_error": read_error,
        "verified": verified,
        "mutation_replayed": False,
        "recorded_at": isoformat(recorded_at),
    }
    before_state = operation.state
    if verified:
        operation.state = "verified"
        operation.error = None
        operation.execution = {
            **execution,
            **result,
            "attempted": True,
            "verified": True,
            "create_reconciliation": reconciliation,
        }
        if experiment.status == "failed":
            experiment.status = "draft"
        environment.observed_state = after
        environment.observed_at = recorded_at
        environment.revision += 1
    else:
        operation.execution = {**execution, "create_reconciliation": reconciliation}
    _audit(
        session,
        environment,
        actor,
        "operation_reconciled" if verified else "operation_reconciliation_required",
        operation,
        before={"state": before_state},
        after={"state": operation.state, "readback": result},
        evidence={
            "proposal_hash": operation.proposal_hash,
            "readback_hash": reconciliation["readback_hash"],
            "read_error": read_error,
            "mutation_replayed": False,
        },
    )
    session.commit()
    return operation


def reject_operation(
    session: Session,
    operation_id: UUID,
    reason: str,
    idempotency_key: str,
    actor: str,
) -> Operation:
    operation = get_operation(session, operation_id)
    environment = session.scalar(
        select(Environment).where(Environment.id == operation.environment_id).with_for_update()
    )
    operation = session.scalar(
        select(Operation).where(Operation.id == operation_id).with_for_update()
    )
    if environment is None:
        raise ApiError(404, "operation_not_found", "Operation not found")
    request_hash = canonical_hash({"reason": reason})
    if operation.rejection_idempotency_key == idempotency_key:
        if operation.rejection_request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used for another request"
            )
        return operation
    if operation.state not in {"proposed", "blocked"}:
        raise ApiError(409, "operation_not_rejectable", "Only a pending operation can be rejected")
    operation.rejection_idempotency_key = idempotency_key
    operation.rejection_request_hash = request_hash
    operation.state = "rejected"
    operation.error = reason
    _audit(
        session,
        environment,
        actor,
        "operation_rejected",
        operation,
        before={"state": operation.state},
        after={"state": "rejected"},
        evidence={"reason": reason, "proposal_hash": operation.proposal_hash},
    )
    session.commit()
    return operation
