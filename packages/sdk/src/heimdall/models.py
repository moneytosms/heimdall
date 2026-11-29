from __future__ import annotations

import hashlib
import json
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from heimdall.errors import ReleaseValidationError


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )


class ModelConfig(StrictModel):
    profile: str = Field(min_length=1)
    name: str = Field(min_length=1)
    temperature: float = Field(ge=0, le=2)
    max_output_tokens: int = Field(ge=1)


class Skill(StrictModel):
    name: str = Field(min_length=1)
    content: str = Field(min_length=1, max_length=100_000)


class HarnessConfig(StrictModel):
    max_steps: int = Field(ge=1)
    timeout_seconds: int = Field(ge=1)
    max_total_tokens: int = Field(ge=1)


class ReleaseManifest(StrictModel):
    schema_version: Literal[1]
    agent_slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    model: ModelConfig
    system_prompt: str = Field(min_length=1, max_length=100_000)
    skills: tuple[Skill, ...]
    tools: tuple[str, ...]
    harness: HarnessConfig

    @field_validator("skills", "tools", mode="before")
    @classmethod
    def freeze_arrays(cls, value: Any) -> tuple[Any, ...]:
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("tools")
    @classmethod
    def validate_tools(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)):
            raise ValueError("tools must be unique")
        allowed = {"lookup_order", "lookup_policy"}
        unknown = set(value) - allowed
        if unknown:
            raise ValueError("unknown tools: " + ", ".join(sorted(unknown)))
        return value

    @model_validator(mode="after")
    def validate_skills(self) -> ReleaseManifest:
        names = [skill.name for skill in self.skills]
        if len(names) != len(set(names)):
            raise ValueError("skill names must be unique")
        return self


def canonical_manifest_bytes(manifest: dict[str, Any] | ReleaseManifest) -> bytes:
    value = manifest.model_dump(mode="json") if isinstance(manifest, ReleaseManifest) else manifest
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ReleaseValidationError("manifest is not canonical JSON") from exc


class ReleaseEnvelope(StrictModel):
    id: UUID
    manifest: ReleaseManifest
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("id", mode="before")
    @classmethod
    def parse_id(cls, value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))

    @model_validator(mode="after")
    def verify_digest(self) -> ReleaseEnvelope:
        actual = hashlib.sha256(canonical_manifest_bytes(self.manifest)).hexdigest()
        if actual != self.sha256:
            raise ValueError("release manifest digest does not match sha256")
        return self

    @classmethod
    def parse(cls, value: Any) -> ReleaseEnvelope:
        try:
            return cls.model_validate(value)
        except ValidationError as exc:
            message = "invalid or unverified release manifest"
            if any("digest" in error.get("msg", "") for error in exc.errors()):
                message = "release manifest digest mismatch"
            raise ReleaseValidationError(message) from exc


class ExperimentVariation(StrictModel):
    key: str = Field(min_length=1)
    release_id: UUID

    @field_validator("release_id", mode="before")
    @classmethod
    def parse_release_id(cls, value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))


class ExperimentDescriptor(StrictModel):
    id: UUID
    flagsmith_experiment_id: str = Field(pattern=r"^[1-9][0-9]*$")
    metric_key: str = Field(min_length=1)
    variations: tuple[ExperimentVariation, ...] = Field(min_length=2)

    @field_validator("id", mode="before")
    @classmethod
    def parse_id(cls, value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))

    @field_validator("variations", mode="before")
    @classmethod
    def freeze_variations(cls, value: Any) -> tuple[Any, ...]:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def validate_variations(self) -> ExperimentDescriptor:
        keys = [variation.key for variation in self.variations]
        release_ids = [variation.release_id for variation in self.variations]
        if len(keys) != len(set(keys)) or len(release_ids) != len(set(release_ids)):
            raise ValueError("experiment variation keys and releases must be unique")
        return self


class RuntimeDescriptor(StrictModel):
    agent_slug: str
    environment: str
    flag_name: str
    stable_release_id: UUID
    experiment: ExperimentDescriptor | None

    @field_validator("stable_release_id", mode="before")
    @classmethod
    def parse_stable_release_id(cls, value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))


class Assignment(StrictModel):
    source: Literal["experiment", "regular", "offline", "fallback"]
    release_id: UUID
    flag_value: str
    variation_key: str | None = None
    metric_key: str | None = None
    experiment_id: UUID | None = None
    flagsmith_experiment_id: int | None = Field(default=None, ge=1)

    @field_validator("release_id", "experiment_id", mode="before")
    @classmethod
    def parse_optional_uuids(cls, value: Any) -> UUID | None:
        if value is None:
            return None
        return value if isinstance(value, UUID) else UUID(str(value))


class ServerAssignment(StrictModel):
    source: Literal["experiment", "regular", "fallback"]
    release_id: UUID
    variant_key: str | None
    experiment_id: UUID | None
    flagsmith_experiment_id: int | None = Field(ge=1)

    @field_validator("release_id", "experiment_id", mode="before")
    @classmethod
    def parse_uuids(cls, value: Any) -> UUID | None:
        if value is None:
            return None
        return value if isinstance(value, UUID) else UUID(str(value))


class RuntimeResolution(StrictModel):
    agent_slug: str
    environment: str
    flag_name: str
    stable_release_id: UUID
    experiment: ExperimentDescriptor | None
    release: ReleaseEnvelope
    assignment: ServerAssignment

    @field_validator("stable_release_id", mode="before")
    @classmethod
    def parse_stable_release_id(cls, value: Any) -> UUID:
        return value if isinstance(value, UUID) else UUID(str(value))


class NativeEventSummary(StrictModel):
    exposure_attempted: int = 0
    conversion_attempted: int = 0
    flush_requested: bool = False
    delivery_acknowledged: None = None
    enqueue_error: str | None = None
    flush_error: str | None = None


def identity_hash(identity: str) -> str:
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()
