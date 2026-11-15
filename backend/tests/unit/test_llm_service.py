from __future__ import annotations

import pytest

from app.services.llm_service import _ClaudeProvider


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
