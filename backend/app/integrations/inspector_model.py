"""Opt-in bounded OpenAI-compatible model callback for Release Inspector."""

from __future__ import annotations

import http.client
import json
import math
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from backend.app.services.inspector import (
    _TOOL_SCHEMAS,
    MAX_OUTPUT_TOKENS_PER_TURN,
    MAX_TIMEOUT_SECONDS,
    MAX_TOOL_CALLS,
    InspectorModelBudgetExceeded,
    ModelTurn,
    ModelTurnResult,
    ToolCall,
)

MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 32 * 1024
MAX_MESSAGES = 20
MAX_TOOL_ARGUMENT_BYTES = 4_000
MAX_CONTENT_CHARS = 8_000
TOKEN_ESTIMATE_MODE = (
    "conservative estimate: serialized UTF-8 input bytes + 16 framing bytes "
    "+ 8 bytes per message; "
    "not CPA-tokenizer exact"
)
PROMPT_FRAMING_RESERVE_BYTES = 16
MESSAGE_FRAMING_RESERVE_BYTES = 8
_ALLOWED_TOOL_NAMES = frozenset(schema["function"]["name"] for schema in _TOOL_SCHEMAS)


class InspectorModelError(RuntimeError):
    """Safe error for an unavailable or unsupported provider response."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def create_inspector_model_turn(
    *,
    base_url: str | None,
    api_key: str | None,
    model: str | None,
) -> ModelTurn | None:
    """Create a callback from operator settings, or None when CPA is unconfigured.

    Input preflight uses a conservative compatibility estimate, not CPA's tokenizer.
    A returned completion includes provider-reported prompt/completion usage; missing
    usage is rejected, and the inspector loop enforces the aggregate reported budget.
    """
    if not base_url or not api_key or not model:
        return None
    endpoint = _completion_url(base_url)
    api_key = _bounded_setting(api_key, 4_096, "CPA API key")
    model = _bounded_setting(model, 200, "CPA model")

    def model_turn(
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        max_input_tokens: int,
        max_output_tokens: int,
        timeout_seconds: float,
    ) -> ModelTurnResult:
        if not _is_service_toolset(tools):
            raise InspectorModelError("Unsupported model tool schema.")
        if not _valid_messages(messages):
            raise InspectorModelError("Unsupported model message payload.")
        if (
            not _positive_int(max_input_tokens)
            or not _positive_int(max_output_tokens)
            or max_output_tokens > MAX_OUTPUT_TOKENS_PER_TURN
        ):
            raise InspectorModelBudgetExceeded("Invalid inspector token budget.")

        bounded_timeout = min(timeout_seconds, MAX_TIMEOUT_SECONDS)
        if not math.isfinite(bounded_timeout) or bounded_timeout <= 0:
            raise InspectorModelError("Invalid inspector request timeout.")

        body = {
            "model": model,
            "messages": list(messages),
            # max_tokens is used for broad OpenAI-compatible endpoint support.
            "max_tokens": max_output_tokens,
        }
        if tools:
            body["tools"] = list(tools)
        try:
            encoded_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        except (TypeError, ValueError):
            raise InspectorModelError("Invalid inspector request payload.") from None
        if len(encoded_body) > MAX_REQUEST_BYTES:
            raise InspectorModelBudgetExceeded("Inspector request size limit reached.")
        estimated_input_tokens = _estimate_input_tokens(messages, tools)
        if estimated_input_tokens > max_input_tokens:
            raise InspectorModelBudgetExceeded("Inspector input token budget reached.")

        request = urllib.request.Request(
            endpoint,
            data=encoded_body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "heimdall-release-inspector/0.1",
            },
            method="POST",
        )
        response_body = _post_json(request, bounded_timeout)
        result = _parse_completion(response_body)
        if not tools and result.tool_calls:
            raise InspectorModelError("Model returned a tool call when tools were disabled.")
        return result

    return model_turn


def _completion_url(base_url: str) -> str:
    base_url = _bounded_setting(base_url, 2_048, "CPA base URL")
    try:
        parts = urlsplit(base_url)
        port = parts.port
    except ValueError:
        raise ValueError("Invalid CPA base URL.") from None
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "?" in base_url
        or "#" in base_url
        or "\r" in base_url
        or "\n" in base_url
        or not parts.path.rstrip("/").endswith("/v1")
        or (port is not None and not 1 <= port <= 65_535)
    ):
        raise ValueError("CPA base URL must be an HTTP(S) /v1 endpoint.")
    return f"{base_url.rstrip('/')}/chat/completions"


def _bounded_setting(value: str, max_length: int, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValueError(f"Invalid {label} configuration.")
    if value != value.strip() or "\r" in value or "\n" in value:
        raise ValueError(f"Invalid {label} configuration.")
    return value


def _valid_messages(messages: Sequence[Mapping[str, Any]]) -> bool:
    if isinstance(messages, (str, bytes)) or not 1 <= len(messages) <= MAX_MESSAGES:
        return False
    return all(
        isinstance(message, Mapping)
        and message.get("role") in {"system", "user", "assistant", "tool"}
        for message in messages
    )


def _is_service_toolset(tools: Sequence[Mapping[str, Any]]) -> bool:
    return isinstance(tools, (list, tuple)) and (not tools or tuple(tools) == _TOOL_SCHEMAS)


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _estimate_input_tokens(
    messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]]
) -> int:
    """Use UTF-8 input bytes plus framing reserve, not provider-exact usage."""
    prompt = json.dumps(
        {"messages": list(messages), "tools": list(tools)},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return (
        len(prompt) + PROMPT_FRAMING_RESERVE_BYTES + MESSAGE_FRAMING_RESERVE_BYTES * len(messages)
    )


def _post_json(request: urllib.request.Request, timeout_seconds: float) -> bytes:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            if response.status != 200:
                raise InspectorModelError("Configured model request failed.")
            content_type = response.headers.get_content_type()
            if content_type != "application/json":
                raise InspectorModelError("Unsupported model response content type.")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except InspectorModelError:
        raise
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError,
        ValueError,
    ):
        raise InspectorModelError("Configured model request failed.") from None
    if len(body) > MAX_RESPONSE_BYTES:
        raise InspectorModelError("Model response size limit reached.")
    return body


def _parse_completion(response_body: bytes) -> ModelTurnResult:
    try:
        response = json.loads(response_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise InspectorModelError("Model returned invalid JSON.") from None
    if not isinstance(response, dict):
        raise InspectorModelError("Model returned an invalid response.")

    usage = response.get("usage")
    if not isinstance(usage, dict):
        raise InspectorModelError("Provider token usage is unavailable.")
    input_tokens = usage.get("prompt_tokens")
    output_tokens = usage.get("completion_tokens")
    if not _nonnegative_int(input_tokens) or not _nonnegative_int(output_tokens):
        raise InspectorModelError("Provider token usage is unavailable.")
    total_tokens = usage.get("total_tokens")
    if total_tokens is not None and (
        not _nonnegative_int(total_tokens) or total_tokens != input_tokens + output_tokens
    ):
        raise InspectorModelError("Provider token usage is inconsistent.")

    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise InspectorModelError("Model returned an invalid choice count.")
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason") not in {
        "stop",
        "tool_calls",
    }:
        raise InspectorModelError("Model response was incomplete.")
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise InspectorModelError("Model returned an invalid message.")
    content = message.get("content")
    if content is not None and (not isinstance(content, str) or len(content) > MAX_CONTENT_CHARS):
        raise InspectorModelError("Model response content limit reached.")

    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list) or len(raw_calls) > MAX_TOOL_CALLS:
        raise InspectorModelError("Model returned too many tool calls.")
    tool_calls = tuple(_parse_tool_call(call) for call in raw_calls)
    return ModelTurnResult(
        content=content,
        tool_calls=tool_calls,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def _parse_tool_call(raw_call: Any) -> ToolCall:
    if not isinstance(raw_call, dict) or raw_call.get("type") != "function":
        raise InspectorModelError("Model returned an invalid tool call.")
    function = raw_call.get("function")
    if not isinstance(function, dict):
        raise InspectorModelError("Model returned an invalid tool call.")
    name = function.get("name")
    arguments_json = function.get("arguments")
    if (
        not isinstance(name, str)
        or name not in _ALLOWED_TOOL_NAMES
        or not isinstance(arguments_json, str)
    ):
        raise InspectorModelError("Model returned an invalid tool call.")
    if len(arguments_json.encode("utf-8")) > MAX_TOOL_ARGUMENT_BYTES:
        raise InspectorModelError("Model tool arguments exceed the size limit.")
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError:
        arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}
    return ToolCall(
        id=raw_call.get("id", ""),
        name=name,
        arguments=arguments,
    )


def _nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
