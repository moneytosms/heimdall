import hashlib
import json
from pathlib import Path

import pytest
from heimdall import Client
from heimdall.models import canonical_manifest_bytes

from support_agent import SupportAgentRuntime
from support_agent.provider_protocol import Completion, ToolCall
from support_agent.tools import lookup_order, lookup_policy

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTROL_ID = "11111111-1111-4111-8111-111111111111"
MANIFEST = json.loads((REPO_ROOT / "contracts/fixtures/release-control.json").read_text())
RELEASE = {
    "id": CONTROL_ID,
    "manifest": MANIFEST,
    "sha256": hashlib.sha256(canonical_manifest_bytes(MANIFEST)).hexdigest(),
}


class FakeTransport:
    def __init__(self):
        self.calls = []

    def request(self, method, path, *, json_body=None, headers=None):
        self.calls.append((method, path, json_body, headers or {}))
        if path == f"/runtime/releases/{CONTROL_ID}":
            return RELEASE
        if path == "/runtime/runs":
            return {"id": "run-1", "client_run_id": json_body["client_run_id"]}
        raise AssertionError(f"unexpected request: {method} {path}")


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def complete(self, **request):
        self.requests.append(request)
        return self.responses.pop(0)


def _runtime(provider):
    client = Client(
        base_url="https://heimdall.test/api/v1",
        runtime_token="runtime-secret",
        transport=FakeTransport(),
    )
    return SupportAgentRuntime(client, provider)


def test_support_runtime_executes_only_fixture_tools_and_withholds_expected():
    provider = FakeProvider(
        [
            Completion(
                content=None,
                tool_calls=(ToolCall("lookup_order", {"order_id": "O-1"}, "call-1"),),
                input_tokens=10,
                output_tokens=5,
                preflight_input_tokens_estimate=12,
            ),
            Completion(
                content='{"decision":"eligible","reason_code":"within_window"}',
                input_tokens=20,
                output_tokens=8,
                preflight_input_tokens_estimate=19,
            ),
        ]
    )
    runtime = _runtime(provider)
    orders = {"O-1": {"amount_cents": 2500, "expected": {"secret": "hidden"}}}
    task_input = {"message": "Can I return order O-1?", "order_id": "O-1"}

    with runtime.open_run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        result = runtime.execute_task(
            run,
            task_input,
            {"orders": orders, "policies": {}},
            max_tokens=1000,
            max_calls=4,
        )
        run.finish(
            success=result.output is not None,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
        )

    assert result.output == {"decision": "eligible", "reason_code": "within_window"}
    assert result.input_tokens == 30
    assert result.output_tokens == 13
    assert result.preflight_input_tokens_estimate == 31
    assert result.calls_used == 2
    assert result.tools_used == ("lookup_order",)
    assert result.trace_events[0]["type"] == "tool_completed"
    assert provider.requests[0]["max_total_tokens"] == 1000
    assert provider.requests[1]["max_total_tokens"] == 985
    assert "expected" not in provider.requests[0]["messages"][1]["content"]
    assert "expected" not in provider.requests[1]["messages"][-1]["content"]
    assert result.http_requests == 2


def test_provider_metadata_round_trips_in_memory_without_entering_telemetry():
    thought_signature = {"thoughtSignature": "opaque/Ψ=="}
    provider = FakeProvider(
        [
            Completion(
                content=None,
                tool_calls=(
                    ToolCall(
                        "lookup_order",
                        {"order_id": "O-1"},
                        "call-1",
                        provider_metadata=thought_signature,
                    ),
                ),
                input_tokens=10,
                output_tokens=5,
            ),
            Completion(
                content='{"decision":"eligible"}',
                input_tokens=10,
                output_tokens=5,
            ),
        ]
    )
    transport = FakeTransport()
    runtime = SupportAgentRuntime(
        Client(
            base_url="https://heimdall.test/api/v1",
            runtime_token="runtime-secret",
            transport=transport,
        ),
        provider,
    )
    telemetry = []

    with runtime.open_run(
        "support-agent",
        "staging",
        "offline-user",
        mode="offline",
        release_id=CONTROL_ID,
        telemetry_sink=telemetry.append,
    ) as run:
        result = runtime.execute_task(
            run,
            {"message": "Check order O-1"},
            {"orders": {"O-1": {"amount_cents": 2500}}, "policies": {}},
            max_tokens=100,
        )
        run.finish(success=True)

    replayed_metadata = provider.requests[1]["messages"][-2]["tool_calls"][0]["provider_metadata"]
    assert replayed_metadata is thought_signature
    assert replayed_metadata == {"thoughtSignature": "opaque/Ψ=="}
    assert "opaque/Ψ==" not in json.dumps(result.trace_events, ensure_ascii=False)
    assert "opaque/Ψ==" not in json.dumps(telemetry, ensure_ascii=False)


def test_task_input_with_expected_answer_is_rejected_before_provider_call():
    provider = FakeProvider([])
    runtime = _runtime(provider)

    with runtime.open_run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        with pytest.raises(ValueError, match="expected"):
            runtime.execute_task(
                run,
                {"input": {"message": "hello"}, "expected": {"decision": "eligible"}},
                {},
                max_tokens=100,
            )
        run.finish(success=False)

    assert provider.requests == []


def test_unlisted_tool_call_is_rejected_without_execution():
    provider = FakeProvider(
        [
            Completion(
                content=None,
                tool_calls=(ToolCall("read_file", {"path": "/etc/passwd"}),),
                input_tokens=4,
                output_tokens=3,
            ),
            Completion(content='{"decision":"escalate"}', input_tokens=5, output_tokens=2),
        ]
    )
    runtime = _runtime(provider)

    with runtime.open_run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        result = runtime.execute_task(
            run,
            {"message": "Help"},
            {"orders": {}, "policies": {}},
            max_tokens=100,
        )
        run.finish(success=True)

    assert result.output == {"decision": "escalate"}
    assert result.tools_used == ()
    assert result.trace_events == ()
    assert "tool_call_rejected" in provider.requests[1]["messages"][-1]["content"]


def test_hard_call_limit_stops_without_retries():
    provider = FakeProvider(
        [
            Completion(
                content=None,
                tool_calls=(ToolCall("lookup_order", {"order_id": "O-1"}),),
                input_tokens=4,
                output_tokens=3,
            )
        ]
    )
    runtime = _runtime(provider)

    with runtime.open_run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        result = runtime.execute_task(
            run,
            {"message": "Help"},
            {"orders": {"O-1": {"amount_cents": 100}}},
            max_tokens=100,
            max_calls=1,
        )
        run.finish(success=False)

    assert result.calls_used == 1
    assert result.error_code == "call_limit_exceeded"
    assert result.tools_used == ()
    assert len(provider.requests) == 1


def test_unknown_usage_stops_before_more_provider_calls():
    provider = FakeProvider(
        [Completion(content=None, tool_calls=(ToolCall("lookup_order", {"order_id": "O-1"}),))]
    )
    runtime = _runtime(provider)

    with runtime.open_run(
        "support-agent", "staging", "offline-user", mode="offline", release_id=CONTROL_ID
    ) as run:
        result = runtime.execute_task(
            run,
            {"message": "Help"},
            {"orders": {"O-1": {"amount_cents": 100}}},
            max_tokens=100,
        )
        run.finish(success=False)

    assert result.error_code == "token_usage_unknown"
    assert result.calls_used == 1
    assert result.tools_used == ()
    assert len(provider.requests) == 1


def test_support_tools_return_only_referenced_synthetic_facts():
    assert lookup_order("O-1", {"O-1": {"amount_cents": 100, "expected": {"secret": 1}}}) == {
        "amount_cents": 100
    }
    assert lookup_policy("P-1", {"P-1": {"return_window_days": 30}}) == {"return_window_days": 30}
    assert lookup_order("missing", {}) == {"error": "order_not_found"}
    assert lookup_policy("missing", {}) == {"error": "policy_not_found"}
