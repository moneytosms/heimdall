from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Agent, Release
from app.schemas import ReleaseManifest
from app.services.common import canonical_hash, isoformat


def serialize_release(release: Release) -> dict[str, Any]:
    return {
        "id": str(release.id),
        "version": release.version,
        "agent_id": str(release.agent_id),
        "manifest": release.manifest,
        "sha256": release.sha256,
        "created_at": isoformat(release.created_at),
    }


def create_release(
    session: Session,
    agent_id: UUID,
    manifest_input: ReleaseManifest,
    allowed_profiles: frozenset[str],
    allowed_tools: frozenset[str],
    idempotency_key: str,
) -> Release:
    agent = session.scalar(select(Agent).where(Agent.id == agent_id).with_for_update())
    if agent is None:
        raise ApiError(404, "agent_not_found", "Agent not found")
    if manifest_input.agent_slug != agent.slug:
        raise ApiError(
            422, "manifest_agent_mismatch", "Manifest agent_slug does not match path agent"
        )
    if manifest_input.model.profile not in allowed_profiles:
        raise ApiError(
            422,
            "model_profile_not_allowed",
            "Manifest model profile is not configured",
            {"profile": manifest_input.model.profile},
        )
    denied_tools = sorted(set(manifest_input.tools) - allowed_tools)
    if denied_tools:
        raise ApiError(
            422,
            "tools_not_allowed",
            "Manifest contains unconfigured tools",
            {"tools": denied_tools},
        )
    manifest = manifest_input.model_dump(mode="json")
    digest = canonical_hash(manifest)
    prior = session.scalar(
        select(Release).where(
            Release.agent_id == agent.id,
            Release.idempotency_key == idempotency_key,
        )
    )
    if prior is not None:
        if prior.sha256 != digest:
            raise ApiError(
                409, "idempotency_conflict", "Idempotency-Key was used with another release"
            )
        return prior
    version = (
        session.scalar(select(func.max(Release.version)).where(Release.agent_id == agent.id)) or 0
    )
    release = Release(
        agent_id=agent.id,
        version=version + 1,
        idempotency_key=idempotency_key,
        manifest=manifest,
        sha256=digest,
    )
    session.add(release)
    session.flush()
    return release


def get_release(session: Session, release_id: UUID) -> Release:
    release = session.get(Release, release_id)
    if release is None:
        raise ApiError(404, "release_not_found", "Release not found")
    return release


def release_diff(left: Release, right: Release) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []

    def compare(before: Any, after: Any, path: str) -> None:
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(before.keys() | after.keys()):
                compare(before.get(key), after.get(key), f"{path}.{key}" if path else key)
            return
        if before != after:
            changes.append({"path": path, "before": before, "after": after})

    compare(left.manifest, right.manifest, "")
    return changes
