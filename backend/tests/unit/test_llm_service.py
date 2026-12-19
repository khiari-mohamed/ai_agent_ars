from __future__ import annotations

import pytest

from app.services.llm_service import (
    _ClaudeProvider,
    _loads_arguments,
    _to_openai_messages,
    _to_openai_tools,
)


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-haiku-5-5"])
def test_claude_5_5_requests_omit_deprecated_temperature(model: str) -> None:
    kwargs = _ClaudeProvider._kwargs(
        model=model,
        system="system",
        messages=[{"role": "user", "content": "Hello"}],
        tools=None,
        temperature=0.3,
        max_tokens=128,
    )
    assert "temperature" not in kwargs


def test_other_claude_models_keep_configured_temperature() -> None:
    kwargs = _ClaudeProvider._kwargs(
        model="claude-3-7-sonnet-latest",
        system="system",
        messages=[{"role": "user", "content": "Hello"}],
        tools=None,
        temperature=0.3,
        max_tokens=128,
    )
    assert kwargs["temperature"] == 0.3


def test_openai_tool_history_has_native_tool_calls_and_results() -> None:
    messages = [
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "call-1",
                    "name": "search_knowledge_base",
                    "input": {"query": "BS"},
                },
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call-1",
                    "content": '{"found": true}',
                    "is_error": False,
                }
            ],
        },
    ]
    converted = _to_openai_messages("system", messages)
    assert converted[1]["role"] == "assistant"
    assert converted[1]["tool_calls"][0]["id"] == "call-1"
    assert converted[2]["role"] == "tool"
    assert converted[2]["tool_call_id"] == "call-1"


def test_openai_tool_schema_is_native_function_format() -> None:
    tools = _to_openai_tools(
        [{
            "name": "search_knowledge_base",
            "description": "Search",
            "input_schema": {"type": "object", "properties": {}},
        }]
    )
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "search_knowledge_base"


def test_openai_invalid_tool_arguments_return_empty_dict() -> None:
    assert _loads_arguments("not-json", "search_knowledge_base") == {}
