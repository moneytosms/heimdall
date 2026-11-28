from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from http.client import HTTPException, HTTPSConnection
from typing import Any
from urllib.parse import quote, urlsplit

from .provider_protocol import Completion, Provider, ToolCall

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_API_REVISION = "2026-05-20"
_HTTP_TIMEOUT_SECONDS = 60.0
_SUPPORTED_TEMPERATURE = re.compile(r"^gemini-(\d+)(?:\.(\d+))?(?:-|$)", re.IGNORECASE)

HttpTransport = Callable[
    [str, Mapping[str, str], Mapping[str, Any], float],
    tuple[int, Mapping[str, Any]],
]


class GeminiProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        http_requests: int,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        preflight_input_tokens_estimate: int | None = None,
    ) -> None:
        super().__init__(message)
        self.http_requests = http_requests
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.preflight_input_tokens_estimate = preflight_input_tokens_estimate


def _https_post_json(
    url: str,
    headers: Mapping[str, str],
    payload: Mapping[str, Any],
    timeout: float,
) -> tuple[int, Mapping[str, Any]]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "generativelanguage.googleapis.com":
        raise ValueError("Gemini requests must use the canonical HTTPS API host")

    connection = HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=timeout)
    try:
        connection.request(
            "POST",
            parsed.path,
            body=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers=headers,
        )
        response = connection.getresponse()
        decoded = json.loads(response.read())
        if not isinstance(decoded, Mapping):
            raise TypeError("Gemini returned a non-object JSON response")
        return response.status, decoded
    finally:
        connection.close()


def _is_temperature_unsupported(model: str) -> bool:
    match = _SUPPORTED_TEMPERATURE.match(model)
    if match is None:
        raise ValueError("Gemini model ID must include an explicit version")
    major, minor = int(match.group(1)), int(match.group(2) or 0)
    return major > 3 or (major == 3 and minor >= 6)


def _requires_thought_signature(model: str) -> bool:
    match = _SUPPORTED_TEMPERATURE.match(model)
    return match is not None and int(match.group(1)) >= 3


def _validate_messages(
    messages: Sequence[Mapping[str, Any]],
    allowed_tool_names: set[str],
    require_thought_signature: bool,
) -> tuple[list[dict[str, Any]], str | None]:
    contents: list[dict[str, Any]] = []
    system_instructions: list[str] = []
    call_ids: dict[str, str] = {}
    last_was_tool_response = False

    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role == "system":
            if not isinstance(content, str):
                raise ValueError("System message content must be text")
            system_instructions.append(content)
            continue

        if role in ("user", "assistant"):
            if role == "user" and not isinstance(content, str):
                raise ValueError("User message content must be text")
            if role == "assistant" and content is not None and not isinstance(content, str):
                raise ValueError("Assistant message content must be text or null")

            parts: list[dict[str, Any]] = []
            if isinstance(content, str) and content:
                parts.append({"text": content})

            if role == "assistant":
                calls = message.get("tool_calls", [])
                if not isinstance(calls, list):
                    raise ValueError("Assistant tool_calls must be a list")
                turn_has_signature = False
                for call in calls:
                    if not isinstance(call, Mapping):
                        raise TypeError("Assistant tool call must be an object")
                    name = call.get("name")
                    arguments = call.get("arguments")
                    call_id = call.get("id")
                    if not isinstance(name, str) or name not in allowed_tool_names:
                        raise ValueError("Assistant requested an undeclared tool")
                    if not isinstance(arguments, Mapping):
                        raise TypeError("Tool call arguments must be an object")
                    if call_id is not None and not isinstance(call_id, str):
                        raise ValueError("Tool call id must be text or null")
                    if require_thought_signature and not call_id:
                        raise ValueError("Gemini 3 and 4 tool calls require a call id")
                    metadata = call.get("provider_metadata")
                    if metadata is not None and not isinstance(metadata, Mapping):
                        raise TypeError("Tool call provider_metadata must be an object or null")
                    thought_signature = metadata.get("thoughtSignature") if metadata else None
                    if thought_signature is not None and (
                        not isinstance(thought_signature, str) or not thought_signature
                    ):
                        raise ValueError("Gemini thoughtSignature must be non-empty text")
                    if thought_signature is not None:
                        turn_has_signature = True
                    function_call: dict[str, Any] = {"name": name, "args": dict(arguments)}
                    if call_id:
                        function_call["id"] = call_id
                        call_ids[call_id] = name
                    function_part: dict[str, Any] = {"functionCall": function_call}
                    if thought_signature is not None:
                        function_part["thoughtSignature"] = thought_signature
                    parts.append(function_part)
                if require_thought_signature and calls and not turn_has_signature:
                    raise ValueError("Gemini 3 and 4 tool calls require a thoughtSignature")

            if not parts:
                raise ValueError("Conversation contains an empty message")
            contents.append({"role": "user" if role == "user" else "model", "parts": parts})
            last_was_tool_response = False
            continue

        if role == "tool":
            name = message.get("name")
            call_id = message.get("tool_call_id")
            if not isinstance(name, str) or name not in allowed_tool_names:
                raise ValueError("Tool response name is undeclared")
            if call_id is not None and not isinstance(call_id, str):
                raise ValueError("Tool response id must be text or null")
            if require_thought_signature and not call_id:
                raise ValueError("Gemini 3 and 4 tool responses require a call id")
            if call_id in call_ids and call_ids[call_id] != name:
                raise ValueError("Tool response does not match its tool call")
            if require_thought_signature and call_id not in call_ids:
                raise ValueError("Gemini 3 and 4 tool response has no matching call")
            if not isinstance(content, str):
                raise ValueError("Tool response content must be JSON text")
            try:
                response = json.loads(content)
            except (json.JSONDecodeError, TypeError):
                raise ValueError("Tool response content must be a JSON object") from None
            if not isinstance(response, Mapping):
                raise ValueError("Tool response content must be a JSON object")

            function_response: dict[str, Any] = {"name": name, "response": dict(response)}
            if call_id in call_ids:
                function_response["id"] = call_id
            if last_was_tool_response:
                contents[-1]["parts"].append({"functionResponse": function_response})
            else:
                contents.append(
                    {"role": "user", "parts": [{"functionResponse": function_response}]}
                )
            last_was_tool_response = True
            continue

        raise ValueError("Unsupported message role")

    if not contents or contents[0]["role"] != "user":
        raise ValueError("Gemini conversation must start with a user message")

    system_instruction = "\n\n".join(system_instructions) or None
    return contents, system_instruction


def _validate_tools(tools: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
    declarations: list[dict[str, Any]] = []
    names: set[str] = set()
    for tool in tools:
        name = tool.get("name")
        description = tool.get("description")
        parameters = tool.get("parameters")
        if not isinstance(name, str) or not name or name in names:
            raise ValueError("Tool names must be non-empty and unique")
        if not isinstance(description, str) or not isinstance(parameters, Mapping):
            raise TypeError("Tool description and JSON-schema parameters are required")
        declarations.append(
            {
                "name": name,
                "description": description,
                "parametersJsonSchema": dict(parameters),
            }
        )
        names.add(name)
    return declarations, names


def _required_count(value: Any, field: str = "totalTokens") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Gemini response has no valid {field}")
    return value


def _optional_count(usage: Mapping[str, Any], field: str) -> int:
    value = usage.get(field)
    return 0 if value is None else _required_count(value, field)


def _usage_tokens(response: Mapping[str, Any]) -> tuple[int, int, int]:
    usage = response.get("usageMetadata")
    if not isinstance(usage, Mapping):
        raise TypeError("Gemini response omitted usageMetadata")
    prompt_tokens = _required_count(usage.get("promptTokenCount"), "promptTokenCount")
    total_tokens = _required_count(usage.get("totalTokenCount"), "totalTokenCount")
    tool_prompt_tokens = _optional_count(usage, "toolUsePromptTokenCount")
    cached_tokens = _optional_count(usage, "cachedContentTokenCount")
    thought_tokens = _optional_count(usage, "thoughtsTokenCount")
    candidate_tokens = _optional_count(usage, "candidatesTokenCount")
    if cached_tokens > prompt_tokens:
        raise ValueError("Gemini cached token count exceeds promptTokenCount")
    input_tokens = prompt_tokens + tool_prompt_tokens
    if input_tokens > total_tokens:
        raise ValueError("Gemini usage total is below its input count")
    # promptTokenCount includes cached tokens; totalTokenCount includes thoughts and output.
    output_tokens = total_tokens - input_tokens
    if thought_tokens + candidate_tokens > output_tokens:
        raise ValueError("Gemini output breakdown exceeds totalTokenCount")
    return input_tokens, output_tokens, total_tokens


def _completion_content(
    response: Mapping[str, Any],
    allowed_tool_names: set[str],
    require_thought_signature: bool,
) -> tuple[str | None, tuple[ToolCall, ...]]:
    candidates = response.get("candidates")
    if not isinstance(candidates, list):
        raise TypeError("Gemini candidates must be a list")
    if len(candidates) != 1:
        raise ValueError("Gemini response must contain exactly one candidate")
    if not isinstance(candidates[0], Mapping):
        raise TypeError("Gemini candidate must be an object")
    content = candidates[0].get("content")
    if not isinstance(content, Mapping):
        raise TypeError("Gemini candidate omitted content")
    parts = content.get("parts")
    if not isinstance(parts, list):
        raise TypeError("Gemini candidate omitted parts")

    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    turn_has_signature = False
    for part in parts:
        if not isinstance(part, Mapping):
            raise TypeError("Gemini candidate part must be an object")
        if "text" in part:
            text = part["text"]
            if not isinstance(text, str):
                raise ValueError("Gemini candidate text must be text")
            text_parts.append(text)
        if "functionCall" in part:
            function_call = part["functionCall"]
            if not isinstance(function_call, Mapping):
                raise ValueError("Gemini functionCall must be an object")
            name = function_call.get("name")
            arguments = function_call.get("args", {})
            call_id = function_call.get("id")
            if not isinstance(name, str) or name not in allowed_tool_names:
                raise ValueError("Gemini requested an undeclared tool")
            if not isinstance(arguments, Mapping):
                raise ValueError("Gemini tool arguments must be an object")
            if call_id is not None and not isinstance(call_id, str):
                raise ValueError("Gemini tool call id must be text or null")
            if require_thought_signature and not call_id:
                raise ValueError("Gemini 3 and 4 tool call response omitted its call id")
            thought_signature = part.get("thoughtSignature")
            if thought_signature is not None and (
                not isinstance(thought_signature, str) or not thought_signature
            ):
                raise ValueError("Gemini thoughtSignature must be non-empty text")
            if thought_signature is not None:
                turn_has_signature = True
            provider_metadata = (
                {"thoughtSignature": thought_signature} if thought_signature is not None else None
            )
            tool_calls.append(
                ToolCall(
                    name=name,
                    arguments=dict(arguments),
                    call_id=call_id,
                    provider_metadata=provider_metadata,
                )
            )

    if not text_parts and not tool_calls:
        raise ValueError("Gemini candidate contained no text or tool calls")
    if require_thought_signature and tool_calls and not turn_has_signature:
        raise ValueError("Gemini 3 and 4 tool call response omitted required thoughtSignature")
    text = "".join(text_parts) or None
    return text, tuple(tool_calls)


class GeminiProvider(Provider):
    """Direct Gemini Developer API adapter; the base is the native v1beta API.

    countTokens is a preflight estimate, not a guaranteed upper bound. The provider
    rejects estimates that leave no output budget, caps maxOutputTokens to the
    remaining allowance, then checks the actual totalTokenCount before returning.
    """

    def __init__(self, api_key: str, http: HttpTransport | None = None) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("Gemini API key is required")
        self._api_key = api_key
        self._http = http if http is not None else _https_post_json

    def _request(
        self,
        endpoint: str,
        payload: Mapping[str, Any],
        *,
        stage: str,
        http_requests: int,
        preflight_input_tokens_estimate: int | None = None,
    ) -> Mapping[str, Any]:
        headers = {
            "x-goog-api-key": self._api_key,
            "Api-Revision": GEMINI_API_REVISION,
            "Content-Type": "application/json",
        }
        try:
            status, response = self._http(
                f"{GEMINI_API_BASE_URL}/{endpoint}",
                headers,
                payload,
                _HTTP_TIMEOUT_SECONDS,
            )
        except (HTTPException, OSError, TypeError, ValueError) as exc:
            raise GeminiProviderError(
                f"Gemini {stage} request failed ({type(exc).__name__})",
                http_requests=http_requests,
                preflight_input_tokens_estimate=preflight_input_tokens_estimate,
            ) from None
        if not isinstance(status, int) or status < 200 or status >= 300:
            raise GeminiProviderError(
                f"Gemini {stage} request returned HTTP {status}",
                http_requests=http_requests,
                preflight_input_tokens_estimate=preflight_input_tokens_estimate,
            )
        if not isinstance(response, Mapping):
            raise GeminiProviderError(
                f"Gemini {stage} response was not a JSON object",
                http_requests=http_requests,
                preflight_input_tokens_estimate=preflight_input_tokens_estimate,
            )
        return response

    def complete(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        temperature: float,
        max_output_tokens: int,
        max_total_tokens: int,
    ) -> Completion:
        if not isinstance(model, str):
            raise TypeError("Gemini model must be a model ID")
        if not model or model.strip() != model or "/" in model or ":" in model:
            raise ValueError("Gemini model must be a model ID")
        if _is_temperature_unsupported(model):
            raise ValueError("Gemini 3.6 Flash and newer do not support temperature")
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
            raise TypeError("temperature must be a number from 0 to 2")
        if not math.isfinite(temperature) or not 0 <= temperature <= 2:
            raise ValueError("temperature must be a number from 0 to 2")
        if isinstance(max_output_tokens, bool) or not isinstance(max_output_tokens, int):
            raise TypeError("max_output_tokens must be a positive integer")
        if max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be a positive integer")
        if isinstance(max_total_tokens, bool) or not isinstance(max_total_tokens, int):
            raise TypeError("max_total_tokens must be a positive integer")
        if max_total_tokens <= 0:
            raise ValueError("max_total_tokens must be a positive integer")

        declarations, allowed_tool_names = _validate_tools(tools)
        require_thought_signature = _requires_thought_signature(model)
        contents, system_instruction = _validate_messages(
            messages, allowed_tool_names, require_thought_signature
        )
        count_input: dict[str, Any] = {"model": f"models/{model}", "contents": contents}
        if system_instruction is not None:
            count_input["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if declarations:
            count_input["tools"] = [{"functionDeclarations": declarations}]

        count_response = self._request(
            f"models/{quote(model, safe='')}:countTokens",
            {"generateContentRequest": count_input},
            stage="countTokens",
            http_requests=1,
        )
        try:
            estimated_input_tokens = _required_count(count_response.get("totalTokens"))
        except ValueError as exc:
            raise GeminiProviderError(
                str(exc),
                http_requests=1,
            ) from None

        output_cap = min(max_output_tokens, max_total_tokens - estimated_input_tokens)
        if output_cap <= 0:
            raise GeminiProviderError(
                "Gemini input estimate leaves no output-token allowance",
                http_requests=1,
                preflight_input_tokens_estimate=estimated_input_tokens,
            )

        generation_payload = {
            "contents": contents,
            "generationConfig": {
                "candidateCount": 1,
                "temperature": temperature,
                "maxOutputTokens": output_cap,
            },
        }
        if system_instruction is not None:
            generation_payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if declarations:
            generation_payload["tools"] = [{"functionDeclarations": declarations}]

        generation_response = self._request(
            f"models/{quote(model, safe='')}:generateContent",
            generation_payload,
            stage="generateContent",
            http_requests=2,
            preflight_input_tokens_estimate=estimated_input_tokens,
        )
        try:
            input_tokens, output_tokens, total_tokens = _usage_tokens(generation_response)
        except (TypeError, ValueError) as exc:
            raise GeminiProviderError(
                str(exc),
                http_requests=2,
                preflight_input_tokens_estimate=estimated_input_tokens,
            ) from None
        if output_tokens > output_cap:
            raise GeminiProviderError(
                "Gemini actual output tokens exceeded maxOutputTokens",
                http_requests=2,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                preflight_input_tokens_estimate=estimated_input_tokens,
            )
        if total_tokens > max_total_tokens:
            raise GeminiProviderError(
                "Gemini actual token usage exceeded the completion allowance",
                http_requests=2,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                preflight_input_tokens_estimate=estimated_input_tokens,
            )
        try:
            content, tool_calls = _completion_content(
                generation_response, allowed_tool_names, require_thought_signature
            )
        except (TypeError, ValueError) as exc:
            raise GeminiProviderError(
                str(exc),
                http_requests=2,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                preflight_input_tokens_estimate=estimated_input_tokens,
            ) from None

        return Completion(
            content=content,
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            http_requests=2,
            preflight_input_tokens_estimate=estimated_input_tokens,
        )
