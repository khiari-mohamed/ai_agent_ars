from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services.tunisian_normalizer import (
    _mask_sensitive_text,
    _restore_sensitive_text,
    normalize_tunisian_text,
    should_normalize,
)


@pytest.mark.parametrize(
    ("text", "language", "pending_ticket", "content", "expected"),
    [
        ("n7eb tawdhi7 3ala remboursmeent", None, False, True, True),
        ("Bonjour, pouvez-vous m'aider ?", "fr", False, True, False),
        ("n7eb tawdhi7 el remboursement", "tn", True, True, False),
        ("3aslema", "tn", False, False, False),
        ("Khiari Mohamed", "tn", False, True, False),
        ("أهلا بيك نحب نسأل على التغطية", "tn", False, True, False),
    ],
)
def test_normalization_gate(
    text: str,
    language: str | None,
    pending_ticket: bool,
    content: bool,
    expected: bool,
) -> None:
    assert should_normalize(
        text,
        language=language,
        has_pending_ticket=pending_ticket,
        kind_is_content=content,
    ) is expected


def test_sensitive_values_are_masked_and_restored_exactly() -> None:
    original = "Khiari Mohamed, CIN 12345678, email test@example.com"

    masked = _mask_sensitive_text(original)

    assert "12345678" not in masked.text
    assert "test@example.com" not in masked.text
    assert "Khiari Mohamed" not in masked.text
    assert _restore_sensitive_text(masked.text, masked.replacements) == original


@pytest.mark.asyncio
async def test_openai_correction_preserves_masked_pii_and_numbers() -> None:
    class FakeLLM:
        async def complete(self, messages, **kwargs):
            source = messages[0]["content"]
            return SimpleNamespace(
                text=json.dumps(
                    {"corrected": source.replace("remboursmeent", "remboursement")}
                )
            )

    original = "Khiari Mohamed n7eb remboursmeent 12345678"

    corrected = await normalize_tunisian_text(original, FakeLLM())  # type: ignore[arg-type]

    assert corrected == "Khiari Mohamed n7eb remboursement 12345678"
