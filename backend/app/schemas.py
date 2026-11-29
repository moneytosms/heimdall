from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ModelManifest(StrictModel):
    profile: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    temperature: float = Field(ge=0, le=2, allow_inf_nan=False)
    max_output_tokens: int = Field(ge=1, le=16_000)


class SkillManifest(StrictModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    content: str = Field(min_length=1, max_length=100_000)


class HarnessManifest(StrictModel):
    max_steps: int = Field(ge=1, le=20)
    timeout_seconds: int = Field(ge=1, le=300)
    max_total_tokens: int = Field(ge=1, le=100_000)


class ReleaseManifest(StrictModel):
    schema_version: Literal[1]
    agent_slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    model: ModelManifest
    system_prompt: str = Field(min_length=1, max_length=100_000)
    skills: list[SkillManifest] = Field(max_length=100)
    tools: list[str] = Field(max_length=100)
    harness: HarnessManifest

    @field_validator("skills")
    @classmethod
    def unique_skill_names(cls, skills: list[SkillManifest]) -> list[SkillManifest]:
        names = [skill.name for skill in skills]
        if len(names) != len(set(names)):
            raise ValueError("skill names must be unique")
        return skills

    @field_validator("tools")
    @classmethod
    def unique_tools(cls, tools: list[str]) -> list[str]:
        if len(tools) != len(set(tools)):
            raise ValueError("tools must be unique")
        for tool in tools:
            if not tool or len(tool) > 100:
                raise ValueError("tool names must contain 1 to 100 characters")
        return tools


class AgentCreate(StrictModel):
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    supported_capabilities: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("supported_capabilities")
    @classmethod
    def unique_capabilities(cls, capabilities: list[str]) -> list[str]:
        if len(capabilities) != len(set(capabilities)):
            raise ValueError("supported_capabilities must not contain duplicates")
        return capabilities


class EnvironmentCreate(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    flagsmith_project_id: str | None = Field(default=None, max_length=100)
    environment_key_ref: str | None = Field(default=None, max_length=200)
    flag_name: str = Field(min_length=1, max_length=200)
    stable_release_id: UUID | None = Field(default=None, strict=False)


class RuntimeTokenCreate(StrictModel):
    name: str = Field(min_length=1, max_length=100)


class PolicyRules(StrictModel):
    require_approval: bool = True
    require_evaluation_for_promotion: bool = True
    min_evaluated_runs_per_arm: int = Field(default=20, ge=0, le=100_000)
    min_candidate_success_rate: float = Field(default=0.85, ge=0, le=1, allow_inf_nan=False)
    max_success_drop_pp: float = Field(default=3, ge=0, le=100, allow_inf_nan=False)
    max_initial_rollout_percent: int = Field(default=10, ge=0, le=100)
    max_rollout_step_percent: int = Field(default=40, ge=1, le=100)
    allowed_model_profiles: list[str] = Field(default_factory=lambda: ["default"], max_length=100)
    allowed_tools: list[str] = Field(
        default_factory=lambda: ["lookup_order", "lookup_policy"], max_length=100
    )
    max_total_tokens_per_run: int = Field(default=4000, ge=1, le=100_000)
    require_rollback_target: bool = True

    @field_validator("allowed_model_profiles", "allowed_tools")
    @classmethod
    def unique_policy_values(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("policy lists must not contain duplicates")
        return values


class PolicyUpdate(StrictModel):
    rules: PolicyRules


class OperationRollout(StrictModel):
    kind: Literal["rollout"]
    candidate_release_id: UUID
    percentage: int = Field(ge=1, le=100)
    reason: str = Field(min_length=1, max_length=1000)


class ApprovalRequest(StrictModel):
    proposal_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: Literal[True]


class RejectRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=1000)


class RuntimeResolveRequest(StrictModel):
    agent_slug: str = Field(min_length=1, max_length=100)
    environment: str = Field(min_length=1, max_length=100)
    evaluated_release_id: UUID | None = Field(default=None, strict=False)
    assignment_source: Literal["experiment", "regular", "fallback"] | None = None
    variant_key: str | None = Field(default=None, max_length=100)
    flagsmith_experiment_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def match_phase_fields(self) -> RuntimeResolveRequest:
        phase_one = self.evaluated_release_id is None
        experiment_fields = self.variant_key is not None or self.flagsmith_experiment_id is not None
        if phase_one and (self.assignment_source is not None or experiment_fields):
            raise ValueError("phase-one resolve cannot include assignment fields")
        if not phase_one and self.assignment_source is None:
            raise ValueError("phase-two resolve requires assignment_source")
        if self.assignment_source == "experiment":
            if self.variant_key is None or self.flagsmith_experiment_id is None:
                raise ValueError(
                    "experiment resolve requires variant_key and flagsmith_experiment_id"
                )
        elif experiment_fields:
            raise ValueError("regular and fallback resolve cannot include experiment fields")
        return self


class RuntimeAssignment(StrictModel):
    source: Literal["experiment", "regular", "offline", "fallback"]
    release_id: UUID = Field(strict=False)
    flag_value: str | None = Field(default=None, max_length=200)
    variant_key: str | None = Field(default=None, max_length=100)
    experiment_id: UUID | None = Field(default=None, strict=False)
    flagsmith_experiment_id: int | None = Field(default=None, ge=1)


class TraceEventInput(StrictModel):
    sequence: int = Field(ge=1, le=1000)
    type: Literal[
        "assignment_resolved",
        "config_loaded",
        "skill_loaded",
        "tool_started",
        "tool_completed",
        "model_completed",
        "evaluation_completed",
        "run_failed",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def payload_bounded(self) -> TraceEventInput:
        if (
            len(json.dumps(self.payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
            > 16_384
        ):
            raise ValueError("trace payload exceeds 16 KiB")
        if _contains_key(
            self.payload,
            {
                "answer",
                "arguments",
                "completion",
                "expected",
                "identity",
                "input",
                "model_output",
                "output",
                "prompt",
                "raw_identity",
                "raw_output",
                "system_prompt",
                "tool_input",
                "tool_result",
            },
        ):
            raise ValueError("trace payload contains raw run content")
        return self


class RuntimeRunInput(StrictModel):
    client_run_id: str = Field(min_length=1, max_length=200)
    agent_slug: str = Field(min_length=1, max_length=100)
    environment: str = Field(min_length=1, max_length=100)
    identity_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    release_id: UUID = Field(strict=False)
    release_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    mode: Literal["offline", "online", "preview"]
    assignment: RuntimeAssignment
    status: Literal["completed", "failed"]
    success: bool | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    latency_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = Field(default=None, max_length=100)
    evaluation: dict[str, Any] | None = None
    trace_events: list[TraceEventInput] = Field(default_factory=list, max_length=100)

    @field_validator("evaluation")
    @classmethod
    def sanitized_evaluation(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_evaluation(value)

    @model_validator(mode="after")
    def check_success(self) -> RuntimeRunInput:
        if self.status == "completed" and self.success is None:
            raise ValueError("completed runs must report a success outcome")
        if self.assignment.release_id != self.release_id:
            raise ValueError("assignment release_id must match run release_id")
        if self.mode == "offline" and self.assignment.source != "offline":
            raise ValueError("offline runs must use offline assignment source")
        if self.mode == "online" and self.assignment.source == "offline":
            raise ValueError("online runs cannot use offline assignment source")
        return self


class WorkerRunInput(StrictModel):
    client_run_id: str = Field(min_length=1, max_length=200)
    job_id: UUID = Field(strict=False)
    experiment_id: UUID = Field(strict=False)
    task_id: UUID = Field(strict=False)
    agent_id: UUID = Field(strict=False)
    environment_id: UUID = Field(strict=False)
    identity_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    release_id: UUID | None = Field(default=None, strict=False)
    release_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    mode: Literal["offline", "online"]
    assignment: dict[str, Any]
    status: Literal["completed", "failed"]
    success: bool | None = None
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    provider_calls: int | None = Field(default=None, ge=0)
    provider_http_requests: int | None = Field(default=None, ge=0)
    preflight_input_tokens_estimate: int | None = Field(default=None, ge=0)
    cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    latency_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = Field(default=None, max_length=100)
    evaluation: dict[str, Any] | None = None
    trace_events: list[TraceEventInput] = Field(default_factory=list, max_length=100)

    @field_validator("evaluation")
    @classmethod
    def sanitized_evaluation(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_evaluation(value)

    @model_validator(mode="after")
    def validate_worker_run(self) -> WorkerRunInput:
        source = self.assignment.get("source")
        if self.status == "completed" and self.success is None:
            raise ValueError("completed runs must report a success outcome")
        if self.release_id is None or self.release_hash is None:
            if self.status != "failed" or source != "unassigned":
                raise ValueError("only failed unassigned runs may omit release identity")
        elif source == "unassigned":
            raise ValueError("assigned runs must not use unassigned source")
        if self.mode == "offline" and source != "offline":
            raise ValueError("offline worker runs must use offline assignment source")
        if self.mode == "online" and source == "offline":
            raise ValueError("online worker runs cannot use offline assignment source")
        return self


class ExperimentCreate(StrictModel):
    agent_id: UUID = Field(strict=False)
    environment_id: UUID = Field(strict=False)
    control_release_id: UUID = Field(strict=False)
    treatment_release_id: UUID = Field(strict=False)
    dataset_id: UUID = Field(strict=False)
    hypothesis: str = Field(min_length=1, max_length=2000)
    planned_sample_size: int = Field(ge=1, le=10_000)
    primary_metric: str = Field(min_length=1, max_length=100)
    expected_direction: Literal["increase", "decrease"]
    guardrails: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def distinct_releases(self) -> ExperimentCreate:
        if self.control_release_id == self.treatment_release_id:
            raise ValueError("control and treatment releases must differ")
        return self


class JobCreate(StrictModel):
    confirm_live: Literal[True]
    mode: Literal["offline", "online"]
    limit: int = Field(ge=1, le=200)
    concurrency: int = Field(default=1, ge=1, le=8)
    max_total_tokens: int = Field(ge=1, le=1_000_000)
    max_provider_calls: int = Field(ge=1, le=100_000)
    max_cost_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=6)
    seed: int = Field(ge=0, le=2**32 - 1)


class DatasetTaskCreate(StrictModel):
    external_id: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    input: dict[str, Any]
    expected: dict[str, Any]

    @model_validator(mode="after")
    def payload_bounded(self) -> DatasetTaskCreate:
        wrapper_fields = {"task_input", "tool_fixtures", "required_tools"}
        if wrapper_fields.intersection(self.input):
            if set(self.input) != wrapper_fields:
                raise ValueError("tool-backed input must include exactly the three wrapper fields")
            if not isinstance(self.input["task_input"], dict) or not isinstance(
                self.input["tool_fixtures"], dict
            ):
                raise ValueError("task_input and tool_fixtures must be JSON objects")
            tools = self.input["required_tools"]
            if (
                not isinstance(tools, list)
                or len(tools) > 100
                or not all(isinstance(item, str) and 0 < len(item) <= 100 for item in tools)
            ):
                raise ValueError("required_tools must be a list of at most 100 tool names")
            if len(tools) != len(set(tools)):
                raise ValueError("required_tools must not contain duplicates")
        value = {"input": self.input, "expected": self.expected}
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 32_768:
            raise ValueError("dataset task payload exceeds 32 KiB")
        return self


class DatasetCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    schema_version: Literal[1]
    source: str = Field(min_length=1, max_length=200)
    checksum: str = Field(pattern=r"^[a-f0-9]{64}$")
    task_count: int = Field(ge=1, le=10_000)
    generator_metadata: dict[str, Any] = Field(default_factory=dict)
    tasks: list[DatasetTaskCreate] = Field(min_length=1, max_length=10_000)

    @model_validator(mode="after")
    def task_count_and_ids(self) -> DatasetCreate:
        if self.task_count != len(self.tasks):
            raise ValueError("task_count must match tasks length")
        ids = [task.external_id for task in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("external_id values must be unique")
        return self


def _validate_evaluation(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return value
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > 16_384:
        raise ValueError("evaluation payload exceeds 16 KiB")
    forbidden = {
        "answer",
        "completion",
        "expected",
        "expected_answer",
        "identity",
        "model_output",
        "output",
        "prompt",
        "raw_identity",
        "raw_output",
        "system_prompt",
    }

    if _contains_key(value, forbidden):
        raise ValueError("evaluation payload contains raw run content")
    return value


def _contains_key(value: Any, forbidden: set[str]) -> bool:
    if isinstance(value, dict):
        return any(
            str(key).casefold() in forbidden or _contains_key(child, forbidden)
            for key, child in value.items()
        )
    if isinstance(value, list):
        return any(_contains_key(item, forbidden) for item in value)
    return False


class InspectorQuery(StrictModel):
    agent_id: UUID = Field(strict=False)
    environment_id: UUID = Field(strict=False)
    query: str = Field(min_length=1, max_length=4000)
