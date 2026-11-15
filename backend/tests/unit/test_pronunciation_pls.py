from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.services.pronunciation import PronunciationEntry, build_pls, get_lexicon
from app.services.pronunciation.lexicon import (
    PronunciationLanguage,
    PronunciationStatus,
)
from scripts.tts_pls_test import ARS_IPA, GRAPHEMES, build_test_pls

_PLS_NAMESPACE = "http://www.w3.org/2005/01/pronunciation-lexicon"


def _entry(
    *,
    language: PronunciationLanguage = "tn",
    status: PronunciationStatus = "validated",
    ipa: str | None = "aɛʁɛs",
    arabic: str = "آ إر إس",
) -> PronunciationEntry:
    return PronunciationEntry(
        id="ars",
        arabic=arabic,
        dialect="tunis_greater_tunis",
        language=language,
        kind="acronym",
        aliases=("ARS",),
        ipa=ipa,
        tts_arabic="آ إر إس",
        status=status,
    )


def test_production_pls_contains_only_validated_ipa_rules() -> None:
    content = build_pls([_entry()])
    root = ET.fromstring(content)

    assert root.attrib["alphabet"] == "ipa"
    assert len(root.findall(f"{{{_PLS_NAMESPACE}}}lexeme")) == 2
    phoneme = root.find(
        f".//{{{_PLS_NAMESPACE}}}phoneme"
    )
    assert phoneme is not None
    assert phoneme.attrib["alphabet"] == "ipa"
    assert phoneme.text == "aɛʁɛs"


def test_production_pls_excludes_unvalidated_ipa() -> None:
    with pytest.raises(ValueError, match="No validated IPA"):
        build_pls([_entry(status="needs_native_validation")])


def test_production_pls_rejects_empty_validated_ipa() -> None:
    with pytest.raises(ValueError, match="No validated IPA"):
        build_pls([_entry(ipa=None)])


def test_pls_exports_only_the_requested_entry_language() -> None:
    tunisian = _entry()
    french = _entry(
        language="fr",
        ipa="a ɛʁ ɛs",
        arabic="ARS",
    )

    tunisian_root = ET.fromstring(build_pls([tunisian, french]))
    tunisian_graphemes = [
        lexeme.findtext(f"{{{_PLS_NAMESPACE}}}grapheme")
        for lexeme in tunisian_root.findall(f"{{{_PLS_NAMESPACE}}}lexeme")
    ]
    assert tunisian_root.attrib["{http://www.w3.org/XML/1998/namespace}lang"] == "ar"
    assert tunisian_graphemes == ["آ إر إس", "ARS"]

    french_root = ET.fromstring(
        build_pls([tunisian, french], language="fr", entry_language="fr")
    )
    french_lexemes = french_root.findall(f"{{{_PLS_NAMESPACE}}}lexeme")
    assert french_root.attrib["{http://www.w3.org/XML/1998/namespace}lang"] == "fr"
    assert len(french_lexemes) == 1
    assert (
        french_lexemes[0].findtext(f"{{{_PLS_NAMESPACE}}}grapheme") == "ARS"
    )
    assert (
        french_lexemes[0].findtext(f"{{{_PLS_NAMESPACE}}}phoneme") == "a ɛʁ ɛs"
    )


def test_current_production_lexicon_has_no_unvalidated_ipa_to_export() -> None:
    with pytest.raises(ValueError, match="No validated IPA"):
        build_pls(get_lexicon())


def test_ars_audition_pls_is_an_explicit_test_hypothesis() -> None:
    root = ET.fromstring(build_test_pls())
    lexemes = root.findall(f"{{{_PLS_NAMESPACE}}}lexeme")
    graphemes = [
        lexeme.findtext(f"{{{_PLS_NAMESPACE}}}grapheme")
        for lexeme in lexemes
    ]

    assert tuple(graphemes) == GRAPHEMES
    assert all(
        lexeme.findtext(f"{{{_PLS_NAMESPACE}}}phoneme") == ARS_IPA
        for lexeme in lexemes
    )
