"""Adapt the agent's STT/orchestration/TTS services to an AudioSocket call."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.telephony.meta import registry

logger = get_logger(__name__)

_TERMINAL = {"ESCALATED", "CLOSED"}
MAX_SILENT_TURNS = 3

PersistTurn = Callable[[str | None, dict[str, Any]], Awaitable[None]]
OnEnd = Callable[["CallContext"], Awaitable[None]]
Synth = Callable[..., Awaitable[bytes]]
ContextFactory = Callable[[str, dict[str, Any]], Awaitable["CallContext"]]


@dataclass
class CallContext:
    orchestrator: Any
    persist_turn: PersistTurn | None = None
    on_end: OnEnd | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    hangup: bool = False
    finished: bool = False
    ticket_done: bool = False
    silent_turns: int = 0


class PhoneCallHandler:
    def __init__(
        self,
        *,
        context_factory: ContextFactory,
        stt: Any,
        synth: Synth,
        split: Callable[[str], list[str]],
        tts_concurrency: int = 2,
    ) -> None:
        self._factory = context_factory
        self._stt = stt
        self._synth = synth
        self._split = split
        self._tts_concurrency = tts_concurrency
        self._ctx: dict[str, CallContext] = {}
        self._creating: dict[str, asyncio.Task[CallContext]] = {}

    async def _create(self, call_id: str) -> CallContext:
        meta = await registry.pop(call_id)
        ctx = await self._factory(call_id, meta)
        ctx.meta = meta
        self._ctx[call_id] = ctx
        return ctx

    async def _ctx_for(self, call_id: str) -> CallContext:
        if call_id in self._ctx:
            return self._ctx[call_id]
        task = self._creating.get(call_id)
        if task is None:
            task = asyncio.create_task(self._create(call_id))
            self._creating[call_id] = task
        try:
            return await asyncio.shield(task)
        finally:
            if task.done() and self._creating.get(call_id) is task:
                self._creating.pop(call_id, None)

    def should_hangup(self, call_id: str) -> bool:
        ctx = self._ctx.get(call_id)
        return bool(ctx and ctx.hangup)

    async def greeting(self, call_id: str) -> AsyncIterator[bytes]:
        ctx = await self._ctx_for(call_id)
        async with ctx.lock:
            result = ctx.orchestrator.greeting()
            if inspect.isawaitable(result):
                result = await result
            if ctx.persist_turn:
                await ctx.persist_turn(None, result)
            async for pcm in self._deliver(ctx, result, cache=True):
                yield pcm

    async def on_utterance(self, call_id: str, pcm16k: bytes) -> AsyncIterator[bytes]:
        ctx = await self._ctx_for(call_id)
        async with ctx.lock:
            try:
                transcription = await self._stt.transcribe_pcm16(pcm16k)
            except AppError as exc:
                logger.warning("phone_stt_failed", call_id=call_id, error=str(exc))
                return
            if transcription.no_speech or not transcription.text:
                ctx.silent_turns += 1
                if ctx.silent_turns >= MAX_SILENT_TURNS:
                    ctx.hangup = True
                    logger.info("phone_hangup_silence", call_id=call_id)
                return

            ctx.silent_turns = 0
            logger.info(
                "phone_asr",
                call_id=call_id,
                language=transcription.language,
                language_confidence=transcription.language_confidence,
                avg_logprob=transcription.avg_logprob,
                duration_s=transcription.duration_s,
                processing_ms=transcription.processing_ms,
            )
            try:
                result = await ctx.orchestrator.process(
                    transcription.text,
                    language_hint=transcription.language,
                )
                if ctx.persist_turn:
                    await ctx.persist_turn(transcription.text, result)
            except AppError as exc:
                logger.warning("phone_turn_failed", call_id=call_id, error=str(exc))
                return
            async for pcm in self._deliver(ctx, result, cache=False):
                yield pcm

    async def on_dtmf(self, call_id: str, digit: str) -> None:
        logger.info("phone_dtmf", call_id=call_id, digit=digit)

    async def on_call_end(self, call_id: str) -> None:
        task = self._creating.pop(call_id, None)
        if task and not task.done():
            task.cancel()
        ctx = self._ctx.pop(call_id, None)
        if ctx and ctx.on_end:
            await ctx.on_end(ctx)

    async def _deliver(
        self, ctx: CallContext, result: dict[str, Any], *, cache: bool
    ) -> AsyncIterator[bytes]:
        state = str(getattr(result.get("state"), "value", result.get("state")) or "").upper()
        if result.get("ticket_id"):
            ctx.ticket_done = True
        if result.get("should_escalate") or state in _TERMINAL:
            ctx.hangup = True
            ctx.finished = True
        text = (result.get("tts_text") or "").strip()
        if text:
            async for pcm in self._speak(text, cache=cache):
                yield pcm

    async def _speak(self, text: str, *, cache: bool) -> AsyncIterator[bytes]:
        chunks = self._split(text)
        if not chunks:
            return
        semaphore = asyncio.Semaphore(self._tts_concurrency)

        async def synthesize(index: int, chunk: str) -> bytes:
            async with semaphore:
                return await self._synth(
                    chunk,
                    cache=cache,
                    previous_text=chunks[index - 1][-200:] if index > 0 else None,
                    next_text=chunks[index + 1][:200] if index + 1 < len(chunks) else None,
                )

        tasks = [
            asyncio.create_task(synthesize(index, chunk)) for index, chunk in enumerate(chunks)
        ]
        try:
            for task in tasks:
                try:
                    yield await task
                except AppError as exc:
                    logger.warning("phone_tts_failed", error=str(exc))
                    return
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
