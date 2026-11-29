from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Environment, Experiment, Job, Operation, Policy, Release, Run
from app.schemas import PolicyRules
from app.services.common import canonical_hash, isoformat


def default_policy_rules() -> dict[str, Any]:
    return PolicyRules().model_dump(mode="json")


def current_policy(session: Session, environment: Environment) -> Policy | None:
    return session.scalar(
        select(Policy)
        .where(Policy.environment_id == environment.id)
        .order_by(Policy.revision.desc())
        .limit(1)
    )


def policy_snapshot(session: Session, environment: Environment) -> tuple[int, dict[str, Any]]:
    policy = current_policy(session, environment)
    return (policy.revision, policy.rules) if policy else (0, default_policy_rules())


def serialize_policy(policy: Policy) -> dict[str, Any]:
    return {
        "environment_id": str(policy.environment_id),
        "revision": policy.revision,
        "rules": policy.rules,
        "created_at": isoformat(policy.created_at),
    }


def update_policy(
    session: Session, environment_id: UUID, rules: PolicyRules, idempotency_key: str
) -> Policy:
    environment = session.scalar(
        select(Environment).where(Environment.id == environment_id).with_for_update()
    )
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")

    executing = session.scalar(
        select(Operation.id)
        .where(Operation.environment_id == environment_id, Operation.state == "executing")
        .limit(1)
    )
    if executing is not None:
        raise ApiError(
            409,
            "operation_in_progress",
            "Policy cannot change while an operation is executing",
        )

    normalized = rules.model_dump(mode="json")
    request_hash = canonical_hash({"rules": normalized})
    prior = session.scalar(
        select(Policy).where(
            Policy.environment_id == environment_id,
            Policy.idempotency_key == idempotency_key,
        )
    )
    if prior is not None:
        if prior.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used for another request"
            )
        return prior

    current = current_policy(session, environment)
    policy = Policy(
        environment_id=environment.id,
        revision=current.revision + 1 if current else 1,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        rules=normalized,
    )
    session.add(policy)
    session.flush()
    return policy


def _check(rule: str, passed: bool, message: str) -> dict[str, Any]:
    return {"rule": rule, "passed": passed, "message": message}


def release_checks(
    session: Session,
    environment: Environment,
    rules: dict[str, Any],
    candidate_release_id: UUID,
) -> tuple[Release | None, list[dict[str, Any]]]:
    release = session.get(Release, candidate_release_id)
    if release is None:
        return None, [_check("release_binding", False, "Candidate release does not exist")]

    checks = [
        _check(
            "release_binding",
            release.agent_id == environment.agent_id,
            "Candidate release belongs to this agent"
            if release.agent_id == environment.agent_id
            else "Candidate release belongs to another agent",
        )
    ]
    manifest = release.manifest
    model = manifest.get("model", {}) if isinstance(manifest, dict) else {}
    harness = manifest.get("harness", {}) if isinstance(manifest, dict) else {}
    tools = manifest.get("tools", []) if isinstance(manifest, dict) else []
    profile = model.get("profile") if isinstance(model, dict) else None
    checks.append(
        _check(
            "allowed_model_profile",
            isinstance(profile, str) and profile in rules.get("allowed_model_profiles", []),
            "Model profile is allowed"
            if isinstance(profile, str) and profile in rules.get("allowed_model_profiles", [])
            else "Model profile is not allowed",
        )
    )
    allowed_tools = set(rules.get("allowed_tools", []))
    valid_tools = isinstance(tools, list) and all(
        isinstance(tool, str) and tool in allowed_tools for tool in tools
    )
    checks.append(
        _check(
            "allowed_tools",
            valid_tools,
            "Release tools are allowed" if valid_tools else "Release uses an unauthorized tool",
        )
    )
    max_tokens = harness.get("max_total_tokens") if isinstance(harness, dict) else None
    valid_tokens = isinstance(max_tokens, int) and not isinstance(max_tokens, bool)
    valid_tokens = valid_tokens and max_tokens <= rules.get("max_total_tokens_per_run", 0)
    checks.append(
        _check(
            "max_total_tokens_per_run",
            bool(valid_tokens),
            "Release token limit is within policy"
            if valid_tokens
            else "Release token limit exceeds policy or is invalid",
        )
    )
    return release, checks


def _trusted_job_evidence(
    session: Session, environment: Environment, candidate_release_id: UUID, rules: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """Count only completed worker jobs and their persisted runs, never API claims."""
    experiments = session.scalars(
        select(Experiment)
        .where(
            Experiment.environment_id == environment.id,
            Experiment.agent_id == environment.agent_id,
            Experiment.treatment_release_id == candidate_release_id,
        )
        .order_by(Experiment.created_at.desc(), Experiment.id.desc())
    )
    minimum = max(1, rules.get("min_evaluated_runs_per_arm", 0))
    for experiment in experiments:
        jobs = session.scalars(
            select(Job)
            .where(Job.experiment_id == experiment.id, Job.status == "completed")
            .order_by(Job.ended_at.desc(), Job.created_at.desc(), Job.id.desc())
        )
        for job in jobs:
            rows = session.scalars(
                select(Run).where(Run.job_id == job.id, Run.experiment_id == experiment.id)
            )
            control = []
            candidate = []
            for run in rows:
                if run.release_id not in {
                    experiment.control_release_id,
                    experiment.treatment_release_id,
                }:
                    continue
                source = run.assignment.get("source") if isinstance(run.assignment, dict) else None
                if job.mode == "online" and source != "experiment":
                    continue
                if job.mode == "offline" and source != "offline":
                    continue
                if run.release_id == experiment.control_release_id:
                    control.append(run.success is True)
                elif run.release_id == experiment.treatment_release_id:
                    candidate.append(run.success is True)
            if len(control) >= minimum and len(candidate) >= minimum:
                return (
                    {
                        "job_id": str(job.id),
                        "control_n": len(control),
                        "candidate_n": len(candidate),
                        "control_rate": sum(control) / len(control),
                        "candidate_rate": sum(candidate) / len(candidate),
                    },
                    "Evaluation evidence comes from a completed worker job",
                )
    return None, "No completed worker job has enough persisted runs in both arms"


def rollout_checks(
    session: Session,
    environment: Environment,
    rules: dict[str, Any],
    snapshot: dict[str, Any],
    candidate_release_id: UUID,
    percentage: int,
) -> list[dict[str, Any]]:
    _, checks = release_checks(session, environment, rules, candidate_release_id)
    allocations = snapshot.get("allocations", {}) if isinstance(snapshot, dict) else {}
    current = allocations.get(str(candidate_release_id), 0) if isinstance(allocations, dict) else 0
    allocation_values = list(allocations.values()) if isinstance(allocations, dict) else []
    observed_allocations_valid = (
        isinstance(allocations, dict)
        and bool(allocations)
        and all(
            isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100
            for value in allocation_values
        )
        and sum(allocation_values) == 100
    )
    checks.append(
        _check(
            "observed_allocations",
            observed_allocations_valid,
            "Observed allocation weights are complete and sum to 100%"
            if observed_allocations_valid
            else "Observed allocation weights are invalid",
        )
    )
    if not isinstance(current, int) or isinstance(current, bool):
        current = -1
    active_experiment = snapshot.get("active_experiment_id") if isinstance(snapshot, dict) else None
    checks.append(
        _check(
            "no_active_experiment",
            active_experiment is None,
            "No active experiment locks this flag"
            if active_experiment is None
            else "An active native experiment locks this flag",
        )
    )
    if current == 0:
        within_limit = percentage <= rules.get("max_initial_rollout_percent", 0)
        checks.append(
            _check(
                "max_initial_rollout",
                within_limit,
                f"{percentage}% <= {rules.get('max_initial_rollout_percent', 0)}%"
                if within_limit
                else (
                    f"Initial rollout {percentage}% exceeds "
                    f"{rules.get('max_initial_rollout_percent', 0)}%"
                ),
            )
        )
    else:
        step = abs(percentage - current)
        within_limit = step <= rules.get("max_rollout_step_percent", 0)
        checks.append(
            _check(
                "max_rollout_step",
                within_limit,
                f"{step}% step <= {rules.get('max_rollout_step_percent', 0)}%"
                if within_limit
                else f"Rollout step {step}% exceeds {rules.get('max_rollout_step_percent', 0)}%",
            )
        )

    is_promotion = percentage > rules.get("max_initial_rollout_percent", 0)
    production = environment.name.strip().casefold() in {"prod", "production"}
    require_evidence = is_promotion and (
        production or rules.get("require_evaluation_for_promotion", True)
    )
    if require_evidence:
        evidence, message = _trusted_job_evidence(session, environment, candidate_release_id, rules)
        if evidence is not None:
            message = f"{message}: {evidence['job_id']}"
        checks.append(_check("promotion_evidence", evidence is not None, message))
        if evidence is None:
            checks.extend(
                [
                    _check("min_evaluated_runs_per_arm", False, message),
                    _check("min_candidate_success_rate", False, "Candidate rate is unavailable"),
                    _check("max_success_drop_pp", False, "Arm delta is unavailable"),
                ]
            )
        else:
            minimum = max(1, rules.get("min_evaluated_runs_per_arm", 0))
            checks.append(
                _check(
                    "min_evaluated_runs_per_arm",
                    evidence["candidate_n"] >= minimum and evidence["control_n"] >= minimum,
                    "Control and candidate sample counts meet policy: "
                    f"n={evidence['control_n']}/{evidence['candidate_n']}, minimum {minimum}",
                )
            )
            minimum_rate = rules.get("min_candidate_success_rate", 0)
            floor_passed = evidence["candidate_rate"] >= minimum_rate
            checks.append(
                _check(
                    "min_candidate_success_rate",
                    floor_passed,
                    f"Candidate success rate {evidence['candidate_rate']:.3f} "
                    f"{'meets' if floor_passed else 'is below'} {minimum_rate:.3f}",
                )
            )
            max_drop = rules.get("max_success_drop_pp", 0) / 100
            delta = evidence["candidate_rate"] - evidence["control_rate"]
            delta_passed = delta >= -max_drop
            checks.append(
                _check(
                    "max_success_drop_pp",
                    delta_passed,
                    f"Candidate delta {delta * 100:.2f} pp "
                    f"{'meets' if delta_passed else 'exceeds'} the "
                    f"{rules.get('max_success_drop_pp', 0):g} pp drop limit",
                )
            )
    else:
        checks.append(
            _check("promotion_evidence", True, "Evaluation is not required for this rollout")
        )
    return checks


def rollback_checks(
    session: Session,
    environment: Environment,
    rules: dict[str, Any],
    snapshot_operation_id: UUID,
) -> tuple[Operation | None, list[dict[str, Any]]]:
    target = session.get(Operation, snapshot_operation_id)
    valid = (
        target is not None
        and target.environment_id == environment.id
        and target.state == "verified"
        and target.snapshot is not None
    )
    message = (
        "Rollback target is a verified operation snapshot"
        if valid
        else "Rollback target must be a verified operation in this environment"
    )
    checks = [_check("rollback_target", valid, message)]
    if rules.get("require_rollback_target", True) and not valid:
        checks.append(_check("require_rollback_target", False, message))
    else:
        checks.append(_check("require_rollback_target", True, "A rollback target is available"))
    return target, checks
