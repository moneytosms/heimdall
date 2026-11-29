from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import ValidationError

from heimdall.errors import (
    FlagsmithError,
    ReleaseValidationError,
    RuntimeApiError,
    RuntimeResolutionError,
    RuntimeScopeError,
)
from heimdall.flagsmith_adapter import FlagEvaluation, FlagsmithAdapter
from heimdall.models import (
    Assignment,
    ExperimentDescriptor,
    NativeEventSummary,
    ReleaseEnvelope,
    RuntimeDescriptor,
    RuntimeResolution,
    identity_hash,
)
from heimdall.transport import JsonHttpTransport, RuntimeTransport, validate_runtime_base_url

Mode = Literal["online", "offline", "preview"]
TelemetrySink = Callable[[dict[str, Any]], None]


class Client:
    def __init__(
        self,
        base_url: str,
        runtime_token: str,
        *,
        flagsmith_api_url: str | None = None,
        flagsmith_environment_key: str | None = None,
        flagsmith_events_url: str | None = None,
        transport: RuntimeTransport | None = None,
        flagsmith_client: Any | None = None,
        fallback_release: Mapping[str, Any] | ReleaseEnvelope | None = None,
        fail_on_telemetry_error: bool = False,
        request_timeout_seconds: float = 5,
        sandbox_http_origin: str | None = None,
    ):
        if not base_url:
            raise ValueError("base_url is required")
        if not runtime_token:
            raise ValueError("runtime_token is required")
        validate_runtime_base_url(base_url, sandbox_http_origin)
        self._transport = transport or JsonHttpTransport(
            base_url,
            runtime_token,
            timeout_seconds=request_timeout_seconds,
            sandbox_http_origin=sandbox_http_origin,
        )
        self._flagsmith_api_url = flagsmith_api_url
        self._flagsmith_environment_key = flagsmith_environment_key
        self._flagsmith_events_url = flagsmith_events_url
        self._flagsmith = FlagsmithAdapter(flagsmith_client) if flagsmith_client else None
        self._fallback = self._parse_release(fallback_release) if fallback_release else None
        self.fail_on_telemetry_error = fail_on_telemetry_error

    def run(
        self,
        agent: str,
        environment: str,
        identity: str,
        *,
        mode: Mode = "online",
        release_id: str | UUID | None = None,
        client_run_id: str | UUID | None = None,
        telemetry_sink: TelemetrySink | None = None,
    ) -> Run:
        if mode not in {"online", "offline", "preview"}:
            raise ValueError("mode must be online, offline or preview")
        if not all(
            isinstance(value, str) and value.strip() for value in (agent, environment, identity)
        ):
            raise ValueError("agent, environment and identity are required")
        parsed_release_id = UUID(str(release_id)) if release_id is not None else None
        if mode != "online" and parsed_release_id is None:
            raise ValueError(f"{mode} mode requires an explicit release_id")
        parsed_run_id = UUID(str(client_run_id)) if client_run_id is not None else uuid.uuid4()
        return Run(
            client=self,
            agent=agent,
            environment=environment,
            identity=identity,
            mode=mode,
            requested_release_id=parsed_release_id,
            client_run_id=parsed_run_id,
            telemetry_sink=telemetry_sink,
        )

    def flush(self) -> None:
        adapter = self._flagsmith
        if adapter is not None:
            adapter.flush()

    def _get_flagsmith(self) -> FlagsmithAdapter:
        if self._flagsmith is None:
            self._flagsmith = FlagsmithAdapter.create(
                environment_key=self._flagsmith_environment_key,
                api_url=self._flagsmith_api_url,
                events_url=self._flagsmith_events_url,
            )
        return self._flagsmith

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        try:
            return self._transport.request(method, path, json_body=json_body, headers=headers)
        except RuntimeApiError:
            raise
        except Exception as exc:
            raise RuntimeApiError("runtime API request failed") from exc

    @staticmethod
    def _parse_release(value: Mapping[str, Any] | ReleaseEnvelope) -> ReleaseEnvelope:
        if isinstance(value, ReleaseEnvelope):
            return value
        return ReleaseEnvelope.parse(dict(value))


class Run:
    def __init__(
        self,
        *,
        client: Client,
        agent: str,
        environment: str,
        identity: str,
        mode: Mode,
        requested_release_id: UUID | None,
        client_run_id: UUID,
        telemetry_sink: TelemetrySink | None,
    ):
        self._client = client
        self.agent = agent
        self.environment = environment
        self._identity = identity
        self.mode = mode
        self.requested_release_id = requested_release_id
        self.client_run_id = client_run_id
        self._telemetry_sink = telemetry_sink
        self._release: ReleaseEnvelope | None = None
        self._assignment: Assignment | None = None
        self._entered = False
        self._finished = False
        self._status = "failed"
        self._success: bool | None = None
        self._input_tokens: int | None = None
        self._output_tokens: int | None = None
        self._error_code: str | None = None
        self._trace_events: list[dict[str, Any]] = []
        self._native = {
            "exposure_attempted": 0,
            "conversion_attempted": 0,
            "flush_requested": False,
            "delivery_acknowledged": None,
            "enqueue_error": None,
            "flush_error": None,
        }
        self.telemetry_error: str | None = None
        self._started_at: float | None = None
        self._latency_ms: int | None = None

    @property
    def release(self) -> ReleaseEnvelope:
        self._require_started()
        assert self._release is not None
        return self._release

    @property
    def config(self):
        return self.release.manifest

    @property
    def assignment(self) -> Assignment:
        self._require_started()
        assert self._assignment is not None
        return self._assignment

    @property
    def native_events(self) -> NativeEventSummary:
        return NativeEventSummary.model_validate(
            {
                key: self._native[key]
                for key in (
                    "exposure_attempted",
                    "conversion_attempted",
                    "flush_requested",
                    "delivery_acknowledged",
                    "enqueue_error",
                    "flush_error",
                )
            }
        )

    @property
    def tools_used(self) -> tuple[str, ...]:
        return tuple(
            event["payload"]["name"]
            for event in self._trace_events
            if event["payload"]["status"] == "success"
        )

    @property
    def trace_events(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._trace_events)

    def __enter__(self) -> Self:
        if self._entered:
            raise RuntimeResolutionError("run context cannot be entered twice")
        if self.mode == "online":
            self._resolve_online()
        else:
            self._resolve_explicit()
        self._entered = True
        self._started_at = time.monotonic()
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        if not self._entered:
            return False
        if not self._finished:
            self._status = "failed"
            self._success = None
            self._error_code = "runtime_exception" if exc_type else "run_not_finished"
            self._finished = True
        if self._started_at is not None:
            self._latency_ms = max(0, round((time.monotonic() - self._started_at) * 1000))

        self._flush_native_events()
        if self.mode != "preview":
            self._send_telemetry()
        if exc_type is None and self.telemetry_error and self._client.fail_on_telemetry_error:
            raise RuntimeApiError("run telemetry delivery failed") from None
        return False

    def finish(
        self,
        *,
        success: bool,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        self._require_started()
        if self._finished:
            raise RuntimeResolutionError("run is already finished")
        if type(success) is not bool:
            raise ValueError("success must be a boolean")
        for label, value in (("input_tokens", input_tokens), ("output_tokens", output_tokens)):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"{label} must be a non-negative integer")
        self._status = "completed"
        self._success = success
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self._finished = True
        if success and self.assignment.source == "experiment" and self.assignment.metric_key:
            self._native["conversion_attempted"] += 1
            try:
                self._client._get_flagsmith().record_conversion(
                    event_name=self.assignment.metric_key,
                    identity=self._identity,
                )
            except FlagsmithError:
                self._native["enqueue_error"] = "conversion_enqueue_failed"

    def record_tool(
        self,
        name: str,
        duration_ms: int,
        status: Literal["success", "error", "timeout"],
        sanitized_metadata: Mapping[str, Any] | None = None,
    ) -> None:
        self._require_started()
        if self._finished:
            raise RuntimeResolutionError("cannot record tools after run.finish")
        if name not in self.config.tools:
            raise ValueError("tool is not in the pinned release allowlist")
        if type(duration_ms) is not int or duration_ms < 0:
            raise ValueError("duration_ms must be a non-negative integer")
        if status not in {"success", "error", "timeout"}:
            raise ValueError("status must be success, error or timeout")
        metadata = _sanitize_metadata(sanitized_metadata or {})
        event = {
            "sequence": len(self._trace_events) + 1,
            "type": "tool_completed",
            "payload": {
                "name": name,
                "duration_ms": duration_ms,
                "status": status,
                "metadata": metadata,
            },
        }
        self._trace_events.append(event)

    def _resolve_explicit(self) -> None:
        assert self.requested_release_id is not None
        response = self._client._request("GET", f"/runtime/releases/{self.requested_release_id}")
        release = self._parse_release(response)
        self._check_release_agent(release)
        self._release = release
        self._assignment = Assignment(
            source="offline",
            release_id=release.id,
            flag_value=str(release.id),
        )

    def _resolve_online(self) -> None:
        try:
            descriptor = self._get_descriptor()
        except RuntimeApiError as exc:
            if self._is_transient(exc):
                self._use_fallback(exc, descriptor=None)
                return
            raise
        except RuntimeScopeError:
            raise
        except RuntimeResolutionError as exc:
            self._use_fallback(exc, descriptor=None)
            return
        try:
            adapter = self._client._get_flagsmith()
            evaluation = adapter.evaluate(self._identity, descriptor.flag_name)
            if not evaluation.enabled:
                raise RuntimeResolutionError("release flag is disabled")
            try:
                release_id = UUID(evaluation.value)
            except ValueError as exc:
                raise RuntimeResolutionError("Flagsmith value is not a release UUID") from exc
            self._validate_native_experiment(descriptor.experiment, evaluation, release_id)
            source = "experiment" if evaluation.enrolled else "regular"
            resolution = self._resolve_assignment(
                release_id,
                assignment_source=source,
                evaluation=evaluation,
            )
            release = self._parse_release(resolution.release)
            self._check_release_agent(release)
            if release.id != release_id or resolution.assignment.release_id != release_id:
                raise RuntimeResolutionError("resolved release does not match Flagsmith value")
            if resolution.assignment.source != ("experiment" if evaluation.enrolled else "regular"):
                raise RuntimeResolutionError(
                    "assignment source does not match Flagsmith evaluation"
                )
            if (
                resolution.assignment.variant_key
                != (evaluation.variant_key if evaluation.enrolled else None)
                or resolution.assignment.experiment_id
                != (descriptor.experiment.id if evaluation.enrolled else None)
                or resolution.assignment.flagsmith_experiment_id
                != (evaluation.experiment_id if evaluation.enrolled else None)
            ):
                raise RuntimeResolutionError("assignment attestation does not match Flagsmith")
            if not _same_descriptor(descriptor, resolution):
                raise RuntimeResolutionError("runtime descriptor changed during assignment")
        except RuntimeScopeError:
            raise
        except (
            RuntimeApiError,
            RuntimeResolutionError,
            ReleaseValidationError,
            FlagsmithError,
        ) as exc:
            if isinstance(exc, RuntimeApiError) and not self._is_assignment_fallback_error(exc):
                raise
            self._use_fallback(exc, descriptor=descriptor)
            return

        self._release = release
        metric_key = descriptor.experiment.metric_key if evaluation.enrolled else None
        self._assignment = Assignment(
            source="experiment" if evaluation.enrolled else "regular",
            release_id=release.id,
            flag_value=evaluation.value,
            variation_key=evaluation.variant_key if evaluation.enrolled else None,
            metric_key=metric_key,
            experiment_id=descriptor.experiment.id if evaluation.enrolled else None,
            flagsmith_experiment_id=(evaluation.experiment_id if evaluation.enrolled else None),
        )
        if evaluation.enrolled:
            assert descriptor.experiment is not None
            self._native["exposure_attempted"] += 1
            try:
                self._client._get_flagsmith().record_exposure(
                    flag_name=descriptor.flag_name,
                    identity=self._identity,
                    variant_key=evaluation.variant_key or "",
                    experiment_id=evaluation.experiment_id,
                )
            except FlagsmithError:
                self._native["enqueue_error"] = "exposure_enqueue_failed"
                raise

    def _get_descriptor(self) -> RuntimeDescriptor:
        try:
            value = self._client._request(
                "POST",
                "/runtime/resolve",
                json_body={"agent_slug": self.agent, "environment": self.environment},
            )
            descriptor = RuntimeDescriptor.model_validate(value)
        except ValidationError as exc:
            raise RuntimeResolutionError("invalid runtime descriptor") from exc
        if descriptor.agent_slug != self.agent or descriptor.environment != self.environment:
            raise RuntimeScopeError("runtime descriptor scope does not match request")
        return descriptor

    def _resolve_assignment(
        self,
        release_id: UUID,
        *,
        assignment_source: Literal["experiment", "regular", "fallback"],
        evaluation: FlagEvaluation | None = None,
    ) -> RuntimeResolution:
        body = {
            "agent_slug": self.agent,
            "environment": self.environment,
            "evaluated_release_id": str(release_id),
            "assignment_source": assignment_source,
        }
        if assignment_source == "experiment":
            if (
                evaluation is None
                or evaluation.variant_key is None
                or evaluation.experiment_id is None
            ):
                raise RuntimeResolutionError("experiment assignment attestation is incomplete")
            if (
                not isinstance(evaluation.experiment_id, int)
                or isinstance(evaluation.experiment_id, bool)
                or evaluation.experiment_id < 1
            ):
                raise RuntimeResolutionError("Flagsmith experiment ID is not a positive integer")
            body["variant_key"] = evaluation.variant_key
            body["flagsmith_experiment_id"] = evaluation.experiment_id
        try:
            value = self._client._request("POST", "/runtime/resolve", json_body=body)
            return RuntimeResolution.model_validate(value)
        except ValidationError as exc:
            raise RuntimeResolutionError("invalid runtime resolution response") from exc

    def _validate_native_experiment(
        self,
        descriptor_experiment: ExperimentDescriptor | None,
        evaluation: FlagEvaluation,
        release_id: UUID,
    ) -> None:
        if not evaluation.enrolled:
            return
        if descriptor_experiment is None:
            raise RuntimeResolutionError(
                "Flagsmith reports enrollment without a verified experiment"
            )
        if evaluation.experiment_id is None:
            raise RuntimeResolutionError("Flagsmith experiment ID is missing")
        if str(evaluation.experiment_id) != descriptor_experiment.flagsmith_experiment_id:
            raise RuntimeResolutionError("Flagsmith experiment does not match runtime descriptor")
        if not evaluation.variant_key:
            raise RuntimeResolutionError("enrolled identity has no Flagsmith variation key")
        variation = next(
            (
                item
                for item in descriptor_experiment.variations
                if item.key == evaluation.variant_key
            ),
            None,
        )
        if variation is None or variation.release_id != release_id:
            raise RuntimeResolutionError("Flagsmith variation key does not match release value")

    def _use_fallback(self, cause: Exception, *, descriptor: RuntimeDescriptor | None) -> None:
        release = self._client._fallback
        if release is None:
            raise cause
        self._check_release_agent(release)
        if descriptor and release.id != descriptor.stable_release_id:
            raise RuntimeResolutionError(
                "configured fallback is not the environment stable release"
            )
        if descriptor is not None:
            try:
                resolution = self._resolve_assignment(
                    release.id,
                    assignment_source="fallback",
                )
                if not _same_descriptor(descriptor, resolution):
                    raise RuntimeResolutionError("runtime descriptor changed during fallback")
                server_release = self._parse_release(resolution.release)
                self._check_release_agent(server_release)
                if (
                    resolution.assignment.source != "fallback"
                    or resolution.assignment.release_id != release.id
                    or resolution.assignment.variant_key is not None
                    or resolution.assignment.experiment_id is not None
                    or resolution.assignment.flagsmith_experiment_id is not None
                    or server_release.id != release.id
                    or server_release.sha256 != release.sha256
                ):
                    raise RuntimeResolutionError("server rejected configured stable fallback")
                release = server_release
            except RuntimeScopeError:
                raise
            except RuntimeApiError as exc:
                if not self._is_transient(exc):
                    raise
        self._release = release
        self._assignment = Assignment(
            source="fallback",
            release_id=release.id,
            flag_value=str(release.id),
        )

    def _is_transient(self, error: RuntimeApiError) -> bool:
        return error.status_code is None or error.status_code >= 500

    def _is_assignment_fallback_error(self, error: RuntimeApiError) -> bool:
        return error.status_code is None or error.status_code == 404 or error.status_code >= 500

    def _check_release_agent(self, release: ReleaseEnvelope) -> None:
        if release.manifest.agent_slug != self.agent:
            raise RuntimeScopeError("release belongs to a different agent")

    def _flush_native_events(self) -> None:
        if not (self._native["exposure_attempted"] or self._native["conversion_attempted"]):
            return
        self._native["flush_requested"] = True
        try:
            self._client._get_flagsmith().flush()
        except FlagsmithError:
            self._native["flush_error"] = "flagsmith_flush_failed"

    def _send_telemetry(self) -> None:
        assert self._release is not None
        assert self._assignment is not None
        payload = {
            "client_run_id": str(self.client_run_id),
            "agent_slug": self.agent,
            "environment": self.environment,
            "identity_hash": identity_hash(self._identity),
            "release_id": str(self._release.id),
            "release_hash": self._release.sha256,
            "mode": self.mode,
            "assignment": self._assignment.model_dump(mode="json"),
            "status": self._status,
            "success": self._success,
            "input_tokens": self._input_tokens,
            "output_tokens": self._output_tokens,
            "latency_ms": self._latency_ms,
            "error_code": self._error_code,
            "trace_events": self._trace_events,
        }
        try:
            if self._telemetry_sink:
                payload["native_events"] = self.native_events.model_dump(mode="json")
                self._telemetry_sink(payload)
            else:
                self._client._request(
                    "POST",
                    "/runtime/runs",
                    json_body=payload,
                    headers={"Idempotency-Key": str(self.client_run_id)},
                )
        except Exception:  # noqa: BLE001
            self.telemetry_error = "runtime_telemetry_delivery_failed"

    def _parse_release(self, value: Any) -> ReleaseEnvelope:
        try:
            return ReleaseEnvelope.parse(value)
        except ReleaseValidationError:
            raise
        except Exception as exc:
            raise ReleaseValidationError("invalid or unverified release manifest") from exc

    def _require_started(self) -> None:
        if not self._entered or self._release is None or self._assignment is None:
            raise RuntimeResolutionError("run must be entered before accessing its pinned config")


def _same_descriptor(descriptor: RuntimeDescriptor, resolution: RuntimeResolution) -> bool:
    return (
        descriptor.agent_slug == resolution.agent_slug
        and descriptor.environment == resolution.environment
        and descriptor.flag_name == resolution.flag_name
        and descriptor.stable_release_id == resolution.stable_release_id
        and descriptor.experiment == resolution.experiment
    )


def _sanitize_metadata(value: Mapping[str, Any]) -> dict[str, Any]:
    forbidden = ("authorization", "password", "secret", "token", "api_key", "credential")

    def clean(item: Any) -> Any:
        if isinstance(item, Mapping):
            return {
                str(key): (
                    "[redacted]"
                    if any(word in str(key).lower() for word in forbidden)
                    else clean(val)
                )
                for key, val in item.items()
                if isinstance(key, str)
            }
        if isinstance(item, (list, tuple)):
            return [clean(val) for val in item[:100]]
        if item is None or isinstance(item, (str, int, float, bool)):
            return item
        raise ValueError("tool metadata must contain JSON values")

    result = clean(value)
    try:
        size = len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise ValueError("tool metadata must be finite JSON") from exc
    if size > 4096:
        raise ValueError("tool metadata exceeds 4096 bytes")
    return result
