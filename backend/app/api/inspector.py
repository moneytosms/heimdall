from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from backend.app.services.inspector import run_inspector
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.dependencies import get_session
from app.errors import ApiError
from app.integrations.flagsmith import EnvironmentBinding
from app.integrations.inspector_model import create_inspector_model_turn
from app.models import Agent, Environment, Experiment, Job, Operation, Run
from app.schemas import InspectorQuery
from app.services.operations import operation_response, propose_operation
from app.services.policies import current_policy, default_policy_rules, rollout_checks
from app.services.releases import get_release, release_diff

router = APIRouter()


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


def _run_summary(run: Run, experiment: Experiment) -> dict[str, Any]:
    assignment = run.assignment if isinstance(run.assignment, dict) else {}
    source = assignment.get("source")
    expected_source = "offline" if run.mode == "offline" else "experiment"
    if source != expected_source:
        arm = "unmapped"
    elif run.release_id == experiment.control_release_id:
        arm = "control"
    elif run.release_id == experiment.treatment_release_id:
        arm = "treatment"
    else:
        arm = "unmapped"
    return {
        "id": str(run.id),
        "arm": arm,
        "status": run.status,
        "success": run.success,
        "error_code": run.error_code,
    }


def _evidence_refs(*values: str) -> list[str]:
    return [f"heimdall:{value}" for value in values]


@router.post("/inspector/query")
def inspector_query(
    body: InspectorQuery,
    request: Request,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    environment = session.get(Environment, body.environment_id)
    if environment is None or environment.agent_id != body.agent_id:
        raise ApiError(404, "environment_not_found", "Environment not found for agent")
    if session.get(Agent, body.agent_id) is None:
        raise ApiError(404, "agent_not_found", "Agent not found")

    settings = request.app.state.settings
    try:
        model_turn = create_inspector_model_turn(
            base_url=settings.cpa_base_url,
            api_key=settings.cpa_api_key,
            model=settings.cpa_model,
        )
    except ValueError:
        model_turn = None

    def dispatch_tool(name: str, args: dict[str, Any], *, timeout_seconds: float):
        del timeout_seconds
        try:
            return _dispatch_tool(
                name,
                args,
                body.agent_id,
                body.environment_id,
                session,
                request,
            )
        except Exception:
            session.rollback()
            return {"error": "evidence_unavailable", "evidence_refs": []}

    result = run_inspector(
        agent_id=str(body.agent_id),
        environment_id=str(body.environment_id),
        query=body.query,
        model_turn=model_turn,
        dispatch_tool=dispatch_tool,
    )
    return {
        "answer": result.answer,
        "evidence": list(result.evidence),
        "uncertainties": list(result.uncertainties),
        "pending_operation_id": result.pending_operation_id,
    }


def _dispatch_tool(
    name: str,
    args: dict[str, Any],
    agent_id: UUID,
    environment_id: UUID,
    session: Session,
    request: Request,
) -> dict[str, Any]:
    environment = session.get(Environment, environment_id)
    if environment is None or environment.agent_id != agent_id:
        return {"error": "scope_unavailable", "evidence_refs": []}

    if name == "inspect_flag":
        if args.get("agent_id") != str(agent_id) or args.get("environment_id") != str(
            environment_id
        ):
            return {"error": "scope_mismatch", "evidence_refs": []}
        state = request.app.state.flagsmith.get_state(_binding(session, environment))
        return {
            "environment_id": str(environment_id),
            "observed_state": state,
            "evidence_refs": _evidence_refs(
                f"environment:{environment_id}:revision:{state.get('revision', 'unknown')}"
            ),
        }

    if name == "compare_releases":
        release = get_release(session, UUID(args["release_id"]))
        against = get_release(session, UUID(args["against_release_id"]))
        if release.agent_id != agent_id or against.agent_id != agent_id:
            return {"error": "release_scope_mismatch", "evidence_refs": []}
        return {
            "release_id": str(release.id),
            "release_sha256": release.sha256,
            "against_release_id": str(against.id),
            "against_release_sha256": against.sha256,
            "changes": [{"path": item["path"]} for item in release_diff(against, release)],
            "evidence_refs": _evidence_refs(f"release:{release.id}", f"release:{against.id}"),
        }

    if name in {"get_experiment_evidence", "inspect_failures"}:
        experiment_id = UUID(args["experiment_id"])
        experiment = session.get(Experiment, experiment_id)
        if (
            experiment is None
            or experiment.agent_id != agent_id
            or experiment.environment_id != environment_id
        ):
            return {"error": "experiment_scope_mismatch", "evidence_refs": []}
        query = (
            select(Run)
            .join(Job, Run.job_id == Job.id)
            .where(
                Run.experiment_id == experiment.id,
                Job.experiment_id == experiment.id,
                Job.status == "completed",
            )
        )
        if name == "inspect_failures":
            query = query.where(Run.status == "failed").order_by(Run.created_at.desc())
            rows = list(session.scalars(query.limit(args["limit"])))
            return {
                "experiment_id": str(experiment.id),
                "failures": [_run_summary(run, experiment) for run in rows],
                "evidence_refs": _evidence_refs(
                    f"experiment:{experiment.id}", *(f"run:{run.id}" for run in rows)
                ),
            }
        rows = list(session.scalars(query.order_by(Run.created_at.desc()).limit(200)))
        arms = {"control": [], "treatment": []}
        for run in rows:
            summary = _run_summary(run, experiment)
            if summary["arm"] in arms:
                arms[summary["arm"]].append(summary)
        arm_summary = {
            arm: {
                "n": len(values),
                "known_outcomes": sum(item["success"] is not None for item in values),
                "successes": sum(item["success"] is True for item in values),
                "failures": sum(item["success"] is False for item in values),
            }
            for arm, values in arms.items()
        }
        return {
            "experiment_id": str(experiment.id),
            "status": experiment.status,
            "primary_metric": experiment.primary_metric,
            "arms": arm_summary,
            "evidence_refs": _evidence_refs(
                f"experiment:{experiment.id}", *(f"run:{run.id}" for run in rows[:20])
            ),
        }

    if name in {"check_release_policy", "prepare_rollout"}:
        if args.get("environment_id") != str(environment_id):
            return {"error": "scope_mismatch", "evidence_refs": []}
        candidate_id = UUID(args["candidate_release_id"])
        candidate = get_release(session, candidate_id)
        if candidate.agent_id != agent_id:
            return {"error": "release_scope_mismatch", "evidence_refs": []}
        if name == "check_release_policy":
            state = request.app.state.flagsmith.get_state(_binding(session, environment))
            policy = current_policy(session, environment)
            rules = policy.rules if policy else default_policy_rules()
            checks = rollout_checks(
                session,
                environment,
                rules,
                state,
                candidate_id,
                args["percentage"],
            )
            return {
                "checks": checks,
                "policy_revision": policy.revision if policy else 0,
                "evidence_refs": _evidence_refs(
                    f"release:{candidate.id}",
                    f"environment:{environment.id}:revision:{state.get('revision', 'unknown')}",
                ),
            }
        operation = propose_operation(
            session,
            environment.id,
            {
                "kind": "rollout",
                "candidate_release_id": str(candidate_id),
                "percentage": args["percentage"],
                "reason": args["reason"],
            },
            f"inspector:{uuid4()}",
            request.app.state.flagsmith,
        )
        session.commit()
        return {
            **operation_response(operation),
            "evidence_refs": _evidence_refs(f"operation:{operation.id}"),
        }

    if name == "prepare_rollback":
        if args.get("environment_id") != str(environment_id):
            return {"error": "scope_mismatch", "evidence_refs": []}
        target_release = UUID(args["target_release_id"])
        release = get_release(session, target_release)
        if release.agent_id != agent_id:
            return {"error": "release_scope_mismatch", "evidence_refs": []}
        prior_operations = session.scalars(
            select(Operation)
            .where(Operation.environment_id == environment.id, Operation.state == "verified")
            .order_by(Operation.created_at.desc())
        )
        snapshot_operation = next(
            (
                item
                for item in prior_operations
                if isinstance(item.snapshot, dict)
                and item.snapshot.get("stable_release_id") == str(target_release)
            ),
            None,
        )
        if snapshot_operation is None:
            return {
                "error": "verified_snapshot_unavailable",
                "message": "No verified environment snapshot targets this release.",
                "evidence_refs": _evidence_refs(f"release:{target_release}"),
            }
        operation = propose_operation(
            session,
            environment.id,
            {
                "kind": "rollback",
                "snapshot_operation_id": str(snapshot_operation.id),
                "reason": args["reason"],
            },
            f"inspector:{uuid4()}",
            request.app.state.flagsmith,
        )
        session.commit()
        return {
            **operation_response(operation),
            "evidence_refs": _evidence_refs(
                f"operation:{operation.id}", f"operation:{snapshot_operation.id}"
            ),
        }

    return {"error": "unsupported_tool", "evidence_refs": []}
