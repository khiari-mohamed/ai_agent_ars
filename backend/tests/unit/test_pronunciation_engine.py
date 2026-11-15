from __future__ import annotations

import pytest

import app.services.pronunciation.engine as engine
from app.services.pronunciation import PronunciationEntry, get_lexicon
from app.services.pronunciation.lexicon import (
    PronunciationKind,
    PronunciationStatus,
)


def _entry(
    *,
    entry_id: str,
    arabic: str,
    kind: PronunciationKind,
    alias: str,
    tts_arabic: str,
    status: PronunciationStatus = "validated",
    context: tuple[str, ...] = (),
) -> PronunciationEntry:
    return PronunciationEntry(
        id=entry_id,
        arabic=arabic,
        dialect="tunis_greater_tunis",
        language="tn",
        kind=kind,
        aliases=(alias,),
        tts_arabic=tts_arabic,
        status=status,
        display_context_patterns=context,
    )


def test_lexicon_loads_validated_and_pending_entries() -> None:
    entries = get_lexicon()

    assert any(
        entry.id == "ars_tunisian_alias" and entry.status == "validated"
        for entry in entries
    )
    greeting = next(
        entry for entry in entries if entry.id == "reviewed_greeting_phrase"
    )
    reimbursement = next(
        entry for entry in entries if entry.id == "reviewed_reimbursement_phrase"
    )
    assert greeting.status == "needs_native_validation"
    assert reimbursement.status == "validated"
    ghayn = next(entry for entry in entries if entry.id == "ars_ghayn_audition_only")
    assert ghayn.status == "needs_native_validation"
    assert ghayn.tts_arabic == "آ إغ إس"


def test_only_listening_confirmed_vocalized_phrase_is_applied() -> None:
    greeting = (
        "أهلا بيك في آ إر إس. أنا المساعدة الافتراضية متاع آ إر إس، "
        "كيفاش نجم نعاونك؟"
    )
    reimbursement = (
        "باهي، نجم نسجّلك تعطيل في الرومبورسمون. "
        "أعطيني من فضلك إسمك الكامل."
    )

    assert engine.normalize_tts_pronunciation(
        greeting, display_text=greeting, language="tn"
    ) == greeting
    assert engine.normalize_tts_pronunciation(
        reimbursement, display_text=reimbursement, language="tn"
    ) == (
        "باهِي، نِجَّم نْسَجِّلِّك تَعْطِيل في الرُّومْبُورْسْمُون. "
        "أعْطِينِي مِن فَضْلِك إِسْمِك الكامِل."
    )


def test_acronym_does_not_swallow_sentence_period() -> None:
    assert engine.normalize_tts_pronunciation(
        "في ARS. باهي", display_text="x", language="tn"
    ) == "في آ إر إس. باهي"
    assert engine.normalize_tts_pronunciation(
        "chez A.R.S. merci", display_text="x", language="fr"
    ) == "chez ARS. merci"


def test_only_validated_entries_are_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    pending = _entry(
        entry_id="test_pending",
        arabic="word",
        kind="word",
        alias="word",
        tts_arabic="corrected",
        status="needs_native_validation",
    )
    monkeypatch.setattr(engine, "get_lexicon", lambda: (pending,))

    assert engine.normalize_tts_pronunciation(
        "word", display_text="word", language="tn"
    ) == "word"


def test_phrase_rules_run_before_word_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    phrase = _entry(
        entry_id="test_phrase",
        arabic="phrase",
        kind="phrase",
        alias="foo bar",
        tts_arabic="phrase-corrected",
    )
    word = _entry(
        entry_id="test_word",
        arabic="bar",
        kind="word",
        alias="bar",
        tts_arabic="word-corrected",
    )
    monkeypatch.setattr(engine, "get_lexicon", lambda: (word, phrase))

    assert engine.normalize_tts_pronunciation(
        "foo bar", display_text="foo bar", language="tn"
    ) == "phrase-corrected"


def test_contextual_rule_only_runs_when_display_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    contextual = _entry(
        entry_id="test_context",
        arabic="soundalike",
        kind="contextual",
        alias="Ikram",
        tts_arabic="CNAM",
        context=("CNAM",),
    )
    monkeypatch.setattr(engine, "get_lexicon", lambda: (contextual,))

    assert engine.normalize_tts_pronunciation(
        "Ikram", display_text="Ikram is here", language="tn"
    ) == "Ikram"
    assert engine.normalize_tts_pronunciation(
        "Ikram", display_text="CNAM is here", language="tn"
    ) == "CNAM"


def test_unknown_terms_are_preserved() -> None:
    assert engine.normalize_tts_pronunciation(
        "كلمة غير موجودة", display_text="كلمة غير موجودة", language="tn"
    ) == "كلمة غير موجودة"


def test_ghayn_hypothesis_is_not_applied_in_production() -> None:
    assert engine.normalize_tts_pronunciation(
        "ARS", display_text="ARS", language="tn"
    ) == "آ إر إس"
    assert engine.normalize_tts_pronunciation(
        "ر", display_text="ر", language="tn"
    ) == "ر"


def test_unicode_canonical_equivalence_is_normalized_before_lookup() -> None:
    decomposed_spelling = "ا\u0654رس"

    assert engine.normalize_tts_pronunciation(
        decomposed_spelling,
        display_text=decomposed_spelling,
        language="tn",
    ) == "آ إر إس"


def test_aliases_are_normalized_before_regex_compilation(monkeypatch: pytest.MonkeyPatch) -> None:
    decomposed_alias = "cafe\u0301"
    entry = _entry(
        entry_id="test_nfc_alias",
        arabic="café",
        kind="word",
        alias=decomposed_alias,
        tts_arabic="corrected",
    )
    monkeypatch.setattr(engine, "get_lexicon", lambda: (entry,))

    assert engine.normalize_tts_pronunciation(
        "café", display_text="café", language="tn"
    ) == "corrected"


def test_replacement_text_is_treated_literally(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = _entry(
        entry_id="test_literal_replacement",
        arabic="word",
        kind="word",
        alias="word",
        tts_arabic=r"\1",
    )
    monkeypatch.setattr(engine, "get_lexicon", lambda: (entry,))

    assert engine.normalize_tts_pronunciation(
        "word", display_text="word", language="tn"
    ) == r"\1"
