from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from support_agent.provider import GeminiProvider, GeminiProviderError

MODEL = "gemini-3.5-flash-lite"
TOOLS = [
    {
        "name": "lookup_order",
        "description": "Look up a mock order.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
    }
]
MESSAGES = [
    {"role": "system", "content": "Use mock support data."},
    {"role": "user", "content": "Check O-1."},
]


class FakeHTTP:
    def __init__(self, *responses: tuple[int, Mapping[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, Mapping[str, str], Mapping[str, Any], float]] = []

    def __call__(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout: float,
    ) -> tuple[int, Mapping[str, Any]]:
        self.calls.append((url, dict(headers), payload, timeout))
        return self.responses.pop(0)


def generation_response(
    *,
    prompt_tokens: int = 74,
    total_tokens: int = 83,
    tool_prompt_tokens: int = 1,
    thought_tokens: int = 3,
    candidate_tokens: int = 5,
    parts: list[Mapping[str, Any]] | None = None,
) -> Mapping[str, Any]:
    return {
        "candidates": [
            {
                "content": {"role": "model", "parts": parts or [{"text": "Done."}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": prompt_tokens,
            "cachedContentTokenCount": 10,
            "toolUsePromptTokenCount": tool_prompt_tokens,
            "thoughtsTokenCount": thought_tokens,
            "candidatesTokenCount": candidate_tokens,
            "totalTokenCount": total_tokens,
        },
    }


def test_native_count_and_generation_share_model_messages_and_tools() -> None:
    http = FakeHTTP((200, {"totalTokens": 70}), (200, generation_response()))

    result = GeminiProvider("secret-key", http=http).complete(
        model=MODEL,
        messages=MESSAGES,
        tools=TOOLS,
        temperature=0.4,
        max_output_tokens=80,
        max_total_tokens=100,
    )

    count_url, count_headers, count_payload, _ = http.calls[0]
    generate_url, generate_headers, generate_payload, _ = http.calls[1]
    counted = count_payload["generateContentRequest"]
    assert count_url.endswith("/models/gemini-3.5-flash-lite:countTokens")
    assert generate_url.endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert counted["model"] == f"models/{MODEL}"
    assert counted["contents"] == generate_payload["contents"]
    assert counted["systemInstruction"] == generate_payload["systemInstruction"]
    assert counted["tools"] == generate_payload["tools"]
    assert (
        counted["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"]
        == TOOLS[0]["parameters"]
    )
    assert generate_payload["generationConfig"] == {
        "candidateCount": 1,
        "temperature": 0.4,
        "maxOutputTokens": 30,
    }
    assert (
        count_headers
        == generate_headers
        == {
            "x-goog-api-key": "secret-key",
            "Api-Revision": "2026-05-20",
            "Content-Type": "application/json",
        }
    )
    assert result.content == "Done."
    assert result.input_tokens == 75
    assert result.output_tokens == 8
    assert result.preflight_input_tokens_estimate == 70
    assert result.http_requests == 2
    assert len(http.calls) == 2


def test_maps_assistant_function_calls_and_tool_responses() -> None:
    messages = [
        {"role": "user", "content": "Check O-1."},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call-1",
                    "name": "lookup_order",
                    "arguments": {"order_id": "O-1"},
                    "provider_metadata": {"thoughtSignature": "sig-prev"},
                }
            ],
        },
        {
            "role": "tool",
            "name": "lookup_order",
            "tool_call_id": "call-1",
            "content": '{"status":"found"}',
        },
    ]
    response = generation_response(
        parts=[
            {
                "functionCall": {
                    "id": "call-2",
                    "name": "lookup_order",
                    "args": {"order_id": "O-2"},
                },
                "thoughtSignature": "sig-next",
            }
        ]
    )
    http = FakeHTTP((200, {"totalTokens": 50}), (200, response))

    result = GeminiProvider("key", http=http).complete(
        model=MODEL,
        messages=messages,
        tools=TOOLS,
        temperature=0.2,
        max_output_tokens=32,
        max_total_tokens=100,
    )

    counted = http.calls[0][2]["generateContentRequest"]
    generated = http.calls[1][2]
    assert counted["contents"] == generated["contents"]
    assert counted["tools"] == generated["tools"]
    assert counted["contents"][1] == {
        "role": "model",
        "parts": [
            {
                "functionCall": {
                    "name": "lookup_order",
                    "args": {"order_id": "O-1"},
                    "id": "call-1",
                },
                "thoughtSignature": "sig-prev",
            }
        ],
    }
    assert counted["contents"][2] == {
        "role": "user",
        "parts": [
            {
                "functionResponse": {
                    "name": "lookup_order",
                    "response": {"status": "found"},
                    "id": "call-1",
                }
            }
        ],
    }
    assert result.content is None
    assert result.tool_calls[0].name == "lookup_order"
    assert result.tool_calls[0].arguments == {"order_id": "O-2"}
    assert result.tool_calls[0].call_id == "call-2"
    assert result.tool_calls[0].provider_metadata == {"thoughtSignature": "sig-next"}


def test_gemini_three_tool_call_without_history_signature_fails_before_http() -> None:
    http = FakeHTTP()
    messages = [
        {"role": "user", "content": "Check O-1."},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "call-1", "name": "lookup_order", "arguments": {"order_id": "O-1"}}
            ],
        },
    ]

    with pytest.raises(ValueError, match="require a thoughtSignature"):
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert http.calls == []


def test_gemini_three_tool_call_without_response_signature_fails_closed() -> None:
    response = generation_response(
        parts=[{"functionCall": {"id": "call-2", "name": "lookup_order", "args": {}}}]
    )
    http = FakeHTTP((200, {"totalTokens": 70}), (200, response))

    with pytest.raises(GeminiProviderError, match="omitted required thoughtSignature") as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.input_tokens == 75
    assert error.value.output_tokens == 8
    assert error.value.preflight_input_tokens_estimate == 70
    assert error.value.http_requests == 2
    assert len(http.calls) == 2


def test_estimate_that_exhausts_allowance_stops_before_generation() -> None:
    http = FakeHTTP((200, {"totalTokens": 100}))

    with pytest.raises(GeminiProviderError) as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.http_requests == 1
    assert error.value.input_tokens is None
    assert error.value.preflight_input_tokens_estimate == 100
    assert len(http.calls) == 1


def test_actual_total_overrun_is_rejected_without_retry() -> None:
    http = FakeHTTP(
        (200, {"totalTokens": 70}),
        (200, generation_response(total_tokens=101, candidate_tokens=23)),
    )

    with pytest.raises(GeminiProviderError, match="actual token usage exceeded") as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.http_requests == 2
    assert error.value.input_tokens == 75
    assert error.value.output_tokens == 26
    assert error.value.preflight_input_tokens_estimate == 70
    assert len(http.calls) == 2


def test_actual_output_overrun_is_rejected_even_if_total_fits() -> None:
    http = FakeHTTP(
        (200, {"totalTokens": 70}),
        (
            200,
            generation_response(
                prompt_tokens=60,
                total_tokens=100,
                thought_tokens=3,
                candidate_tokens=36,
            ),
        ),
    )

    with pytest.raises(GeminiProviderError, match="exceeded maxOutputTokens") as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.input_tokens == 61
    assert error.value.output_tokens == 39
    assert error.value.preflight_input_tokens_estimate == 70
    assert len(http.calls) == 2


def test_unexpected_multiple_candidates_are_rejected() -> None:
    response = generation_response()
    response["candidates"] = [response["candidates"][0], response["candidates"][0]]
    http = FakeHTTP((200, {"totalTokens": 70}), (200, response))

    with pytest.raises(GeminiProviderError, match="exactly one candidate") as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.input_tokens == 75
    assert error.value.output_tokens == 8
    assert error.value.preflight_input_tokens_estimate == 70
    assert len(http.calls) == 2


def test_count_failure_is_not_retried_or_followed_by_generation() -> None:
    http = FakeHTTP((429, {"error": {"message": "redacted provider detail"}}))

    with pytest.raises(GeminiProviderError, match="HTTP 429") as error:
        GeminiProvider("secret-key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert "secret-key" not in str(error.value)
    assert "redacted provider detail" not in str(error.value)
    assert error.value.http_requests == 1
    assert len(http.calls) == 1


def test_generation_failure_is_not_retried() -> None:
    http = FakeHTTP((200, {"totalTokens": 70}), (503, {"error": {"message": "unavailable"}}))

    with pytest.raises(GeminiProviderError, match="HTTP 503") as error:
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=MESSAGES,
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert error.value.http_requests == 2
    assert "unavailable" not in str(error.value)
    assert len(http.calls) == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model": "gemini-3.8-flash", "temperature": 0.2},
        {"model": "gemini-4-hydrogen", "temperature": 0.2},
        {"model": MODEL, "temperature": 2.1},
    ],
)
def test_unsupported_temperature_fails_before_http(kwargs: Mapping[str, Any]) -> None:
    http = FakeHTTP()

    with pytest.raises(ValueError, match="temperature"):
        GeminiProvider("key", http=http).complete(
            model=kwargs["model"],
            messages=MESSAGES,
            tools=TOOLS,
            temperature=kwargs["temperature"],
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert http.calls == []


def test_invalid_conversation_fails_before_http() -> None:
    http = FakeHTTP()

    with pytest.raises(ValueError, match="start with a user"):
        GeminiProvider("key", http=http).complete(
            model=MODEL,
            messages=[{"role": "assistant", "content": "not a user turn"}],
            tools=TOOLS,
            temperature=0.2,
            max_output_tokens=40,
            max_total_tokens=100,
        )

    assert http.calls == []
