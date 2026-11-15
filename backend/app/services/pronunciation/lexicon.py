from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_LEXICON_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "pronunciation" / "lexicon.json"
)

PronunciationLanguage = Literal["tn", "fr"]
PronunciationKind = Literal["phrase", "acronym", "word", "loanword", "contextual"]
PronunciationStatus = Literal["validated", "needs_native_validation"]
PronunciationDialect = Literal[
    "tunis_greater_tunis", "tunis", "sahel", "sfax", "neutral"
]


class PronunciationEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    arabic: str = Field(min_length=1)
    dialect: PronunciationDialect | None = "tunis_greater_tunis"
    language: PronunciationLanguage = "tn"
    kind: PronunciationKind
    aliases: tuple[str, ...] = ()
    match_patterns: tuple[str, ...] = ()
    display_context_patterns: tuple[str, ...] = ()
    latin_hint: str | None = None
    ipa: str | None = None
    tts_arabic: str | None = None
    status: PronunciationStatus
    notes: str | None = None

    @field_validator("id", "arabic", "aliases")
    @classmethod
    def _reject_blank_values(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        values = (value,) if isinstance(value, str) else value
        if any(not item.strip() for item in values):
            raise ValueError("Pronunciation IDs, spellings and aliases must not be blank")
        return value

    @field_validator("match_patterns", "display_context_patterns")
    @classmethod
    def _validate_patterns(cls, patterns: tuple[str, ...]) -> tuple[str, ...]:
        for pattern in patterns:
            if not pattern.strip():
                raise ValueError("Pronunciation patterns must not be blank")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"Invalid pronunciation pattern: {pattern!r}") from exc
        return patterns

    @model_validator(mode="after")
    def _require_match_source(self) -> PronunciationEntry:
        if not self.aliases and not self.match_patterns:
            raise ValueError("A pronunciation entry must define an alias or match pattern")
        if self.status == "validated" and not self.tts_arabic and not self.ipa:
            raise ValueError("A validated entry must define tts_arabic or ipa")
        if self.kind == "contextual" and not self.display_context_patterns:
            raise ValueError("A contextual entry must define display context patterns")
        return self


class PronunciationLexicon(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    reference_dialect: Literal["tunis_greater_tunis"]
    entries: tuple[PronunciationEntry, ...]


def load_lexicon(path: Path | None = None) -> tuple[PronunciationEntry, ...]:
    lexicon_path = path or _LEXICON_PATH
    raw = json.loads(lexicon_path.read_text(encoding="utf-8"))
    lexicon = PronunciationLexicon.model_validate(raw)
    identifiers = [entry.id for entry in lexicon.entries]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError(f"Duplicate pronunciation entry ID in {lexicon_path}")
    return lexicon.entries


@lru_cache(maxsize=1)
def get_lexicon() -> tuple[PronunciationEntry, ...]:
    return load_lexicon()
