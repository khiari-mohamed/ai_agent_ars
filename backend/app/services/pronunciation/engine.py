from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from app.core.logging import get_logger
from app.services.pronunciation.lexicon import PronunciationEntry, get_lexicon

logger = get_logger(__name__)

_KIND_PRIORITY = {
    "phrase": 0,
    "acronym": 1,
    "word": 2,
    "loanword": 3,
    "contextual": 4,
}


def _flags(entry: PronunciationEntry) -> int:
    return re.IGNORECASE if entry.language == "fr" or entry.kind == "acronym" else 0


@lru_cache(maxsize=256)
def _compile_match(entry: PronunciationEntry) -> re.Pattern[str]:
    alternatives = list(entry.match_patterns)
    alternatives.extend(
        re.escape(unicodedata.normalize("NFC", alias)) for alias in entry.aliases
    )
    alternatives.sort(key=len, reverse=True)
    body = "|".join(f"(?:{pattern})" for pattern in alternatives)
    return re.compile(
        rf"(?<![\w])(?:{body})(?![\w])",
        _flags(entry),
    )


@lru_cache(maxsize=256)
def _compile_context(entry: PronunciationEntry) -> tuple[re.Pattern[str], ...]:
    return tuple(
        re.compile(rf"(?<![\w])(?:{pattern})(?![\w])", _flags(entry))
        for pattern in entry.display_context_patterns
    )


def _context_matches(entry: PronunciationEntry, display_text: str) -> bool:
    return any(pattern.search(display_text) for pattern in _compile_context(entry))


def _apply_entries(
    text: str,
    *,
    display_text: str,
    language: str,
    entries: tuple[PronunciationEntry, ...],
) -> str:
    ordered = sorted(entries, key=lambda entry: _KIND_PRIORITY[entry.kind])
    for entry in ordered:
        tts_arabic = entry.tts_arabic
        if (
            entry.status != "validated"
            or entry.language != language
            or not tts_arabic
        ):
            continue
        if entry.kind == "contextual" and not _context_matches(entry, display_text):
            continue
        updated, count = _compile_match(entry).subn(
            lambda _match, replacement=tts_arabic: replacement, text
        )
        if count and updated != text:
            logger.info(
                "pronunciation_correction_applied",
                entry_id=entry.id,
                language=language,
                matches=count,
            )
        text = updated
    return text


def normalize_tts_pronunciation(
    text: str, *, display_text: str, language: str
) -> str:
    if language not in {"tn", "fr"}:
        return text
    return _apply_entries(
        unicodedata.normalize("NFC", text),
        display_text=unicodedata.normalize("NFC", display_text),
        language=language,
        entries=get_lexicon(),
    )
