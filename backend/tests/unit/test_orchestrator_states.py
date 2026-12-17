from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import LLMError
from app.services.darija_script import DarijaSettings
from app.services.llm_service import LLMResponse
from app.services.orchestrator import ConvState, Orchestrator

FR_REPLY = '{"language":"fr","display_text":"Bonjour, je vous écoute.","tts_text":"Bonjour, je vous écoute."}'
TN_REPLY = '{"language":"tn","display_text":"Behi, chnowa el mochkla ?","tts_text":"باهي، شنوّة المشكلة؟"}'


class FakeLLM:
    def __init__(self, *replies: str | Exception) -> None:
        self._replies = list(replies)
        self.calls: list[dict] = []

    async def complete(self, messages, *, system, **kwargs) -> LLMResponse:
        self.calls.append({"messages": messages, "system": system, "kwargs": kwargs})
        item = self._replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResponse("fake", "fake", item, (), "end_turn", 0, 0, 0)


@pytest.fixture
def build(monkeypatch: pytest.MonkeyPatch, memory_sessions):
    monkeypatch.setattr(
        "app.services.orchestrator.analyze_sentiment",
        AsyncMock(return_value={"score": 0.0, "label": "NEUTRE"}),
    )
    monkeypatch.setattr("app.services.orchestrator.generate_summary_and_email", AsyncMock())

    def _build(
        *replies: str | Exception,
        context: str = "",
        script: str = "arabizi",
        normalizer_enabled: bool = False,
        channel: str = "CHAT_WEB",
    ) -> tuple[Orchestrator, FakeLLM]:
        async def configured_settings() -> DarijaSettings:
            return DarijaSettings(script=script, normalizer_enabled=normalizer_enabled)  # type: ignore[arg-type]

        monkeypatch.setattr(
            "app.services.orchestrator.get_configured_darija_settings",
            configured_settings,
        )
        orch = Orchestrator(
            session_id="s1",
            conversation_id="00000000-0000-0000-0000-000000000001",
            channel=channel,
        )
        llm = FakeLLM(*replies)
        orch._llm = llm  # type: ignore[assignment]
        orch._rag = SimpleNamespace(build_context_for_llm=AsyncMock(return_value=context))  # type: ignore[assignment]
        orch._crm = AsyncMock()
        return orch, llm

    return _build


async def test_greeting_is_static_and_recorded(build, memory_sessions) -> None:
    orch, llm = build()
    result = await orch.greeting()
    assert "ARS" in result["text"] and result["tts_text"]
    assert result["state"] == ConvState.INIT.value
    assert llm.calls == []
    assert memory_sessions["s1"]["transcript"][0]["role"] == "assistant"


async def test_social_utterance_skips_retrieval(build) -> None:
    orch, llm = build(FR_REPLY)
    result = await orch.process("Bonjour")
    orch._rag.build_context_for_llm.assert_not_awaited()  # type: ignore[attr-defined]
    assert result["state"] == ConvState.ACTIVE.value
    assert result["language"] == "fr"


async def test_content_utterance_injects_kb_context(build) -> None:
    orch, llm = build(TN_REPLY, context="Réponse officielle: 15 jours")
    result = await orch.process("win remboursement mta3i")
    orch._rag.build_context_for_llm.assert_awaited_once()  # type: ignore[attr-defined]
    assert "Réponse officielle: 15 jours" in llm.calls[0]["system"]
    assert result["language"] == "tn"
    assert result["tts_text"].startswith("باهي")


async def test_tunisian_normalizer_corrects_before_retrieval_and_keeps_raw_transcript(
    build, memory_sessions
) -> None:
    orch, llm = build(
        '{"corrected":"n7eb tawdhi7 3ala remboursement"}',
        TN_REPLY,
        normalizer_enabled=True,
    )

    await orch.process("n7eb tawdhi7 3ala remboursmeent")

    assert llm.calls[0]["kwargs"]["provider_name"] == "openai"
    orch._rag.build_context_for_llm.assert_awaited_once_with(  # type: ignore[attr-defined]
        "n7eb tawdhi7 3ala remboursement",
        language=None,
    )
    assert llm.calls[1]["messages"][-1]["content"] == "n7eb tawdhi7 3ala remboursement"
    assert memory_sessions["s1"]["transcript"][0]["content"] == (
        "n7eb tawdhi7 3ala remboursmeent"
    )


async def test_human_request_escalates_without_llm(build) -> None:
    orch, llm = build()
    result = await orch.process("je veux parler à un conseiller")
    assert result["should_escalate"] and result["escalation_reason"] == "USER_REQUESTED"
    assert llm.calls == []
    follow_up = await orch.process("allo ?")
    assert follow_up["state"] == ConvState.ESCALATED.value
    assert llm.calls == []


async def test_phone_human_request_promises_callback_not_transfer(build) -> None:
    orch, _ = build(channel="VOIP")

    result = await orch.process("je veux parler à un conseiller")

    assert result["should_escalate"]
    assert result["text"] == "Un conseiller de l'ARS vous rappellera."
    assert "rappellera" in result["tts_text"]


async def test_bare_word_agent_does_not_escalate(build) -> None:
    orch, _ = build(FR_REPLY)
    result = await orch.process("personne ne m'a répondu pour mon remboursement")
    assert not result["should_escalate"]


async def test_llm_outage_escalates_with_technical_message(build) -> None:
    orch, _ = build(LLMError())
    result = await orch.process("Où en est ma réclamation ?")
    assert result["should_escalate"] and result["escalation_reason"] == "LLM_UNAVAILABLE"


async def test_phone_llm_outage_uses_callback_language(build) -> None:
    orch, _ = build(LLMError(), channel="VOIP")

    result = await orch.process("Où en est ma réclamation ?")

    assert result["should_escalate"]
    assert result["text"] == (
        "Je rencontre un problème technique. Un conseiller de l'ARS vous rappellera."
    )


async def test_contract_violation_is_flagged_not_fatal(build) -> None:
    orch, _ = build("Bonjour, voici ma réponse en texte libre")
    result = await orch.process("Quels documents pour un remboursement ?")
    assert result["degraded"] is True
    assert result["text"].startswith("Bonjour")


async def test_mixed_script_reply_is_regenerated_without_tools(build) -> None:
    mixed = (
        '{"language":"tn","display_text":"Kifeh nنجم na3awnek ?",'
        '"tts_text":"كيفاش نجم نعاونك؟"}'
    )
    corrected = (
        '{"language":"tn","display_text":"Kifeh najem na3awnek ?",'
        '"tts_text":"كيفاش نجم نعاونك؟"}'
    )
    orch, llm = build(mixed, corrected)

    result = await orch.process("brabi n7eb na3ref")

    assert len(llm.calls) == 2
    assert llm.calls[1]["kwargs"]["tools"] is None
    assert "arabizi" in llm.calls[0]["system"]
    assert "Kifeh najem na3awnek" in result["text"]


async def test_arabizi_fallback_removes_arabic_after_failed_repair(build) -> None:
    mixed = '{"language":"tn","display_text":"نجم","tts_text":"نجم"}'
    orch, _ = build(mixed, mixed)

    result = await orch.process("brabi n7eb na3ref")

    assert result["text"] == "njm"
    assert result["tts_text"] == "نجم"
    assert result["degraded"] is True


async def test_arabic_mode_displays_the_arabic_tts_text(build) -> None:
    arabizi_reply = (
        '{"language":"tn","display_text":"Kifeh najem na3awnek ?",'
        '"tts_text":"كيفاش نجم نعاونك؟"}'
    )
    orch, llm = build(arabizi_reply, script="arabic")

    result = await orch.process("brabi n7eb na3ref")

    assert result["text"] == "كيفاش نجم نعاونك؟"
    assert len(llm.calls) == 1


async def test_arabic_mode_pronounces_cnam_as_alknam(build) -> None:
    reply = (
        '{"language":"tn","display_text":"CNAM ta3mel remboursement.",'
        '"tts_text":"إكرام تعمل رومبورسمون."}'
    )
    orch, _ = build(reply, script="arabic")

    result = await orch.process("3aslema", language_hint="tn")

    assert result["text"] == "الكنام تعمل رومبورسمون."
    assert result["tts_text"] == "الكنام تعمل رومبورسمون."


async def test_arabic_mode_never_returns_an_empty_reply_without_tts(build) -> None:
    reply = '{"language":"tn","display_text":"Kifeh najem na3awnek?","tts_text":""}'
    orch, _ = build(reply, script="arabic")

    result = await orch.process("3aslema", language_hint="tn")

    assert result["text"]
    assert "عندي مشكلة تقنية" in result["text"]
    assert result["degraded"] is True
