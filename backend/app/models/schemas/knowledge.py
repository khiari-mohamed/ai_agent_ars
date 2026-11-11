from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["fr", "tn"]


class KnowledgeDocCreate(BaseModel):
    external_id: str | None = Field(default=None, max_length=64)
    source: str = Field(min_length=1, max_length=128)
    intent: str | None = Field(default=None, max_length=64)
    language: Language | None = None
    title: str | None = Field(default=None, max_length=1000)
    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=8000)
    metadata: dict[str, Any] | None = None


class KnowledgeDocOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    external_id: str | None = None
    row_no: int | None = None
    source: str
    intent: str | None = None
    language: str | None = None
    title: str | None = None
    question: str
    response_title: str | None = None
    answer: str
    has_audio: bool
    no_response: bool
    is_active: bool
    created_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    intent_filter: str | None = None
    language: Language | None = None
    min_score: float | None = Field(default=None, ge=0.0, le=1.0)
    answerable_only: bool = False


class KnowledgeSearchResult(BaseModel):
    doc_id: uuid.UUID
    chunk_id: uuid.UUID
    external_id: str | None = None
    row_no: int | None = None
    content: str
    title: str | None = None
    question: str
    response_title: str | None = None
    answer: str
    intent: str | None = None
    language: str | None = None
    no_response: bool
    score: float  # fused hybrid score in [0, 1]
    dense_score: float
    lexical_score: float


class KnowledgeSearchResponse(BaseModel):
    query: str
    results: list[KnowledgeSearchResult]
    took_ms: float


class KnowledgeIngestRecord(BaseModel):
    """Normalised input of the ingestion pipeline (one doc, one language)."""

    model_config = ConfigDict(frozen=True)

    external_id: str | None = Field(default=None, max_length=64)
    row_no: int | None = None
    source: str = Field(min_length=1, max_length=128)
    language: Language | None = None
    intent: str | None = Field(default=None, max_length=64)
    title: str | None = None
    question: str = Field(min_length=1)
    response_title: str | None = None
    answer: str = ""
    # Text that gets embedded and indexed lexically.
    embed_text: str = Field(min_length=1)
    content_hash: str | None = Field(default=None, max_length=64)
    has_audio: bool = False
    no_response: bool = False
    metadata: dict[str, Any] | None = None

    def fingerprint(self, embedding_model: str) -> str:
        """Hash of everything stored for this record + the embedding model. Same hash
        ⇒ nothing to re-embed or rewrite."""
        payload = self.model_dump(mode="json")
        payload["embedding_model"] = embedding_model
        encoded = json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()