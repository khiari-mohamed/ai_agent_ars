from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import LLMError
from app.core.logging import get_logger
from app.services.llm_service import LLMService

logger = get_logger(__name__)

NORMALIZER_TIMEOUT_SECONDS = 1.5
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_EIGHT_DIGITS = re.compile(r"(?<!\d)(?:\d[ -]?){7}\d(?!\d)")
_TITLE_CASE_NAME = re.compile(
    r"(?<![\w])(?:[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+)"
    r"(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,2}(?![\w])"
)
_PLACEHOLDER = re.compile(r"ARSPII[A-Z]+TOKEN")
_TUNISIAN_HINT = re.compile(
    r"\b(?:n7eb|nheb|najem|nejjem|brabi|mta3|chnowa|chnoua|win|3aslema)\b",
    re.IGNORECASE,
)
_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_PROMPT = """You correct noisy Tunisian Arabic (Darija) input written in Arabizi.
Return only JSON: {"corrected": "..."}.
Correct spelling, common Arabizi variants, and speech-recognition typos only.
Do not translate, answer, add facts, or change the speaker's intent.
Preserve all names, acronyms, numbers, and every ARSPII...TOKEN placeholder exactly.
Keep the corrected text in the same language and writing style as the input."""


@dataclass(frozen=True, slots=True)
class _MaskedText:
    text: str
    replacements: tuple[tuple[str, str], ...]


def should_normalize(
    text: str,
    *,
    language: str | None,
    has_pending_ticket: bool,
    kind_is_content: bool,
) -> bool:
    if (
        has_pending_ticket
        or not kind_is_content
        or len(text.strip()) < 20
        or len(text.split()) < 4
        or _ARABIC_SCRIPT.search(text)
    ):
        return False
    return language == "tn" or bool(_TUNISIAN_HINT.search(text))


def _mask_sensitive_text(text: str) -> _MaskedText:
    replacements: list[tuple[str, str]] = []

    def placeholder(index: int) -> str:
        letters = ""
        while index >= 0:
            letters = chr(index % 26 + ord("A")) + letters
            index = index // 26 - 1
        return f"ARSPII{letters}TOKEN"

    def mask(match: re.Match[str]) -> str:
        token = placeholder(len(replacements))
        replacements.append((token, match.group(0)))
        return token

    text = _EMAIL.sub(mask, text)
    text = _EIGHT_DIGITS.sub(mask, text)
    text = _TITLE_CASE_NAME.sub(mask, text)
    return _MaskedText(text=text, replacements=tuple(replacements))


def _restore_sensitive_text(text: str, replacements: Sequence[tuple[str, str]]) -> str | None:
    found = Counter(match.group(0) for match in _PLACEHOLDER.finditer(text))
    expected = Counter(token for token, _ in replacements)
    if found != expected:
        return None
    for token, original in replacements:
        text = text.replace(token, original)
    return text


def _parse_correction(raw: str) -> str | None:
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    corrected = data.get("corrected")
    return corrected.strip() if isinstance(corrected, str) and corrected.strip() else None


def _same_numbers(original: str, corrected: str) -> bool:
    return re.findall(r"\d+", original) == re.findall(r"\d+", corrected)


async def normalize_tunisian_text(text: str, llm: LLMService) -> str:
    masked = _mask_sensitive_text(text)
    try:
        response = await asyncio.wait_for(
            llm.complete(
                [{"role": "user", "content": masked.text}],
                system=_PROMPT,
                tools=None,
                temperature=0,
                max_tokens=128,
                fast=True,
                provider_name="openai",
            ),
            timeout=NORMALIZER_TIMEOUT_SECONDS,
        )
    except (LLMError, TimeoutError):
        logger.warning("tunisian_normalizer_unavailable")
        return text

    corrected_masked = _parse_correction(response.text)
    if corrected_masked is None:
        logger.warning("tunisian_normalizer_invalid_response")
        return text
    corrected = _restore_sensitive_text(corrected_masked, masked.replacements)
    if (
        corrected is None
        or not corrected
        or len(corrected) > max(1000, len(text) * 2)
        or not _same_numbers(text, corrected)
    ):
        logger.warning("tunisian_normalizer_rejected_correction")
        return text
    return corrected
