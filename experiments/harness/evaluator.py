"""Deterministic evaluator and evidence-only benchmark summaries."""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Any, Iterable, Mapping

RESULT_FIELDS = ("decision", "reason_code", "order_id", "refund_amount_cents")


def evaluate_result(
    actual: Any,
    expected: Mapping[str, Any],
    required_tools: Iterable[str] = (),
    tools_used: Iterable[str] = (),
) -> dict[str, Any]:
    """Compare only the declared result schema and required tool evidence."""
    if not isinstance(actual, Mapping):
        return {
            "success": False,
            "field_matches": {},
            "missing_fields": list(RESULT_FIELDS),
            "unexpected_fields": [],
            "missing_tools": list(required_tools),
            "error_code": "invalid_result_type",
        }

    expected_keys = set(expected)
    actual_keys = set(actual)
    missing_fields = sorted(expected_keys - actual_keys)
    unexpected_fields = sorted(actual_keys - set(RESULT_FIELDS))
    field_matches = {
        field: actual.get(field) == expected[field]
        for field in expected_keys
        if field in actual
    }
    missing_tools = sorted(set(required_tools) - set(tools_used))
    success = not missing_fields and not unexpected_fields and all(field_matches.values()) and not missing_tools
    return {
        "success": success,
        "field_matches": field_matches,
        "missing_fields": missing_fields,
        "unexpected_fields": unexpected_fields,
        "missing_tools": missing_tools,
        "error_code": None if success else "deterministic_evaluation_failed",
    }


def wilson_interval(successes: int, count: int, z: float = 1.959963984540054) -> list[float] | None:
    if count <= 0:
        return None
    rate = successes / count
    z2 = z * z
    denominator = 1 + z2 / count
    center = (rate + z2 / (2 * count)) / denominator
    margin = z * math.sqrt((rate * (1 - rate) + z2 / (4 * count)) / count) / denominator
    return [max(0.0, center - margin), min(1.0, center + margin)]


def paired_bootstrap_interval(
    paired_differences: Iterable[int], seed: int, repetitions: int = 1000
) -> list[float] | None:
    """Percentile bootstrap of within-task treatment-minus-control success differences."""
    values = list(paired_differences)
    if not values:
        return None
    if repetitions < 1:
        raise ValueError("repetitions must be positive")
    rng = random.Random(seed)
    means = []
    for _ in range(repetitions):
        means.append(sum(rng.choice(values) for _ in values) / len(values))
    means.sort()
    return [_percentile(means, 0.025), _percentile(means, 0.975)]


def _percentile(sorted_values: list[float], fraction: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def build_report(
    *,
    experiment_id: str,
    mode: str,
    status: str,
    job_spec: Mapping[str, Any],
    run_records: Iterable[Mapping[str, Any]],
    attempted: int,
    persisted: int,
    job_id: str | None = None,
    incomplete_reason: str | None = None,
    seed: int = 0,
    native_result_snapshot: Mapping[str, Any] | None = None,
    native_results_status: str | None = None,
) -> dict[str, Any]:
    records = list(run_records)
    controls = job_spec["control"]
    treatments = job_spec["treatment"]
    releases = {"control": controls, "treatment": treatments}
    by_arm: dict[str, list[Mapping[str, Any]]] = {"control": [], "treatment": []}
    fallbacks = 0
    unmapped = 0
    aborted = 0
    for record in records:
        assignment = record.get("assignment") or {}
        if mode == "offline":
            arm = assignment.get("arm")
            if arm in by_arm:
                by_arm[arm].append(record)
            elif record.get("status") == "failed" and assignment.get("source") in {None, "unassigned", "unresolved"}:
                aborted += 1
            else:
                unmapped += 1
        elif assignment.get("source") == "experiment":
            arm = assignment.get("arm")
            if arm in by_arm:
                by_arm[arm].append(record)
            else:
                unmapped += 1
        elif assignment.get("source") == "fallback":
            fallbacks += 1
        elif record.get("status") == "failed" and assignment.get("source") in {None, "unassigned", "unresolved"}:
            aborted += 1
        else:
            unmapped += 1

    arms = {arm: _arm_summary(arm_records) for arm, arm_records in by_arm.items()}
    native = _native_summary(records, mode, fallbacks, unmapped, native_result_snapshot, native_results_status)
    comparison: dict[str, Any]
    if mode == "offline":
        control_by_task = {r.get("task_id"): r for r in by_arm["control"]}
        treatment_by_task = {r.get("task_id"): r for r in by_arm["treatment"]}
        paired = [
            _success(treatment_by_task[task_id]) - _success(control_by_task[task_id])
            for task_id in sorted(control_by_task.keys() & treatment_by_task.keys())
        ]
        delta = (sum(paired) / len(paired) * 100) if paired else None
        comparison = {
            "method": "paired_bootstrap_95",
            "paired_n": len(paired),
            "success_delta_pp": delta,
            "interval_95": (
                [value * 100 for value in paired_bootstrap_interval(paired, seed=seed)]
                if paired
                else None
            ),
            "bootstrap_repetitions": 1000,
        }
    else:
        control_rate = arms["control"]["success_rate"]
        treatment_rate = arms["treatment"]["success_rate"]
        comparison = {
            "method": "descriptive_wilson",
            "paired_n": None,
            "success_delta_pp": (
                (treatment_rate - control_rate) * 100
                if control_rate is not None and treatment_rate is not None
                else None
            ),
            "interval_95": None,
        }

    dataset = job_spec["dataset"]
    return {
        "experiment_id": experiment_id,
        "job_id": job_id,
        "mode": mode,
        "status": status,
        "dataset": {
            "id": dataset.get("id"),
            "checksum": dataset.get("checksum"),
            "generator_version": dataset.get("generator_version"),
            "seed": dataset.get("generator_seed"),
        },
        "releases": {
            arm: {
                "id": release.get("release_id"),
                "sha256": release.get("sha256"),
                "configured_model": _configured_model(release.get("manifest")),
            }
            for arm, release in releases.items()
        },
        "sample": {
            "planned": job_spec["limit"],
            "attempted": attempted,
            "persisted": persisted,
            "incomplete_reason": incomplete_reason,
            "excluded": {"fallback": fallbacks, "unmapped": unmapped, "aborted": aborted},
        },
        "limits": {
            "max_total_tokens": job_spec["max_total_tokens"],
            "max_provider_calls": job_spec["max_provider_calls"],
            "max_cost_usd": job_spec.get("max_cost_usd"),
        },
        "arms": arms,
        "comparison": comparison,
        "native": native,
        "limitations": _limitations(mode, status, records),
    }


def build_job_report(
    job_spec: Mapping[str, Any],
    runs: Iterable[Mapping[str, Any]],
    job_status: str,
    progress: Mapping[str, Any],
    *,
    job_id: str | None = None,
    incomplete_reason: str | None = None,
    native_result_snapshot: Mapping[str, Any] | None = None,
    native_results_status: str | None = None,
) -> dict[str, Any]:
    """Build a job-scoped report from backend-persisted data, without side effects."""
    records = list(runs)
    persisted = len(records)
    attempted = progress.get("attempted", max(persisted, int(progress.get("completed", 0))))
    incomplete_reason = incomplete_reason or progress.get("incomplete_reason") or job_spec.get("error_code")
    return build_report(
        experiment_id=str(job_spec["experiment_id"]),
        job_id=job_id or job_spec.get("job_id"),
        mode=str(job_spec["mode"]),
        status=job_status,
        job_spec=job_spec,
        run_records=records,
        attempted=int(attempted),
        persisted=persisted,
        incomplete_reason=incomplete_reason,
        seed=int(job_spec.get("seed", 0)),
        native_result_snapshot=native_result_snapshot,
        native_results_status=native_results_status,
    )


def _arm_summary(records: list[Mapping[str, Any]]) -> dict[str, Any]:
    successes = sum(_success(record) for record in records)
    count = len(records)
    latencies = sorted(
        int(record["latency_ms"])
        for record in records
        if isinstance(record.get("latency_ms"), (int, float))
    )
    token_values = [
        (record.get("tokens_in"), record.get("tokens_out")) for record in records
    ]
    unknown_token_runs = sum(input_tokens is None or output_tokens is None for input_tokens, output_tokens in token_values)
    input_total = _known_total(value[0] for value in token_values) if token_values and unknown_token_runs == 0 else None
    output_total = _known_total(value[1] for value in token_values) if token_values and unknown_token_runs == 0 else None
    total_tokens = input_total + output_total if input_total is not None and output_total is not None else None

    cost_values = [record.get("cost") for record in records]
    unknown_cost_runs = sum(value is None for value in cost_values)
    total_cost = _known_total(cost_values) if cost_values and unknown_cost_runs == 0 else None
    call_values = [record.get("provider_calls") for record in records]
    unknown_call_runs = sum(value is None for value in call_values)
    provider_calls_total = _known_total(call_values) if call_values and unknown_call_runs == 0 else None
    http_values = [record.get("provider_http_requests") for record in records]
    unknown_http_runs = sum(value is None for value in http_values)
    provider_http_requests_total = _known_total(http_values) if http_values and unknown_http_runs == 0 else None
    preflight_values = [record.get("preflight_input_tokens_estimate") for record in records]
    unknown_preflight_runs = sum(value is None for value in preflight_values)
    preflight_input_total = _known_total(preflight_values) if preflight_values and unknown_preflight_runs == 0 else None
    return {
        "n": count,
        "successes": successes,
        "failures": count - successes,
        "success_rate": successes / count if count else None,
        "wilson_95": wilson_interval(successes, count),
        "latency_ms": {
            "mean": sum(latencies) / len(latencies) if latencies else None,
            "p95": _nearest_rank(latencies, 0.95),
            "observed_runs": len(latencies),
        },
        "tokens": {
            "input_total": input_total,
            "output_total": output_total,
            "total": total_tokens,
            "unknown_runs": unknown_token_runs,
        },
        "cost_usd": {
            "total": total_cost,
            "cost_per_success": total_cost / successes if total_cost is not None and successes else None,
            "unknown_runs": unknown_cost_runs,
        },
        "provider_calls_total": provider_calls_total,
        "unknown_provider_call_runs": unknown_call_runs,
        "provider_http_requests_total": provider_http_requests_total,
        "unknown_provider_http_request_runs": unknown_http_runs,
        "preflight_input_tokens_estimate": {
            "total": preflight_input_total,
            "unknown_runs": unknown_preflight_runs,
        },
        "failure_categories": dict(
            Counter(
                record.get("error_code")
                or (record.get("evaluation") or {}).get("error_code")
                or "unspecified_failure"
                for record in records
                if not _success(record)
            )
        ),
    }


def _native_summary(
    records: list[Mapping[str, Any]],
    mode: str,
    fallbacks: int,
    unmapped: int,
    result_snapshot: Mapping[str, Any] | None = None,
    results_status: str | None = None,
) -> dict[str, Any]:
    if mode == "offline":
        return {
            "results_status": "not_applicable",
            "result_snapshot": None,
            "event_delivery_status": "not_applicable",
            "assignment_counts_by_arm": {"control": 0, "treatment": 0},
            "event_attempts": {"exposures": 0, "conversions": 0},
            "acknowledged": {"exposures": None, "conversions": None},
            "discrepancies": None,
            "fallback_runs": 0,
            "unmapped_runs": 0,
        }

    allowed_statuses = {"pending", "available", "error", "unavailable"}
    if results_status is not None and results_status not in allowed_statuses:
        raise ValueError("invalid native results status")
    if results_status == "available" and result_snapshot is None:
        raise ValueError("available native results require a result snapshot")
    arm_counts = {"control": 0, "treatment": 0}
    exposure_attempts = 0
    conversion_attempts = 0
    flush_errors = 0
    flush_requested = False
    for record in records:
        assignment = record.get("assignment") or {}
        if assignment.get("source") == "experiment" and assignment.get("arm") in arm_counts:
            arm_counts[assignment["arm"]] += 1
        native_events = assignment.get("native_events") or {}
        if native_events:
            exposure_attempts += int(native_events.get("exposure_attempts", 0))
            conversion_attempts += int(native_events.get("conversion_attempts", 0))
            flush_errors += int(native_events.get("flush_errors", 0)) + int(native_events.get("enqueue_errors", 0))
            flush_requested = flush_requested or native_events.get("flush_requested") is True
    return {
        "results_status": results_status or "pending",
        "result_snapshot": result_snapshot,
        "event_delivery_status": "error" if flush_errors else "pending" if flush_requested else "unavailable",
        "assignment_counts_by_arm": arm_counts,
        "event_attempts": {"exposures": exposure_attempts, "conversions": conversion_attempts},
        "acknowledged": {"exposures": None, "conversions": None},
        "discrepancies": None,
        "fallback_runs": fallbacks,
        "unmapped_runs": unmapped,
    }


def _limitations(mode: str, status: str, records: list[Mapping[str, Any]]) -> list[str]:
    limitations = ["Synthetic benchmark tasks; results do not establish customer outcomes or generalize to other providers."]
    if status != "completed":
        limitations.append("Collection is incomplete; planned sample size was not reached.")
    if any(record.get("cost") is None for record in records):
        limitations.append("One or more run costs are unknown; missing cost is not treated as zero.")
    if mode == "online":
        limitations.append("Native Flagsmith result readback is pending; assignment and event attempts are not delivery acknowledgements.")
    else:
        limitations.append("Offline paired bootstrap intervals are descriptive and do not imply statistical significance.")
    return limitations


def _success(record: Mapping[str, Any]) -> int:
    value = record.get("success")
    if isinstance(value, bool):
        return int(value)
    evaluation = record.get("evaluation") or {}
    return int(evaluation.get("success") is True)


def _known_total(values: Iterable[Any]) -> int | float:
    return sum(values)


def _configured_model(manifest: Any) -> str | None:
    if not isinstance(manifest, Mapping):
        return None
    model = manifest.get("model")
    if isinstance(model, Mapping) and isinstance(model.get("name"), str):
        return model["name"]
    return None


def _nearest_rank(values: list[int], percentile: float) -> int | None:
    if not values:
        return None
    return values[math.ceil(percentile * len(values)) - 1]
