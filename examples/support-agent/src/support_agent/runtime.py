from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from heimdall import Client, Run
from heimdall.errors import RuntimeResolutionError

from support_agent.provider_protocol import Completion, Provider, ToolCall
from support_agent.tools import lookup_order, lookup_policy


@dataclass(frozen=True)
class AgentResult:
    output: dict[str, Any] | None
    input_tokens: int | None
    output_tokens: int | None
    preflight_input_tokens_estimate: int | None
    latency_ms: int
    trace_events: tuple[dict[str, Any], ...]
    tools_used: tuple[str, ...]
    provider_calls: int
    provider_http_requests: int
    error_code: str | None = None

    @property
    def calls_used(self) -> int:
        return self.provider_calls

    @property
    def http_requests(self) -> int:
        return self.provider_http_requests


class SupportAgentRuntime:
    def __init__(self, client: Client, provider: Provider):
        self.client = client
        self.provider = provider

    def open_run(
        self,
        agent_slug: str,
        environment: str,
        identity: str,
        mode: Literal["online", "offline", "preview"] = "online",
        release_id: str | UUID | None = None,
        client_run_id: str | UUID | None = None,
        telemetry_sink=None,
    ) -> Run:
        return self.client.run(
            agent=agent_slug,
            environment=environment,
            identity=identity,
            mode=mode,
            release_id=release_id,
            client_run_id=client_run_id,
            telemetry_sink=telemetry_sink,
        )

    def execute_task(
        self,
        run: Run,
        task_input: Mapping[str, Any],
        tool_fixtures: Mapping[str, Any],
        max_tokens: int,
        max_calls: int = 4,
    ) -> AgentResult:
        if _contains_expected(task_input):
            raise ValueError("expected task output must not reach the model")
        if max_tokens < 1 or max_calls < 1:
            raise ValueError("max_tokens and max_calls must be positive")

        config = run.config
        allowed_calls = min(max_calls, config.harness.max_steps)
        total_budget = min(max_tokens, config.harness.max_total_tokens)
        allowed_tools = self._tool_schemas(config.tools)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": "\n\n".join(
                    [config.system_prompt, *(skill.content for skill in config.skills)]
                ),
            },
            {
                "role": "user",
                "content": json.dumps(task_input, ensure_ascii=False, allow_nan=False),
            },
        ]

        started = time.monotonic()
        calls_used = 0
        http_requests = 0
        input_tokens: int | None = 0
        output_tokens: int | None = 0
        usage_known = True
        preflight_estimate_known = True
        preflight_input_tokens_estimate = 0
        tools_used: list[str] = []
        output: dict[str, Any] | None = None
        error_code: str | None = None
        observed_tokens = 0

        while calls_used < allowed_calls:
            remaining = total_budget - observed_tokens
            if remaining <= 0:
                error_code = "token_budget_exceeded"
                break
            response = self.provider.complete(
                model=config.model.name,
                messages=messages,
                tools=allowed_tools,
                temperature=config.model.temperature,
                max_output_tokens=min(config.model.max_output_tokens, remaining),
                max_total_tokens=remaining,
            )
            calls_used += 1
            http_requests += response.http_requests
            self._validate_usage(response)
            if response.preflight_input_tokens_estimate is None:
                preflight_estimate_known = False
            else:
                preflight_input_tokens_estimate += response.preflight_input_tokens_estimate
            if response.input_tokens is None or response.output_tokens is None:
                usage_known = False
                if response.tool_calls:
                    error_code = "token_usage_unknown"
                    break
            else:
                observed = response.input_tokens + response.output_tokens
                observed_tokens += observed
                if usage_known:
                    input_tokens = (input_tokens or 0) + response.input_tokens
                    output_tokens = (output_tokens or 0) + response.output_tokens
                if observed_tokens > total_budget:
                    error_code = "token_budget_exceeded"
                    break

            if response.tool_calls:
                if calls_used >= allowed_calls:
                    error_code = "call_limit_exceeded"
                    break
                messages.append(self._assistant_tool_message(response))
                for index, call in enumerate(response.tool_calls, start=1):
                    tool_result, status = self._execute_tool(
                        run, call, tool_fixtures, call_index=index
                    )
                    if status == "success":
                        tools_used.append(call.name)
                    messages.append(
                        {
                            "role": "tool",
                            "name": call.name,
                            "tool_call_id": call.call_id or f"tool-{calls_used}-{index}",
                            "content": json.dumps(tool_result, ensure_ascii=False),
                        }
                    )
                continue

            output = self._parse_output(response.content)
            if output is None:
                error_code = "invalid_final_json"
            break
        else:
            error_code = "call_limit_exceeded"

        if not usage_known:
            input_tokens = None
            output_tokens = None
        if not preflight_estimate_known:
            preflight_input_tokens_estimate = None
        return AgentResult(
            output=output,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            preflight_input_tokens_estimate=preflight_input_tokens_estimate,
            latency_ms=max(0, round((time.monotonic() - started) * 1000)),
            trace_events=run.trace_events,
            tools_used=tuple(tools_used),
            provider_calls=calls_used,
            provider_http_requests=http_requests,
            error_code=error_code,
        )

    def _tool_schemas(self, allowed: Sequence[str]) -> tuple[dict[str, Any], ...]:
        definitions = {
            "lookup_order": {
                "name": "lookup_order",
                "description": "Read the synthetic order fixture by order ID.",
                "parameters": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}},
                    "required": ["order_id"],
                    "additionalProperties": False,
                },
            },
            "lookup_policy": {
                "name": "lookup_policy",
                "description": "Read the synthetic policy fixture by policy ID.",
                "parameters": {
                    "type": "object",
                    "properties": {"policy_id": {"type": "string"}},
                    "required": ["policy_id"],
                    "additionalProperties": False,
                },
            },
        }
        try:
            return tuple(definitions[name] for name in allowed)
        except KeyError as exc:
            raise RuntimeResolutionError("manifest contains an unsupported tool") from exc

    def _execute_tool(
        self,
        run: Run,
        call: ToolCall,
        tool_fixtures: Mapping[str, Any],
        *,
        call_index: int,
    ) -> tuple[dict[str, Any], str]:
        started = time.monotonic()
        status = "success"
        try:
            if call.name == "lookup_order" and set(call.arguments) == {"order_id"}:
                result = lookup_order(
                    call.arguments["order_id"], _fixture_map(tool_fixtures, "orders")
                )
            elif call.name == "lookup_policy" and set(call.arguments) == {"policy_id"}:
                result = lookup_policy(
                    call.arguments["policy_id"], _fixture_map(tool_fixtures, "policies")
                )
            else:
                raise ValueError("tool call is not allowlisted or has invalid arguments")
            if "error" in result:
                status = "error"
        except (KeyError, TypeError, ValueError):
            result = {"error": "tool_call_rejected"}
            status = "error"
        duration_ms = max(0, round((time.monotonic() - started) * 1000))
        if call.name in run.config.tools:
            run.record_tool(
                call.name,
                duration_ms,
                status,
                {"call_index": call_index},
            )
        return result, status

    @staticmethod
    def _assistant_tool_message(response: Completion) -> dict[str, Any]:
        tool_calls = []
        for call in response.tool_calls:
            tool_call = {
                "id": call.call_id,
                "name": call.name,
                "arguments": dict(call.arguments),
            }
            if call.provider_metadata is not None:
                tool_call["provider_metadata"] = call.provider_metadata
            tool_calls.append(tool_call)
        return {
            "role": "assistant",
            "content": response.content,
            "tool_calls": tool_calls,
        }

    @staticmethod
    def _parse_output(content: str | None) -> dict[str, Any] | None:
        if not content:
            return None
        try:
            value = json.loads(content)
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None

    @staticmethod
    def _validate_usage(response: Completion) -> None:
        if response.http_requests < 1:
            raise ValueError("provider http_requests must be positive")
        for value in (
            response.input_tokens,
            response.output_tokens,
            response.preflight_input_tokens_estimate,
        ):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("provider token usage must be a non-negative integer or unknown")


def _contains_expected(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(
            key in {"expected", "expected_answer"} or _contains_expected(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_expected(item) for item in value)
    return False


def _fixture_map(fixtures: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = fixtures.get(name, {})
    return value if isinstance(value, Mapping) else {}
