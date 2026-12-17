from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from uuid import uuid4

import pytest

from scripts.reindex_knowledge_docs import _load_sources


class _Result:
    def __init__(self, *, scalar: str | None = None, rows: list[object] | None = None) -> None:
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self) -> str | None:
        return self._scalar

    def __iter__(self) -> Iterator[object]:
        return iter(self._rows)


class _Session:
    def __init__(self, results: list[_Result]) -> None:
        self._results = iter(results)

    async def execute(self, _statement: object) -> _Result:
        return next(self._results)


@pytest.mark.asyncio
async def test_load_sources_preserves_staged_text_and_falls_back_for_missing_docs() -> None:
    staged_id = uuid4()
    fallback_id = uuid4()
    session = _Session(
        [
            _Result(scalar="knowledge_chunks_legacy"),
            _Result(
                rows=[
                    SimpleNamespace(
                        doc_id=staged_id,
                        content="original stored chunk",
                        chunk_index=0,
                        token_count=3,
                    )
                ]
            ),
            _Result(
                rows=[
                    SimpleNamespace(id=staged_id, title="Old title", question="Old question"),
                    SimpleNamespace(
                        id=fallback_id,
                        title="  New title ",
                        question=" New question ",
                    ),
                ]
            ),
        ]
    )

    sources, fallback_count, legacy_exists = await _load_sources(session)  # type: ignore[arg-type]

    assert legacy_exists is True
    assert fallback_count == 1
    assert [(source.doc_id, source.content) for source in sources] == [
        (staged_id, "original stored chunk"),
        (fallback_id, "New title\nNew question"),
    ]
