import hashlib
import hmac
import secrets
from dataclasses import dataclass

from fastapi import Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Agent, Environment, RuntimeToken


def _bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    scheme, separator, token = authorization.partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token:
        return None
    return token


def require_operator(request: Request, authorization: str | None = Header(default=None)) -> str:
    expected = request.app.state.settings.operator_token
    if not expected:
        raise ApiError(
            503, "operator_auth_unconfigured", "Operator authentication is not configured"
        )
    provided = _bearer_token(authorization)
    if provided is None or not hmac.compare_digest(provided, expected):
        raise ApiError(401, "unauthorized", "A valid operator bearer token is required")
    return "operator"


@dataclass(frozen=True)
class RuntimeScope:
    token: RuntimeToken
    agent: Agent
    environment: Environment


def require_runtime_scope(
    request: Request,
    session: Session,
    authorization: str | None = Header(default=None),
) -> RuntimeScope:
    value = _bearer_token(authorization)
    if value is None:
        raise ApiError(401, "unauthorized", "A valid runtime bearer token is required")
    token_hash = hashlib.sha256(value.encode("utf-8")).hexdigest()
    token = session.scalar(
        select(RuntimeToken).where(
            RuntimeToken.token_hash == token_hash,
            RuntimeToken.revoked_at.is_(None),
        )
    )
    if token is None:
        raise ApiError(401, "unauthorized", "A valid runtime bearer token is required")
    agent = session.get(Agent, token.agent_id)
    environment = session.get(Environment, token.environment_id)
    if agent is None or environment is None or environment.agent_id != agent.id:
        raise ApiError(403, "runtime_scope_invalid", "Runtime token scope is invalid")
    return RuntimeScope(token=token, agent=agent, environment=environment)


def require_runtime_scope_dependency(session_dependency):
    from fastapi import Depends

    def dependency(
        request: Request,
        session: Session = Depends(session_dependency),
        authorization: str | None = Header(default=None),
    ) -> RuntimeScope:
        return require_runtime_scope(request, session, authorization)

    return dependency


def create_runtime_secret() -> str:
    return secrets.token_urlsafe(32)


def hash_runtime_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()
