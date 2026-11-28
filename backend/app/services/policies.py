from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Environment, Policy
from app.schemas import PolicyRules
from app.services.common import isoformat


def default_policy_rules() -> dict:
    return PolicyRules().model_dump(mode="json")


def current_policy(session: Session, environment: Environment) -> Policy | None:
    return session.scalar(
        select(Policy)
        .where(Policy.environment_id == environment.id)
        .order_by(Policy.revision.desc())
        .limit(1)
    )


def serialize_policy(policy: Policy) -> dict:
    return {
        "environment_id": str(policy.environment_id),
        "revision": policy.revision,
        "rules": policy.rules,
        "created_at": isoformat(policy.created_at),
    }


def update_policy(session: Session, environment_id: UUID, rules: PolicyRules) -> Policy:
    environment = session.get(Environment, environment_id)
    if environment is None:
        raise ApiError(404, "environment_not_found", "Environment not found")
    current = current_policy(session, environment)
    revision = current.revision + 1 if current else 1
    policy = Policy(
        environment_id=environment.id,
        revision=revision,
        rules=rules.model_dump(mode="json"),
    )
    session.add(policy)
    session.flush()
    return policy
