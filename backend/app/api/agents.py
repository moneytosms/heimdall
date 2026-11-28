from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    create_runtime_secret,
    hash_runtime_secret,
    require_operator,
)
from app.dependencies import get_session
from app.errors import ApiError
from app.models import Agent, AuditEvent, Environment, Policy, Release, RuntimeToken
from app.schemas import AgentCreate, EnvironmentCreate, ReleaseManifest, RuntimeTokenCreate
from app.services.common import canonical_hash, isoformat
from app.services.policies import default_policy_rules
from app.services.releases import create_release, get_release, release_diff, serialize_release

router = APIRouter()


def serialize_environment(environment: Environment) -> dict:
    return {
        "id": str(environment.id),
        "agent_id": str(environment.agent_id),
        "name": environment.name,
        "flagsmith_project_id": environment.flagsmith_project_id,
        "environment_key_ref": environment.environment_key_ref,
        "flag_name": environment.flag_name,
        "stable_release_id": str(environment.stable_release_id)
        if environment.stable_release_id
        else None,
        "observed_state": environment.observed_state,
        "observed_at": isoformat(environment.observed_at),
        "revision": environment.revision,
        "created_at": isoformat(environment.created_at),
    }


def serialize_agent(agent: Agent) -> dict:
    return {
        "id": str(agent.id),
        "slug": agent.slug,
        "name": agent.name,
        "description": agent.description,
        "supported_capabilities": agent.supported_capabilities,
        "created_at": isoformat(agent.created_at),
    }


def _audit(session: Session, agent_id: UUID, actor: str, action: str, after: dict):
    session.add(
        AuditEvent(
            agent_id=agent_id,
            actor=actor,
            action=action,
            after=after,
        )
    )


def _idempotency_key(value: str | None) -> str:
    if value is None or not value.strip() or len(value) > 200:
        raise ApiError(
            422, "idempotency_key_required", "A 1-200 character Idempotency-Key is required"
        )
    return value.strip()


@router.get("/agents")
def list_agents(
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    statement = select(Agent).order_by(Agent.id).limit(limit + 1)
    if cursor is not None:
        statement = statement.where(Agent.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_agent(agent) for agent in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.post("/agents", status_code=201)
def register_agent(
    body: AgentCreate,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    request_hash = canonical_hash(body.model_dump(mode="json"))
    existing = session.scalar(select(Agent).where(Agent.idempotency_key == key))
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another agent"
            )
        return serialize_agent(existing)
    if session.scalar(select(Agent.id).where(Agent.slug == body.slug)) is not None:
        raise ApiError(409, "agent_slug_exists", "Agent slug already exists")
    agent = Agent(
        slug=body.slug,
        name=body.name,
        description=body.description,
        idempotency_key=key,
        request_hash=request_hash,
        supported_capabilities=body.supported_capabilities,
    )
    session.add(agent)
    session.flush()
    _audit(session, agent.id, actor, "agent_registered", serialize_agent(agent))
    session.commit()
    return serialize_agent(agent)


@router.get("/agents/{agent_id}")
def get_agent(
    agent_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise ApiError(404, "agent_not_found", "Agent not found")
    environments = session.scalars(
        select(Environment).where(Environment.agent_id == agent.id).order_by(Environment.name)
    )
    releases = session.scalars(
        select(Release)
        .where(Release.agent_id == agent.id)
        .order_by(Release.version.desc())
        .limit(5)
    )
    return {
        **serialize_agent(agent),
        "environments": [serialize_environment(item) for item in environments],
        "latest_releases": [serialize_release(item) for item in releases],
    }


@router.get("/agents/{agent_id}/environments")
def list_environments(
    agent_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    if session.get(Agent, agent_id) is None:
        raise ApiError(404, "agent_not_found", "Agent not found")
    statement = (
        select(Environment)
        .where(Environment.agent_id == agent_id)
        .order_by(Environment.id)
        .limit(limit + 1)
    )
    if cursor is not None:
        statement = statement.where(Environment.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_environment(item) for item in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.post("/agents/{agent_id}/environments", status_code=201)
def create_environment(
    agent_id: UUID,
    body: EnvironmentCreate,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise ApiError(404, "agent_not_found", "Agent not found")
    request_hash = canonical_hash({"agent_id": str(agent_id), "body": body.model_dump(mode="json")})
    existing = session.scalar(
        select(Environment).where(
            Environment.agent_id == agent_id, Environment.idempotency_key == key
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another environment"
            )
        return serialize_environment(existing)
    if (
        session.scalar(
            select(Environment.id).where(
                Environment.agent_id == agent.id, Environment.name == body.name
            )
        )
        is not None
    ):
        raise ApiError(409, "environment_exists", "Environment name already exists for this agent")
    if body.stable_release_id is not None:
        release = session.get(Release, body.stable_release_id)
        if release is None or release.agent_id != agent.id:
            raise ApiError(
                422, "release_agent_mismatch", "Stable release must belong to the path agent"
            )
    environment = Environment(
        agent_id=agent.id,
        name=body.name,
        flagsmith_project_id=body.flagsmith_project_id,
        environment_key_ref=body.environment_key_ref,
        flag_name=body.flag_name,
        stable_release_id=body.stable_release_id,
        idempotency_key=key,
        request_hash=request_hash,
        revision=1,
    )
    session.add(environment)
    session.flush()
    session.add(Policy(environment_id=environment.id, revision=1, rules=default_policy_rules()))
    _audit(session, agent.id, actor, "environment_registered", serialize_environment(environment))
    session.commit()
    return serialize_environment(environment)


@router.post("/agents/{agent_id}/releases", status_code=201)
def register_release(
    agent_id: UUID,
    body: ReleaseManifest,
    request: Request,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    release = create_release(
        session,
        agent_id,
        body,
        request.app.state.settings.allowed_model_profiles,
        request.app.state.settings.allowed_tools,
        _idempotency_key(idempotency_key),
    )
    _audit(session, release.agent_id, actor, "release_created", serialize_release(release))
    session.commit()
    return serialize_release(release)


@router.get("/agents/{agent_id}/releases")
def list_releases(
    agent_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: UUID | None = None,
):
    if session.get(Agent, agent_id) is None:
        raise ApiError(404, "agent_not_found", "Agent not found")
    statement = (
        select(Release).where(Release.agent_id == agent_id).order_by(Release.id).limit(limit + 1)
    )
    if cursor is not None:
        statement = statement.where(Release.id > cursor)
    rows = list(session.scalars(statement))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_release(item) for item in rows],
        "next_cursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.get("/releases/{release_id}")
def read_release(
    release_id: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    return serialize_release(get_release(session, release_id))


@router.get("/releases/{release_id}/diff")
def read_release_diff(
    release_id: UUID,
    against: UUID,
    session: Session = Depends(get_session),
    _: str = Depends(require_operator),
):
    release = get_release(session, release_id)
    previous = get_release(session, against)
    if release.agent_id != previous.agent_id:
        raise ApiError(404, "release_not_found", "Release not found")
    return {
        "release_id": str(release.id),
        "against_release_id": str(previous.id),
        "changes": release_diff(previous, release),
    }


@router.post("/agents/{agent_id}/environments/{environment_id}/runtime-tokens", status_code=201)
def issue_runtime_token(
    agent_id: UUID,
    environment_id: UUID,
    body: RuntimeTokenCreate,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    agent = session.get(Agent, agent_id)
    environment = session.get(Environment, environment_id)
    if agent is None or environment is None or environment.agent_id != agent_id:
        raise ApiError(404, "environment_not_found", "Environment not found for agent")
    request_hash = canonical_hash(body.model_dump(mode="json"))
    prior = session.scalar(
        select(RuntimeToken).where(
            RuntimeToken.environment_id == environment.id,
            RuntimeToken.idempotency_key == key,
        )
    )
    if prior is not None:
        if prior.request_hash != request_hash:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another request"
            )
        raise ApiError(
            409,
            "token_already_issued",
            "Token was returned once and cannot be recovered; issue a new token with a new key",
        )
    secret = create_runtime_secret()
    token = RuntimeToken(
        name=body.name,
        token_hash=hash_runtime_secret(secret),
        idempotency_key=key,
        request_hash=request_hash,
        agent_id=agent.id,
        environment_id=environment.id,
    )
    session.add(token)
    session.flush()
    _audit(
        session,
        agent.id,
        actor,
        "runtime_token_issued",
        {"id": str(token.id), "name": token.name, "environment_id": str(environment.id)},
    )
    session.commit()
    return {
        "id": str(token.id),
        "name": token.name,
        "agent_id": str(agent.id),
        "environment_id": str(environment.id),
        "token": secret,
        "created_at": isoformat(token.created_at),
    }


@router.delete("/runtime-tokens/{token_id}", status_code=204)
def revoke_runtime_token(
    token_id: UUID,
    session: Session = Depends(get_session),
    actor: str = Depends(require_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    key = _idempotency_key(idempotency_key)
    token = session.get(RuntimeToken, token_id)
    if token is None:
        raise ApiError(404, "runtime_token_not_found", "Runtime token not found")
    if token.revocation_idempotency_key is not None:
        if token.revocation_idempotency_key != key:
            raise ApiError(409, "idempotency_conflict", "Token already has a revoke request")
    else:
        token.revocation_idempotency_key = key
        token.revoked_at = datetime.now(UTC)
        _audit(
            session,
            token.agent_id,
            actor,
            "runtime_token_revoked",
            {"id": str(token.id), "environment_id": str(token.environment_id)},
        )
        session.commit()
    return Response(status_code=204)
