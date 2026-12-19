"""Evaluate open-set RAG behavior against a JSONL held-out corpus."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.db.session import AsyncSessionLocal, engine
from app.services.rag_service import RAGService


async def evaluate(path: Path, top_k: int) -> tuple[int, int, int, int]:
    answerable = 0
    answerable_correct = 0
    unanswerable = 0
    false_answers = 0
    async with AsyncSessionLocal() as db:
        rag = RAGService(db)
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                response = await rag.search(row["query"], top_k=top_k)
                expected = row.get("external_id")
                hit_ids = {result.external_id for result in response.results}
                if expected:
                    answerable += 1
                    if expected in hit_ids:
                        answerable_correct += 1
                else:
                    unanswerable += 1
                    if response.results:
                        false_answers += 1
    await engine.dispose()
    return answerable, answerable_correct, unanswerable, false_answers


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()
    answerable, correct, unanswerable, false_answers = asyncio.run(
        evaluate(args.file, args.top_k)
    )
    print(
        json.dumps(
            {
                "answerable": answerable,
                "answerable_correct": correct,
                "answerable_topk_recall": (
                    round(correct / answerable, 4) if answerable else 0.0
                ),
                "unanswerable": unanswerable,
                "false_answer_count": false_answers,
                "false_answer_rate": (
                    round(false_answers / unanswerable, 4) if unanswerable else 0.0
                ),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
