"""Synchronous, bounded experiment worker entry point for the backend queue."""

from __future__ import annotations

import hashlib
import math
import random
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Mapping, Protocol

from .evaluator import evaluate_result

_ID_NAMESPACE = uuid.UUID("3b22ca09-6952-4e6e-b783-3055a5cdb982")


class WorkerJobError(RuntimeError):
    """A bounded job could not complete under its declared contract."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RunSession(Protocol):
    config: Mapping[str, Any]
    release: Any
    assignment: Mapping[str, Any]
    client_run_id: str

    def finish(
        self,
        *,
        success: bool,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None: ...


class RuntimeBridge(Protocol):
    def open_run(
        self,
        *,
        agent_slug: str,
        environment: str,
        identity: str,
        mode: str,
        release_id: str | None = None,
        client_run_id: str,
        telemetry_sink: Callable[[Mapping[str, Any]], None],
    ) -> AbstractContextManager[RunSession]: ...

    def execute_task(
        self,
        run: RunSession,
        task_input: Mapping[str, Any],
        tool_fixtures: Mapping[str, Any],
        max_tokens: int,
        max_calls: int,
    ) -> Any: ...


@dataclass(frozen=True)
class Attempt:
    task: Mapping[str, Any]
    arm: str | None
    release: Mapping[str, Any] | None
    pair_id: str | None
    identity: str
    client_run_id: str
    mode: str
    token_limit: int
    call_limit: int


@dataclass
class AttemptResult:
    record: dict[str, Any]
    client_run_id: str


def make_run_job(runtime_factory: RuntimeBridge | Callable[[], RuntimeBridge]):
    """Bind a thread-safe runtime factory and return the backend's worker callable.

    A runtime factory is needed for concurrency above one so SDK/provider clients
    are not shared across worker threads. A runtime instance is accepted for
    single-threaded fake runs.
    """
    def run_job(
        job_id: str,
        job_spec: Mapping[str, Any],
        persist_run: Callable[[Mapping[str, Any]], None],
        report_progress: Callable[[int, int, int], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        spec = _validate_job(job_id, job_spec)
        spec["job_id"] = job_id
        mode = spec["mode"]
        limit = spec["limit"]
        total = limit * (2 if mode == "offline" else 1)
        concurrency = spec["concurrency"]
        token_limit = spec["max_total_tokens"] // total
        call_limit = spec["max_provider_calls"] // total
        if token_limit < 1:
            raise WorkerJobError(
                "token_budget_too_small",
                "max_total_tokens must allow at least one token per planned attempt",
            )
        if call_limit < 1:
            raise WorkerJobError(
                "call_budget_too_small",
                "max_provider_calls must allow at least one call per planned attempt",
            )
        if spec.get("max_cost_usd") is not None:
            max_job_cost = None
            try:
                cost_runtime = runtime_factory if hasattr(runtime_factory, "open_run") else runtime_factory()
                max_job_cost = getattr(cost_runtime, "max_job_cost_usd", None)
                cost_bound = max_job_cost(spec) if callable(max_job_cost) else None
            except Exception:
                cost_bound = None
            if not callable(max_job_cost):
                raise WorkerJobError(
                    "cost_ceiling_unverifiable",
                    "a cost ceiling requires a verified provider pre-call cost bound",
                )
            try:
                numeric_bound = float(cost_bound)
            except (TypeError, ValueError):
                numeric_bound = math.nan
            if not math.isfinite(numeric_bound) or numeric_bound < 0:
                raise WorkerJobError(
                    "cost_ceiling_unverifiable",
                    "runtime did not provide a finite nonnegative provider cost bound",
                )
            if numeric_bound > float(spec["max_cost_usd"]):
                raise WorkerJobError(
                    "cost_ceiling_exceeded",
                    "verified provider cost bound exceeds max_cost_usd",
                )

        tasks = _select_tasks(spec["dataset"]["tasks"], limit, spec["seed"])
        attempts = _build_attempts(job_id, spec, tasks, token_limit, call_limit)
        report_progress(0, total, 0)
        if callable(runtime_factory) and not hasattr(runtime_factory, "open_run"):
            runtime_builder = runtime_factory
        else:
            runtime_builder = None
            if concurrency > 1:
                raise WorkerJobError(
                    "runtime_factory_required",
                    "concurrency above one requires a runtime factory",
                )

        local = threading.local()

        def get_runtime() -> RuntimeBridge:
            if not hasattr(local, "runtime"):
                local.runtime = runtime_builder() if runtime_builder else runtime_factory
            return local.runtime

        persisted = 0
        attempted = 0
        incomplete_reason: str | None = None
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            pending: dict[Future[AttemptResult], Attempt] = {}
            next_attempt = 0
            while next_attempt < len(attempts) or pending:
                while next_attempt < len(attempts) and len(pending) < concurrency:
                    if is_cancelled():
                        incomplete_reason = "cancelled"
                        next_attempt = len(attempts)
                        break
                    attempt = attempts[next_attempt]
                    next_attempt += 1
                    attempted += 1
                    pending[executor.submit(_execute_attempt, get_runtime, spec, attempt)] = attempt
                    report_progress(persisted, total, attempted)
                if not pending:
                    break
                completed = next(as_completed(tuple(pending)))
                result = completed.result()
                del pending[completed]
                persist_run(result.record)
                persisted += 1
                report_progress(persisted, total, attempted)
                if is_cancelled():
                    incomplete_reason = "cancelled"
                    # Do not queue more work. Already-running attempts are drained below.
                    next_attempt = len(attempts)

        if persisted != total:
            incomplete_reason = incomplete_reason or "attempts_not_completed"
            raise WorkerJobError(
                incomplete_reason,
                f"job incomplete: attempted={attempted}, persisted={persisted}, planned={total}",
            )

    return run_job


def _validate_job(job_id: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    if not job_id:
        raise WorkerJobError("invalid_job_id", "job_id is required")
    spec = dict(raw)
    mode = spec.get("mode")
    if mode not in {"offline", "online"}:
        raise WorkerJobError("invalid_mode", "mode must be offline or online")
    for key in ("experiment_id", "agent_slug", "environment", "control", "treatment", "dataset"):
        if key not in spec:
            raise WorkerJobError("invalid_job_spec", f"missing job_spec field: {key}")
    for key in ("limit", "concurrency", "max_total_tokens", "max_provider_calls", "seed"):
        value = spec.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise WorkerJobError("invalid_job_spec", f"{key} must be an integer")
    if spec["limit"] < 1 or spec["max_total_tokens"] < 1 or spec["max_provider_calls"] < 1:
        raise WorkerJobError("invalid_job_spec", "limit and budget ceilings must be positive")
    max_cost = spec.get("max_cost_usd")
    if max_cost is not None and (
        not isinstance(max_cost, (int, float, Decimal))
        or isinstance(max_cost, bool)
        or not math.isfinite(max_cost)
        or max_cost < 0
    ):
        raise WorkerJobError("invalid_job_spec", "max_cost_usd must be a finite nonnegative number")
    if max_cost is not None:
        spec["max_cost_usd"] = float(max_cost)
    if not 1 <= spec["concurrency"] <= 8:
        raise WorkerJobError("invalid_concurrency", "concurrency must be between 1 and 8")
    for arm in ("control", "treatment"):
        release = spec[arm]
        if not isinstance(release, Mapping) or not all(key in release for key in ("release_id", "sha256", "manifest")):
            raise WorkerJobError("invalid_release_snapshot", f"{arm} release snapshot is incomplete")
    dataset = spec["dataset"]
    if not isinstance(dataset, Mapping) or not isinstance(dataset.get("tasks"), list):
        raise WorkerJobError("invalid_dataset_snapshot", "dataset snapshot must contain task rows")
    if spec["limit"] > len(dataset["tasks"]):
        raise WorkerJobError("limit_exceeds_dataset", "limit exceeds available dataset tasks")
    if spec["mode"] == "online" and not spec["experiment_id"]:
        raise WorkerJobError("online_experiment_required", "online runs require a native experiment")
    return spec


def _select_tasks(tasks: list[Mapping[str, Any]], limit: int, seed: int) -> list[Mapping[str, Any]]:
    selected = list(tasks)
    rng = random.Random(seed)
    rng.shuffle(selected)
    return selected[:limit]


def _build_attempts(
    job_id: str,
    spec: Mapping[str, Any],
    tasks: list[Mapping[str, Any]],
    token_limit: int,
    call_limit: int,
) -> list[Attempt]:
    mode = spec["mode"]
    rng = random.Random(spec["seed"])
    attempts: list[Attempt] = []
    for task in tasks:
        task_key = str(task.get("id") or task.get("external_id") or task.get("task_id") or "")
        if not task_key or not isinstance(task.get("input"), Mapping) or not isinstance(task.get("expected"), Mapping):
            raise WorkerJobError("invalid_dataset_task", "each task requires id, input, and expected objects")
        pair_id = task_key if mode == "offline" else None
        identity = f"heimdall-synthetic:{spec['experiment_id']}:{job_id}:{task_key}"
        if mode == "online":
            attempts.append(
                Attempt(
                    task=task,
                    arm=None,
                    release=None,
                    pair_id=None,
                    identity=identity,
                    client_run_id=str(uuid.uuid5(_ID_NAMESPACE, f"{job_id}:{task_key}:online:online")),
                    mode=mode,
                    token_limit=token_limit,
                    call_limit=min(
                        call_limit,
                        _manifest_call_limit(spec["control"]["manifest"], call_limit),
                        _manifest_call_limit(spec["treatment"]["manifest"], call_limit),
                    ),
                )
            )
            continue
        arms = [("control", spec["control"]), ("treatment", spec["treatment"])]
        rng.shuffle(arms)
        for arm, release in arms:
            attempts.append(
                Attempt(
                    task=task,
                    arm=arm,
                    release=release,
                    pair_id=pair_id,
                    identity=identity,
                    client_run_id=str(uuid.uuid5(_ID_NAMESPACE, f"{job_id}:{task_key}:offline:{arm}")),
                    mode=mode,
                    token_limit=min(token_limit, _manifest_token_limit(release["manifest"], token_limit)),
                    call_limit=min(call_limit, _manifest_call_limit(release["manifest"], call_limit)),
                )
            )
    return attempts


def _execute_attempt(
    get_runtime: Callable[[], RuntimeBridge], spec: Mapping[str, Any], attempt: Attempt
) -> AttemptResult:
    task = attempt.task
    task_id = task.get("task_id") or task["id"]
    identity_hash = hashlib.sha256(attempt.identity.encode()).hexdigest()
    telemetry: dict[str, Any] = {}

    def capture_telemetry(payload: Mapping[str, Any]) -> None:
        telemetry.update(_safe_mapping(payload))

    run: RunSession | None = None
    runtime: RuntimeBridge | None = None
    output: Any = None
    result: Any = None
    evaluation: dict[str, Any] = {"success": False, "error_code": "run_failed"}
    execution_error: str | None = None
    execution_started = False
    finish_called = False
    start = time.perf_counter()
    try:
        runtime = get_runtime()
        run_context = runtime.open_run(
            agent_slug=spec["agent_slug"],
            environment=spec["environment"],
            identity=attempt.identity,
            mode=attempt.mode,
            release_id=attempt.release["release_id"] if attempt.release else None,
            client_run_id=attempt.client_run_id,
            telemetry_sink=capture_telemetry,
        )
        with _capture_close_errors(run_context, lambda: telemetry.__setitem__("close_error", True)) as run:
            actual_release = _release_snapshot(run.release)
            actual_assignment = _assignment(run.assignment)
            if attempt.mode == "offline" and actual_release.get("release_id") != attempt.release["release_id"]:
                execution_error = "offline_release_mismatch"
                raise RuntimeError(execution_error)
            execution_started = True
            result = runtime.execute_task(
                run,
                task["input"],
                task.get("tool_fixtures", {}),
                _manifest_token_limit(actual_release.get("manifest"), attempt.token_limit),
                _manifest_call_limit(actual_release.get("manifest"), attempt.call_limit),
            )
            output = _result_value(result, "output")
            tools_used = _result_value(result, "tools_used", ())
            evaluation = evaluate_result(
                output,
                task["expected"],
                required_tools=task.get("required_tools", ()),
                tools_used=tools_used,
            )
            finish_called = True
            try:
                run.finish(
                    success=evaluation["success"],
                    input_tokens=_result_token_count(result, "tokens_in", "input_tokens"),
                    output_tokens=_result_token_count(result, "tokens_out", "output_tokens"),
                )
            except Exception:
                # A native event delivery failure does not change the deterministic task result.
                telemetry["finish_error"] = True
    except Exception as exc:
        execution_error = execution_error or _error_code(exc)
        telemetry.update(_exception_usage(exc))
        if run is not None and not finish_called:
            finish_called = True
            try:
                run.finish(success=False)
            except Exception:
                telemetry["finish_error"] = True

    elapsed_ms = max(0, round((time.perf_counter() - start) * 1000))
    if result is not None:
        if _result_value(result, "latency_ms") is not None:
            elapsed_ms = max(0, int(_result_value(result, "latency_ms")))
        tokens_in = _result_token_count(result, "tokens_in", "input_tokens")
        tokens_out = _result_token_count(result, "tokens_out", "output_tokens")
        cost = _optional_float(_result_value(result, "cost_usd"))
        provider_calls = _optional_int(_result_value(result, "provider_calls"))
        provider_http_requests = _optional_int(_result_value(result, "provider_http_requests"))
        preflight_input_tokens_estimate = _optional_int(
            _result_value(result, "preflight_input_tokens_estimate")
        )
        trace_events = _safe_trace_events(_result_value(result, "trace_events", ()))
    else:
        tokens_in = _optional_int(telemetry.get("tokens_in", telemetry.get("input_tokens")))
        tokens_out = _optional_int(telemetry.get("tokens_out", telemetry.get("output_tokens")))
        cost = _optional_float(telemetry.get("cost_usd"))
        provider_calls = _optional_int(telemetry.get("provider_calls"))
        provider_http_requests = _optional_int(telemetry.get("provider_http_requests"))
        preflight_input_tokens_estimate = _optional_int(telemetry.get("preflight_input_tokens_estimate"))
        trace_events = _safe_trace_events(telemetry.get("trace_events", ()))

    actual_release = _release_snapshot(getattr(run, "release", None)) if run is not None else {}
    actual_assignment = _assignment(getattr(run, "assignment", None)) if run is not None else {"source": "unresolved"}
    native_events = _native_events(
        (getattr(run, "native_events", None) if run is not None else None) or telemetry.get("native_events")
    )
    if "finish_error" in telemetry or "close_error" in telemetry:
        native_events["flush_errors"] = max(1, native_events.get("flush_errors", 0))
    if native_events:
        actual_assignment["native_events"] = native_events

    arm = attempt.arm
    if attempt.mode == "online":
        assignment_source = actual_assignment.get("source")
        if assignment_source in (None, "unresolved", "unassigned"):
            actual_assignment = {"source": "unassigned"}
            if native_events:
                actual_assignment["native_events"] = native_events
            assigned_release_id = None
        else:
            assigned_release_id = actual_release.get("release_id") or actual_assignment.get("release_id")
        arm = _arm_for_release(assigned_release_id, spec)
        if actual_assignment.get("source") != "unassigned":
            actual_assignment["arm"] = arm
            actual_assignment["release_id"] = assigned_release_id
        if actual_assignment.get("source") != "experiment" and actual_assignment.get("source") != "unassigned":
            actual_assignment["fallback"] = assignment_source == "fallback"
    else:
        actual_assignment = {"source": "offline", "arm": arm, "pair_id": attempt.pair_id}

    if execution_error is None and evaluation.get("success") is False:
        error_code = evaluation.get("error_code")
    else:
        error_code = execution_error
    if attempt.mode == "online" and actual_assignment.get("source") == "unassigned":
        release_id = None
        release_hash = None
    else:
        release_id = actual_release.get("release_id") or (attempt.release or {}).get("release_id")
        release_hash = actual_release.get("sha256") or (attempt.release or {}).get("sha256")
    if execution_started:
        success: bool | None = bool(evaluation.get("success")) if execution_error is None and output is not None else False
    else:
        success = None
    record = {
        "client_run_id": str(getattr(run, "client_run_id", attempt.client_run_id)),
        "job_id": spec.get("job_id"),
        "experiment_id": spec["experiment_id"],
        "task_id": task_id,
        "agent_id": spec.get("agent_id"),
        "environment_id": spec.get("environment_id"),
        "identity_hash": identity_hash,
        "release_id": release_id,
        "release_hash": release_hash,
        "mode": attempt.mode,
        "assignment": actual_assignment,
        "status": "failed" if execution_error else "completed",
        "success": success,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost": cost,
        "provider_calls": provider_calls,
        "provider_http_requests": provider_http_requests,
        "preflight_input_tokens_estimate": preflight_input_tokens_estimate,
        "latency_ms": elapsed_ms,
        "error_code": error_code,
        "evaluation": evaluation,
        "trace_events": trace_events,
    }
    return AttemptResult(record=record, client_run_id=record["client_run_id"])


def _manifest_token_limit(manifest: Any, default: int) -> int:
    harness = _object_field(manifest, "harness")
    limit = _object_field(harness, "max_total_tokens")
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        return min(default, limit)
    return default


def _manifest_call_limit(manifest: Any, default: int) -> int:
    harness = _object_field(manifest, "harness")
    limit = _object_field(harness, "max_steps")
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        return min(default, limit)
    return default


def _release_snapshot(value: Any) -> dict[str, Any]:
    source = {key: _object_field(value, key) for key in ("id", "release_id", "sha256", "manifest")}
    release_id = source.get("release_id") or source.get("id")
    return {
        "release_id": str(release_id) if isinstance(release_id, uuid.UUID) else release_id,
        "sha256": source.get("sha256"),
        "manifest": source.get("manifest"),
    }


def _assignment(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        source = value
    else:
        source = {key: getattr(value, key, None) for key in ("source", "release_id", "flag_value", "variation_key", "experiment_id")}
    allowed = ("source", "release_id", "flag_value", "variation_key", "experiment_id")
    return {key: source[key] for key in allowed if source.get(key) is not None}


def _result_value(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _result_token_count(value: Any, persisted_name: str, runtime_name: str) -> int | None:
    count = _result_value(value, persisted_name)
    if count is None:
        count = _result_value(value, runtime_name)
    return _optional_int(count)


def _exception_usage(exc: Exception) -> dict[str, Any]:
    usage = {}
    integer_fields = {
        "provider_calls": "provider_calls",
        "http_requests": "provider_http_requests",
        "input_tokens": "tokens_in",
        "output_tokens": "tokens_out",
        "preflight_input_tokens_estimate": "preflight_input_tokens_estimate",
    }
    for source, target in integer_fields.items():
        value = _optional_int(_object_field(exc, source))
        if value is not None:
            usage[target] = value
    cost = _optional_float(_object_field(exc, "cost_usd"))
    if cost is not None:
        usage["cost_usd"] = cost
    return usage


def _object_field(value: Any, key: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(key)
    return getattr(value, key, None)


def _safe_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    allowed = (
        "tokens_in", "tokens_out", "input_tokens", "output_tokens", "cost_usd", "provider_calls", "provider_http_requests",
        "preflight_input_tokens_estimate", "error_code",
    )
    safe = {key: value[key] for key in allowed if key in value}
    if "trace_events" in value:
        safe["trace_events"] = _safe_trace_events(value["trace_events"])
    if value.get("native_events") is not None:
        safe["native_events"] = _native_events(value["native_events"])
    return safe


def _safe_trace_events(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, (list, tuple)):
        return []
    events = []
    allowed = ("type", "tool_name", "duration_ms", "status", "sequence")
    for event in value:
        if isinstance(event, Mapping):
            events.append({key: event[key] for key in allowed if key in event})
    return events


def _native_events(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    exposure_count = _object_field(value, "exposure_attempts")
    if exposure_count is None:
        exposure_count = _object_field(value, "exposure_attempted")
    conversion_count = _object_field(value, "conversion_attempts")
    if conversion_count is None:
        conversion_count = _object_field(value, "conversion_attempted")
    exposure_error = _safe_native_error(_object_field(value, "exposure_error") or _object_field(value, "enqueue_error"))
    conversion_error = _safe_native_error(_object_field(value, "conversion_error"))
    flush_error = _safe_native_error(_object_field(value, "flush_error"))
    flush_errors = _nonnegative_int(_object_field(value, "flush_errors")) + int(flush_error is not None)
    enqueue_errors = _nonnegative_int(_object_field(value, "enqueue_errors")) + int(exposure_error is not None or conversion_error is not None)
    result = {
        "exposure_attempts": _nonnegative_int(exposure_count),
        "conversion_attempts": _nonnegative_int(conversion_count),
        "flush_errors": flush_errors,
        "enqueue_errors": enqueue_errors,
    }
    flush_requested = _object_field(value, "flush_requested")
    if isinstance(flush_requested, bool):
        result["flush_requested"] = flush_requested
    if exposure_error or conversion_error:
        result["enqueue_error"] = exposure_error or conversion_error
    if flush_error:
        result["flush_error"] = flush_error
    return result


def _safe_native_error(value: Any) -> str | None:
    allowed = {
        "exposure_enqueue_failed",
        "conversion_enqueue_failed",
        "flagsmith_flush_failed",
    }
    return value if isinstance(value, str) and value in allowed else None


def _arm_for_release(release_id: Any, spec: Mapping[str, Any]) -> str | None:
    for arm in ("control", "treatment"):
        if release_id == spec[arm].get("release_id"):
            return arm
    return None


def _error_code(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code[:80]
    return type(exc).__name__.lower()[:80]


def _optional_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _optional_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)) or value < 0:
        return None
    return float(value)


def _nonnegative_int(value: Any) -> int:
    result = _optional_int(value)
    return result or 0


@contextmanager
def _capture_close_errors(context: AbstractContextManager, on_error: Callable[[], None]):
    run = context.__enter__()
    try:
        yield run
    except BaseException as error:
        try:
            context.__exit__(type(error), error, error.__traceback__)
        except Exception:
            on_error()
        raise
    else:
        try:
            context.__exit__(None, None, None)
        except Exception:
            on_error()
