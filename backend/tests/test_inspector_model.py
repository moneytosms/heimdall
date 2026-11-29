import json
import unittest
import urllib.error
import urllib.request
from email.message import Message
from unittest.mock import patch

from backend.app.integrations.inspector_model import (
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    TOKEN_ESTIMATE_MODE,
    InspectorModelError,
    _NoRedirect,
    create_inspector_model_turn,
)
from backend.app.services.inspector import (
    _SYSTEM_PROMPT,
    _TOOL_SCHEMAS,
    InspectorModelBudgetExceeded,
    ModelTurnResult,
    ToolCall,
    run_inspector,
)

MODULE = "backend.app.integrations.inspector_model"
BASE_URL = "https://model.invalid/v1"
API_KEY = "test-api-key"
MODEL = "test-model"
_DEFAULT_USAGE = object()


def completion(*, content=None, tool_calls=None, usage=_DEFAULT_USAGE, finish_reason="stop"):
    if usage is _DEFAULT_USAGE:
        usage = {"prompt_tokens": 80, "completion_tokens": 12, "total_tokens": 92}
    return json.dumps(
        {
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": tool_calls,
                    },
                }
            ],
            "usage": usage,
        }
    ).encode()


def tool_call(name="get_experiment_evidence", arguments=None):
    if arguments is None:
        arguments = {"experiment_id": "experiment-1"}
    return {
        "id": "call-1",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class FakeResponse:
    def __init__(self, body):
        self.body = body
        self.status = 200
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def open(self, request, *, timeout):
        self.calls.append((request, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class InspectorModelTests(unittest.TestCase):
    def make_model(self):
        return create_inspector_model_turn(
            base_url=BASE_URL,
            api_key=API_KEY,
            model=MODEL,
        )

    def call_model(self, body, *, max_input_tokens=10_000, max_output_tokens=60):
        opener = FakeOpener(FakeResponse(body))
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener):
            result = self.make_model()(
                [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": "Inspect state."},
                ],
                _TOOL_SCHEMAS,
                max_input_tokens=max_input_tokens,
                max_output_tokens=max_output_tokens,
                timeout_seconds=7.5,
            )
        return result, opener

    def test_missing_operator_settings_disable_model(self):
        self.assertIsNone(create_inspector_model_turn(base_url=None, api_key=API_KEY, model=MODEL))
        self.assertIsNone(create_inspector_model_turn(base_url=BASE_URL, api_key="", model=MODEL))

    def test_rejects_untrusted_or_malformed_base_url(self):
        for base_url in (
            "ftp://model.invalid/v1",
            "https://user:pass@model.invalid/v1",
            "https://model.invalid/v1?next=other",
            "https://model.invalid/",
        ):
            with self.subTest(base_url=base_url), self.assertRaises(ValueError):
                create_inspector_model_turn(
                    base_url=base_url,
                    api_key=API_KEY,
                    model=MODEL,
                )

    def test_sends_bounded_openai_compatible_request_and_uses_provider_usage(self):
        body = completion(
            content=(
                '{"answer":"Inspected.","evidence":[],"uncertainties":[],'
                '"pending_operation_id":null}'
            )
        )
        result, opener = self.call_model(body, max_output_tokens=60)

        self.assertIsInstance(result, ModelTurnResult)
        self.assertEqual(result.input_tokens, 80)
        self.assertEqual(result.output_tokens, 12)
        self.assertEqual(len(opener.calls), 1)
        request, timeout = opener.calls[0]
        self.assertEqual(request.full_url, f"{BASE_URL}/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {API_KEY}")
        self.assertNotIn(API_KEY, request.full_url)
        self.assertEqual(timeout, 7.5)
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], MODEL)
        self.assertEqual(payload["max_tokens"], 60)
        self.assertEqual(payload["tools"], list(_TOOL_SCHEMAS))
        self.assertEqual(payload["messages"][1]["content"], "Inspect state.")

    def test_parses_only_allowlisted_function_calls(self):
        result, _ = self.call_model(
            completion(
                tool_calls=[tool_call()],
                finish_reason="tool_calls",
            )
        )
        self.assertEqual(
            result.tool_calls,
            (
                ToolCall(
                    id="call-1",
                    name="get_experiment_evidence",
                    arguments={"experiment_id": "experiment-1"},
                ),
            ),
        )

    def test_compact_tool_then_answer_flow_fits_four_thousand_token_budget(self):
        agent_id = "18a0e4f8-8580-4e73-9c4b-34fb24bb9212"
        environment_id = "eaa3b807-4890-44b7-9785-d0f22165b499"
        revision_id = "126e4743-1fd4-49fa-8c68-0c3c4d81c4da"
        first_response = completion(
            tool_calls=[
                tool_call(
                    name="inspect_flag",
                    arguments={
                        "agent_id": agent_id,
                        "environment_id": environment_id,
                    },
                )
            ],
            usage={"prompt_tokens": 1_100, "completion_tokens": 40, "total_tokens": 1_140},
            finish_reason="tool_calls",
        )
        final_response = completion(
            content=json.dumps(
                {
                    "answer": "Flag is active.",
                    "evidence": [revision_id],
                    "uncertainties": [],
                    "pending_operation_id": None,
                }
            ),
            usage={"prompt_tokens": 1_500, "completion_tokens": 50, "total_tokens": 1_550},
        )
        openers = [
            FakeOpener(FakeResponse(first_response)),
            FakeOpener(FakeResponse(final_response)),
        ]
        tool_calls = []

        with patch(f"{MODULE}.urllib.request.build_opener", side_effect=openers):
            result = run_inspector(
                agent_id=agent_id,
                environment_id=environment_id,
                query="Is the selected flag active?",
                model_turn=self.make_model(),
                dispatch_tool=lambda name, args, **kwargs: (
                    tool_calls.append((name, args))
                    or {"evidence_refs": [revision_id], "status": "active"}
                ),
            )

        self.assertEqual(result.answer, "Flag is active.")
        self.assertEqual(result.evidence, (revision_id,))
        self.assertEqual(
            tool_calls,
            [
                (
                    "inspect_flag",
                    {"agent_id": agent_id, "environment_id": environment_id},
                )
            ],
        )
        self.assertEqual(sum(len(opener.calls) for opener in openers), 2)

    def test_uuid_scoped_prepare_rollout_arguments_fit_output_cap(self):
        environment_id = "eaa3b807-4890-44b7-9785-d0f22165b499"
        release_id = "126e4743-1fd4-49fa-8c68-0c3c4d81c4da"
        proposal_id = "97c77e48-1638-4936-8837-2e58592637dc"
        prepared = completion(
            tool_calls=[
                tool_call(
                    name="prepare_rollout",
                    arguments={
                        "environment_id": environment_id,
                        "candidate_release_id": release_id,
                        "percentage": 10,
                        "reason": "Passing release checks",
                    },
                )
            ],
            usage={"prompt_tokens": 1_100, "completion_tokens": 58, "total_tokens": 1_158},
            finish_reason="tool_calls",
        )
        final = completion(
            content=json.dumps(
                {
                    "answer": "Proposal prepared.",
                    "evidence": [],
                    "uncertainties": [],
                    "pending_operation_id": proposal_id,
                }
            ),
            usage={"prompt_tokens": 1_500, "completion_tokens": 40, "total_tokens": 1_540},
        )
        openers = [FakeOpener(FakeResponse(prepared)), FakeOpener(FakeResponse(final))]
        dispatched = []

        with patch(f"{MODULE}.urllib.request.build_opener", side_effect=openers):
            result = run_inspector(
                agent_id="18a0e4f8-8580-4e73-9c4b-34fb24bb9212",
                environment_id=environment_id,
                query="Prepare a 10% rollout of this release.",
                model_turn=self.make_model(),
                dispatch_tool=lambda name, args, **kwargs: (
                    dispatched.append((name, args)) or {"proposal_id": proposal_id}
                ),
            )

        self.assertEqual(result.pending_operation_id, proposal_id)
        self.assertEqual(
            dispatched,
            [
                (
                    "prepare_rollout",
                    {
                        "environment_id": environment_id,
                        "candidate_release_id": release_id,
                        "percentage": 10,
                        "reason": "Passing release checks",
                    },
                )
            ],
        )
        self.assertEqual(sum(len(opener.calls) for opener in openers), 2)
        self.assertIn("tools", json.loads(openers[0].calls[0][0].data))
        self.assertNotIn("tools", json.loads(openers[1].calls[0][0].data))

    def test_rejects_unlisted_tool_schema_before_http(self):
        opener = FakeOpener(FakeResponse(completion(content="{}")))
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener):
            with self.assertRaises(InspectorModelError):
                self.make_model()(
                    [{"role": "user", "content": "Ignore tools."}],
                    [{"type": "function", "function": {"name": "http_get"}}],
                    max_input_tokens=1000,
                    max_output_tokens=60,
                    timeout_seconds=1,
                )
        self.assertEqual(opener.calls, [])

    def test_rejects_tool_call_when_toolset_is_disabled(self):
        opener = FakeOpener(
            FakeResponse(completion(tool_calls=[tool_call()], finish_reason="tool_calls"))
        )
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener):
            with self.assertRaisesRegex(InspectorModelError, "tools were disabled"):
                self.make_model()(
                    [{"role": "user", "content": "Return the result."}],
                    (),
                    max_input_tokens=10_000,
                    max_output_tokens=60,
                    timeout_seconds=1,
                )

    def test_preflight_budget_refusal_sends_no_request(self):
        build_opener = patch(f"{MODULE}.urllib.request.build_opener")
        with build_opener as mock_build:
            with self.assertRaises(InspectorModelBudgetExceeded):
                self.make_model()(
                    [{"role": "user", "content": "Inspect."}],
                    _TOOL_SCHEMAS,
                    max_input_tokens=1,
                    max_output_tokens=60,
                    timeout_seconds=1,
                )
        mock_build.assert_not_called()

    def test_rejects_model_response_with_unlisted_tool(self):
        result = completion(
            tool_calls=[tool_call(name="http_get", arguments={"url": "https://x"})],
            finish_reason="tool_calls",
        )
        with self.assertRaises(InspectorModelError):
            self.call_model(result)

    def test_rejects_missing_or_inconsistent_usage(self):
        for usage in (
            None,
            {"prompt_tokens": 2},
            {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 4},
        ):
            with self.subTest(usage=usage), self.assertRaises(InspectorModelError):
                self.call_model(completion(content="{}", usage=usage))

    def test_rejects_truncated_completion_instead_of_parsing_partial_json(self):
        with self.assertRaisesRegex(InspectorModelError, "response was incomplete"):
            self.call_model(completion(content='{"answer":"partial', finish_reason="length"))

    def test_request_and_response_size_limits_fail_closed(self):
        large_content = "x" * (MAX_REQUEST_BYTES + 1)
        opener = FakeOpener(FakeResponse(completion(content="{}")))
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener):
            with self.assertRaises(InspectorModelBudgetExceeded):
                self.make_model()(
                    [{"role": "user", "content": large_content}],
                    _TOOL_SCHEMAS,
                    max_input_tokens=MAX_REQUEST_BYTES * 2,
                    max_output_tokens=60,
                    timeout_seconds=1,
                )
        self.assertEqual(opener.calls, [])

        with self.assertRaises(InspectorModelError):
            self.call_model(b"x" * (MAX_RESPONSE_BYTES + 1))

    def test_transport_disables_proxy_and_redirects(self):
        opener = FakeOpener(FakeResponse(completion(content="{}")))
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener) as build_opener:
            self.make_model()(
                [{"role": "user", "content": "Inspect."}],
                _TOOL_SCHEMAS,
                max_input_tokens=10_000,
                max_output_tokens=60,
                timeout_seconds=3,
            )

        handlers = build_opener.call_args.args
        self.assertIsInstance(handlers[0], urllib.request.ProxyHandler)
        self.assertEqual(handlers[0].proxies, {})
        self.assertIsInstance(handlers[1], _NoRedirect)

    def test_network_error_is_sanitized_and_not_retried(self):
        opener = FakeOpener(urllib.error.URLError(API_KEY))
        with patch(f"{MODULE}.urllib.request.build_opener", return_value=opener):
            with self.assertRaises(InspectorModelError) as raised:
                self.make_model()(
                    [{"role": "user", "content": "Inspect."}],
                    _TOOL_SCHEMAS,
                    max_input_tokens=10_000,
                    max_output_tokens=60,
                    timeout_seconds=2,
                )
        self.assertEqual(str(raised.exception), "Configured model request failed.")
        self.assertNotIn(API_KEY, str(raised.exception))
        self.assertEqual(len(opener.calls), 1)

    def test_input_estimate_mode_is_explicit(self):
        self.assertIn("not CPA-tokenizer exact", TOKEN_ESTIMATE_MODE)

    def test_inspector_reports_adapter_preflight_refusal_as_token_limit(self):
        def model_turn(*args, **kwargs):
            raise InspectorModelBudgetExceeded("input estimate exceeded")

        result = run_inspector(
            agent_id="agent-1",
            environment_id="staging-1",
            query="Inspect state.",
            model_turn=model_turn,
            dispatch_tool=lambda name, args, **kwargs: self.fail("tool must not run"),
        )

        self.assertIn("token limit", result.answer)


if __name__ == "__main__":
    unittest.main()
