"""Escalation / confirmation / urgency rules checked against a real corpus.

The corpus lives in tests/data/tunisian_intents.tsv (one unique phrase per line).
Extend it whenever a real conversation shows a miss; it replaces the earlier test that
repeated ~20 phrases 300 times.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from app.services.agent_tools import is_affirmative_confirmation
from app.services.utterance_filter import detect_urgency, matches_human_request

_CORPUS = Path(__file__).resolve().parents[1] / "data" / "tunisian_intents.tsv"

_RULES: dict[str, tuple[Callable[[str], bool], bool]] = {
    "human": (matches_human_request, True),
    "no_human": (matches_human_request, False),
    "confirm": (is_affirmative_confirmation, True),
    "no_confirm": (is_affirmative_confirmation, False),
    "urgent": (detect_urgency, True),
    "no_urgent": (detect_urgency, False),
}


def _cases() -> list[tuple[str, str]]:
    cases: list[tuple[str, str]] = []
    for line in _CORPUS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        kind, text = line.split("\t", 1)
        cases.append((kind, text))
    return cases


def test_corpus_is_real_and_unique() -> None:
    cases = _cases()
    assert len(cases) >= 200
    assert len(set(cases)) == len(cases)  # unique (kind, text) pairs
    assert {kind for kind, _ in cases} == set(_RULES)


@pytest.mark.parametrize(("kind", "text"), _cases())
def test_rule_matches_corpus(kind: str, text: str) -> None:
    rule, expected = _RULES[kind]
    assert rule(text) is expected, f"{kind}: {text!r}"
