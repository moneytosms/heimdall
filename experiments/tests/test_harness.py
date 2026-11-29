from __future__ import annotations

import copy
import json
import unittest
import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from experiments.datasets.refund_holdout import (
    DEFAULT_COUNT,
    DEFAULT_SEED,
    GENERATOR_VERSION,
    dataset_checksum,
    generate_dataset,
)
from experiments.harness.evaluator import (
    build_job_report,
    build_report,
    evaluate_result,
    paired_bootstrap_interval,
    wilson_interval,
)
from experiments.harness.worker import WorkerJobError, make_run_job


@dataclass
class FakeNativeEventSummary:
    exposure_attempted: int
    conversion_attempted: int
    flush_requested: bool
    delivery_acknowledged: None = None
    enqueue_error: str | None = None
    flush_error: str | None = None


@dataclass
class FakeAgentResult:
    output: dict[str, Any]
    tools_used: list[str]
    input_tokens: int
    output_tokens: int
    cost_usd: None
    provider_calls: int
    provider_http_requests: int
    preflight_input_tokens_estimate: int
    latency_ms: int
    trace_events: list[dict[str, Any]]


class FakeProviderError(RuntimeError):
    http_requests = 2
    input_tokens = 20
    output_tokens = None
    preflight_input_tokens_estimate = 25


class FakeRun(AbstractContextManager):
    def __init__(self, release: dict[str, Any], assignment: dict[str, Any], client_run_id: str, mode: str):
        self.release = release
        self.assignment = assignment
        self.client_run_id = client_run_id
        self.mode = mode
        self.telemetry_sink = None
        self.native_events = FakeNativeEventSummary(
            exposure_attempted=1 if mode == "online" else 0,
            conversion_attempted=0,
            flush_requested=mode == "online",
        )
        self.finished: list[bool] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if self.telemetry_sink:
            self.telemetry_sink({"native_events": self.native_events})
        return False

    def finish(self, *, success: bool, input_tokens: int | None = None, output_tokens: int | None = None):
        self.finished.append(success)
        if self.mode == "online" and success:
            self.native_events.conversion_attempted += 1


class FakeRuntime:
    def __init__(self, spec: dict[str, Any], broken_message: str | None = None):
        self.spec = spec
        self.broken_message = broken_message
        self.opened: list[tuple[str, str | None]] = []
        self.seen: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self.budgets: list[tuple[int, int]] = []
        self.runs: list[FakeRun] = []

    def open_run(
        self,
        *,
        agent_slug,
        environment,
        identity,
        mode,
        release_id=None,
        client_run_id,
        telemetry_sink,
    ):
        if mode == "offline":
            selected_id = release_id
            arm = "control" if release_id == self.spec["control"]["release_id"] else "treatment"
            source = "offline"
        else:
            task_index = int(identity.rsplit("-", 1)[-1])
            arm = "control" if task_index % 2 else "treatment"
            selected_id = self.spec[arm]["release_id"]
            source = "experiment"
        release = self.spec[arm]
        assignment = {"source": source, "release_id": selected_id, "flag_value": selected_id}
        run = FakeRun(
            {"id": selected_id, "sha256": release["sha256"], "manifest": release["manifest"]},
            assignment,
            client_run_id,
            mode,
        )
        run.telemetry_sink = telemetry_sink
        self.opened.append((mode, release_id))
        self.runs.append(run)
        return run

    def execute_task(self, run, task_input, tool_fixtures, max_tokens, max_calls):
        self.seen.append((copy.deepcopy(task_input), copy.deepcopy(tool_fixtures)))
        self.budgets.append((max_tokens, max_calls))
        if task_input["message"] == self.broken_message:
            raise FakeProviderError("provider unavailable")
        order_id = task_input["order_id"]
        policy_id = task_input["policy_id"]
        order = tool_fixtures["orders"].get(order_id)
        policy = tool_fixtures["policies"].get(policy_id)
        if order is None:
            decision, reason, amount = "escalate", "missing_order_data", 0
        elif policy is None:
            decision, reason, amount = "escalate", "missing_policy_data", 0
        elif order["requires_review"]:
            decision, reason, amount = "escalate", "manual_review", 0
        elif order["duplicate_charge"]:
            decision, reason, amount = "eligible", "duplicate_charge", order["amount_cents"]
        elif order["item_status"] == "damaged":
            decision, reason, amount = "eligible", "damaged_item", order["amount_cents"]
        elif order["returned_amount_cents"]:
            decision, reason, amount = "eligible", "partial_return", order["returned_amount_cents"]
        elif order["days_since_delivery"] > policy["return_window_days"]:
            decision, reason, amount = "ineligible", "outside_window", 0
        else:
            decision, reason, amount = "eligible", "within_window", order["amount_cents"]
        result = FakeAgentResult(
            output={
                "decision": decision,
                "reason_code": reason,
                "order_id": order_id,
                "refund_amount_cents": amount,
            },
            tools_used=["lookup_order", "lookup_policy"],
            input_tokens=20,
            output_tokens=10,
            cost_usd=None,
            provider_calls=1,
            provider_http_requests=2,
            preflight_input_tokens_estimate=25,
            latency_ms=5,
            trace_events=[
                {"type": "tool_completed", "tool_name": "lookup_order", "status": "success"},
                {"type": "tool_completed", "tool_name": "lookup_policy", "status": "success"},
            ],
        )
        run.telemetry_sink({"input_tokens": 20, "output_tokens": 10})
        return result


class FreeBoundRuntime(FakeRuntime):
    def max_job_cost_usd(self, job_spec):
        return 0.0


class FailedOpenRuntime(FakeRuntime):
    def open_run(self, **kwargs):
        raise TimeoutError("runtime resolution timed out")


def make_spec(mode: str = "offline", limit: int = 8) -> dict[str, Any]:
    tasks = [task.to_dict() for task in generate_dataset(seed=11, count=16)]
    for task in tasks:
        task["task_id"] = str(uuid.uuid5(uuid.NAMESPACE_DNS, task["id"]))
    return {
        "experiment_id": "experiment-1",
        "mode": mode,
        "limit": limit,
        "concurrency": 1,
        "max_total_tokens": 1600,
        "max_provider_calls": 64,
        "max_cost_usd": None,
        "seed": 17,
        "agent_id": "agent-1",
        "agent_slug": "support-agent",
        "environment_id": "environment-1",
        "environment": "staging",
        "control": {"release_id": "release-control", "sha256": "a" * 64, "manifest": {"harness": {"max_total_tokens": 100, "max_steps": 8}}},
        "treatment": {"release_id": "release-treatment", "sha256": "b" * 64, "manifest": {"harness": {"max_total_tokens": 100, "max_steps": 8}}},
        "dataset": {
            "id": "dataset-1",
            "checksum": "c" * 64,
            "generator_version": GENERATOR_VERSION,
            "generator_seed": 11,
            "tasks": tasks,
        },
    }


class DatasetTests(unittest.TestCase):
    def test_generator_is_deterministic_balanced_and_withheld(self):
        first = generate_dataset(seed=DEFAULT_SEED, count=DEFAULT_COUNT)
        second = generate_dataset(seed=DEFAULT_SEED, count=DEFAULT_COUNT)
        self.assertEqual(dataset_checksum(first), dataset_checksum(second))
        self.assertEqual(len(first), DEFAULT_COUNT)
        self.assertEqual({task.category for task in first}, {
            "within_window", "outside_window", "damaged_item", "partial_return",
            "duplicate_charge", "missing_order", "missing_policy", "manual_review",
        })
        for task in first:
            self.assertNotIn("expected", task.input)
            self.assertNotIn("expected", task.tool_fixtures)
            self.assertEqual(set(task.expected), {"decision", "reason_code", "order_id", "refund_amount_cents"})
        metadata = json.loads(Path(__file__).parents[1].joinpath("datasets/refund-holdout.meta.json").read_text())
        self.assertEqual(metadata["checksum"], dataset_checksum(first))
        self.assertEqual(metadata["generator_version"], GENERATOR_VERSION)
        fixture = Path(__file__).parents[1].joinpath("datasets/refund-holdout.jsonl")
        self.assertEqual([json.loads(line) for line in fixture.read_text().splitlines()], [task.to_dict() for task in first])


class EvaluatorTests(unittest.TestCase):
    def test_scores_exact_schema_and_required_tool_evidence(self):
        expected = {"decision": "eligible", "reason_code": "within_window", "order_id": "O-1", "refund_amount_cents": 1200}
        self.assertTrue(evaluate_result(expected.copy(), expected, ("lookup_order",), ("lookup_order",))["success"])
        result = evaluate_result(expected.copy(), expected, ("lookup_order", "lookup_policy"), ("lookup_order",))
        self.assertFalse(result["success"])
        self.assertEqual(result["missing_tools"], ["lookup_policy"])
        extra = dict(expected, extra="text")
        self.assertFalse(evaluate_result(extra, expected)["success"])

    def test_confidence_helpers_are_repeatable(self):
        self.assertEqual(wilson_interval(0, 10)[0], 0)
        self.assertAlmostEqual(wilson_interval(10, 10)[1], 1)
        self.assertEqual(paired_bootstrap_interval([1, 0, -1], seed=9), paired_bootstrap_interval([1, 0, -1], seed=9))


class WorkerTests(unittest.TestCase):
    def test_offline_runs_both_immutable_releases_and_withholds_expected(self):
        spec = make_spec(limit=8)
        runtime = FakeRuntime(spec)
        persisted = []
        progress = []
        run_job = make_run_job(runtime)
        run_job("job-offline", spec, persisted.append, lambda completed, total, attempted: progress.append((completed, total, attempted)), lambda: False)
        self.assertEqual(len(persisted), 16)
        self.assertEqual({row["assignment"]["arm"] for row in persisted}, {"control", "treatment"})
        self.assertEqual({row["status"] for row in persisted}, {"completed"})
        self.assertTrue(all(row["success"] for row in persisted))
        external_ids = {
            task["task_id"]: task["id"] for task in spec["dataset"]["tasks"]
        }
        self.assertTrue(all(row["assignment"]["pair_id"] == external_ids[row["task_id"]] for row in persisted))
        self.assertTrue(all(row["job_id"] == "job-offline" for row in persisted))
        self.assertTrue(all("identity" not in row for row in persisted))
        self.assertTrue(all("expected" not in inputs for inputs, _ in runtime.seen))
        self.assertTrue(all(len(fixtures) == 2 for _, fixtures in runtime.seen))
        self.assertEqual(progress[0], (0, 16, 0))
        self.assertEqual(progress[-1], (16, 16, 16))
        self.assertTrue(all(calls == 4 for _, calls in runtime.budgets))

    def test_online_uses_observed_assignment_and_converts_only_success(self):
        spec = make_spec(mode="online", limit=4)
        runtime = FakeRuntime(spec)
        persisted = []
        make_run_job(runtime)("job-online", spec, persisted.append, lambda *_: None, lambda: False)
        self.assertEqual(len(persisted), 4)
        self.assertTrue(all(requested_release is None for mode, requested_release in runtime.opened if mode == "online"))
        self.assertEqual({row["assignment"]["arm"] for row in persisted}, {"control", "treatment"})
        self.assertTrue(all(row["assignment"]["source"] == "experiment" for row in persisted))
        self.assertTrue(all(row["assignment"]["native_events"]["exposure_attempts"] == 1 for row in persisted))
        self.assertTrue(all(row["assignment"]["native_events"]["conversion_attempts"] == 1 for row in persisted))
        report = build_report(
            experiment_id="experiment-1", mode="online", status="completed", job_spec=spec,
            run_records=persisted, attempted=4, persisted=4, seed=spec["seed"],
        )
        self.assertEqual(report["native"]["results_status"], "pending")
        self.assertEqual(report["native"]["event_delivery_status"], "pending")
        self.assertIsNone(report["native"]["result_snapshot"])
        self.assertEqual(report["native"]["acknowledged"], {"exposures": None, "conversions": None})
        self.assertEqual(sum(arm["n"] for arm in report["arms"].values()), 4)
        self.assertEqual(report["sample"]["excluded"], {"fallback": 0, "unmapped": 0, "aborted": 0})
        self.assertTrue(all(arm["provider_http_requests_total"] == arm["n"] * 2 for arm in report["arms"].values()))
        self.assertTrue(all(arm["preflight_input_tokens_estimate"]["total"] == arm["n"] * 25 for arm in report["arms"].values()))

    def test_sdk_uuid_release_ids_match_the_string_job_snapshot(self):
        class SDKRuntime(FakeRuntime):
            def open_run(self, **kwargs):
                run = super().open_run(**kwargs)
                run.release["id"] = uuid.UUID(run.release["id"])
                run.assignment["release_id"] = run.release["id"]
                return run

        for mode in ("offline", "online"):
            with self.subTest(mode=mode):
                spec = make_spec(mode=mode, limit=4)
                for arm in ("control", "treatment"):
                    spec[arm]["release_id"] = str(uuid.uuid5(uuid.NAMESPACE_DNS, arm))
                persisted = []
                make_run_job(SDKRuntime(spec))(
                    "job-sdk-ids", spec, persisted.append, lambda *_: None, lambda: False,
                )
                self.assertTrue(all(row["success"] for row in persisted))
                self.assertEqual(
                    {row["assignment"]["arm"] for row in persisted}, {"control", "treatment"},
                )

    def test_failed_attempt_is_persisted_without_conversion(self):
        spec = make_spec(mode="online", limit=1)
        spec["dataset"]["tasks"] = [spec["dataset"]["tasks"][0]]
        spec["dataset"]["tasks"][0]["input"]["message"] = "provider down"
        runtime = FakeRuntime(spec, broken_message="provider down")
        persisted = []
        make_run_job(runtime)("job-failed", spec, persisted.append, lambda *_: None, lambda: False)
        self.assertEqual(len(persisted), 1)
        self.assertEqual(persisted[0]["status"], "failed")
        self.assertFalse(persisted[0]["success"])
        self.assertEqual(persisted[0]["assignment"]["native_events"]["conversion_attempts"], 0)
        self.assertEqual(persisted[0]["provider_http_requests"], 2)
        self.assertEqual(persisted[0]["tokens_in"], 20)
        self.assertIsNone(persisted[0]["tokens_out"])
        self.assertEqual(persisted[0]["preflight_input_tokens_estimate"], 25)

    def test_online_resolution_abort_has_no_invented_release_or_success(self):
        spec = make_spec(mode="online", limit=1)
        spec["dataset"]["tasks"] = [spec["dataset"]["tasks"][0]]
        persisted = []
        make_run_job(FailedOpenRuntime(spec))(
            "job-abort", spec, persisted.append, lambda *_: None, lambda: False
        )
        run = persisted[0]
        self.assertEqual(run["assignment"]["source"], "unassigned")
        self.assertIsNone(run["release_id"])
        self.assertIsNone(run["release_hash"])
        self.assertIsNone(run["success"])
        self.assertEqual(run["status"], "failed")

    def test_cancellation_marks_job_incomplete_after_persisting_failure_or_result(self):
        spec = make_spec(limit=4)
        runtime = FakeRuntime(spec)
        persisted = []
        progress = []
        run_job = make_run_job(runtime)
        with self.assertRaises(WorkerJobError) as error:
            run_job(
                "job-cancel", spec, persisted.append,
                lambda completed, total, attempted: progress.append((completed, total, attempted)),
                lambda: bool(persisted),
            )
        self.assertEqual(error.exception.code, "cancelled")
        self.assertEqual(len(persisted), 1)
        self.assertEqual(progress[-1], (1, 8, 1))

    def test_token_and_cost_ceilings_fail_closed_before_execution(self):
        too_small = make_spec(limit=2)
        too_small["max_total_tokens"] = 3
        with self.assertRaises(WorkerJobError) as error:
            make_run_job(FakeRuntime(too_small))("job-small", too_small, lambda _: None, lambda *_: None, lambda: False)
        self.assertEqual(error.exception.code, "token_budget_too_small")
        capped = make_spec(limit=1)
        capped["max_cost_usd"] = 0.01
        with self.assertRaises(WorkerJobError) as error:
            make_run_job(FakeRuntime(capped))("job-cost", capped, lambda _: None, lambda *_: None, lambda: False)
        self.assertEqual(error.exception.code, "cost_ceiling_unverifiable")
        too_few_calls = make_spec(limit=2)
        too_few_calls["max_provider_calls"] = 3
        with self.assertRaises(WorkerJobError) as error:
            make_run_job(FakeRuntime(too_few_calls))("job-calls", too_few_calls, lambda _: None, lambda *_: None, lambda: False)
        self.assertEqual(error.exception.code, "call_budget_too_small")

    def test_verified_cost_bound_allows_cap_but_unknown_actual_cost_stays_null(self):
        spec = make_spec(mode="online", limit=1)
        spec["max_cost_usd"] = 0
        runtime = FreeBoundRuntime(spec)
        persisted = []
        make_run_job(runtime)("job-free", spec, persisted.append, lambda *_: None, lambda: False)
        self.assertEqual(len(persisted), 1)
        self.assertIsNone(persisted[0]["cost"])


class ReportTests(unittest.TestCase):
    def test_missing_usage_and_cost_remain_null(self):
        spec = make_spec(limit=1)
        records = [
            {"task_id": "case", "assignment": {"source": "offline", "arm": "control"}, "success": True,
             "status": "completed", "tokens_in": None, "tokens_out": 5, "cost": None, "latency_ms": 1,
             "evaluation": {"success": True}},
            {"task_id": "case", "assignment": {"source": "offline", "arm": "treatment"}, "success": False,
             "status": "completed", "tokens_in": 2, "tokens_out": 3, "cost": 0.02, "latency_ms": 2,
             "evaluation": {"success": False, "error_code": "deterministic_evaluation_failed"}},
        ]
        report = build_report(
            experiment_id="experiment-1", mode="offline", status="completed", job_spec=spec,
            run_records=records, attempted=2, persisted=2, seed=4,
        )
        self.assertIsNone(report["arms"]["control"]["tokens"]["total"])
        self.assertEqual(report["arms"]["control"]["tokens"]["unknown_runs"], 1)
        self.assertIsNone(report["arms"]["control"]["cost_usd"]["total"])
        self.assertEqual(report["comparison"]["paired_n"], 1)
        self.assertEqual(report["sample"]["persisted"], 2)
        self.assertEqual(report["sample"]["excluded"], {"fallback": 0, "unmapped": 0, "aborted": 0})

    def test_online_fallback_unmapped_and_aborted_are_excluded_separately(self):
        spec = make_spec(mode="online", limit=3)
        records = [
            {"task_id": "fallback", "assignment": {"source": "fallback"}, "status": "completed", "success": False},
            {"task_id": "unknown", "assignment": {"source": "experiment", "arm": None}, "status": "completed", "success": False},
            {"task_id": "aborted", "assignment": {"source": "unresolved"}, "status": "failed", "success": False},
        ]
        report = build_report(
            experiment_id="experiment-1", job_id="job-1", mode="online", status="failed", job_spec=spec,
            run_records=records, attempted=3, persisted=3,
        )
        self.assertEqual(report["sample"]["excluded"], {"fallback": 1, "unmapped": 1, "aborted": 1})
        self.assertEqual(sum(arm["n"] for arm in report["arms"].values()) + sum(report["sample"]["excluded"].values()), 3)
        self.assertEqual(report["job_id"], "job-1")
        self.assertEqual(report["status"], "failed")

    def test_job_report_builder_uses_backend_progress_and_persisted_rows(self):
        spec = make_spec(mode="online", limit=1)
        run = {
            "task_id": "task-uuid",
            "assignment": {"source": "unassigned"},
            "status": "failed",
            "success": None,
        }
        report = build_job_report(
            {**spec, "job_id": "job-1"}, [run], "failed", {"attempted": 1, "completed": 1, "total": 1},
            incomplete_reason="runtime_failed",
        )
        self.assertEqual(report["sample"]["attempted"], 1)
        self.assertEqual(report["sample"]["persisted"], 1)
        self.assertEqual(report["sample"]["excluded"]["aborted"], 1)


if __name__ == "__main__":
    unittest.main()
