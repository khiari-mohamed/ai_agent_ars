from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterable

from app.services.pronunciation.lexicon import (
    PronunciationEntry,
    PronunciationLanguage,
)

_PLS_NAMESPACE = "http://www.w3.org/2005/01/pronunciation-lexicon"
_XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("", _PLS_NAMESPACE)


def build_pls(
    entries: Iterable[PronunciationEntry],
    *,
    language: str = "ar",
    entry_language: PronunciationLanguage = "tn",
) -> bytes:
    eligible = [
        entry
        for entry in entries
        if (
            entry.status == "validated"
            and entry.ipa
            and entry.language == entry_language
        )
    ]
    if not eligible:
        raise ValueError("No validated IPA pronunciations are available for PLS export")

    root = ET.Element(
        f"{{{_PLS_NAMESPACE}}}lexicon",
        {
            "version": "1.0",
            "alphabet": "ipa",
            f"{{{_XML_NAMESPACE}}}lang": language,
        },
    )
    seen: set[str] = set()
    for entry in eligible:
        for grapheme in (entry.arabic, *entry.aliases):
            if grapheme in seen:
                continue
            seen.add(grapheme)
            lexeme = ET.SubElement(root, f"{{{_PLS_NAMESPACE}}}lexeme")
            ET.SubElement(lexeme, f"{{{_PLS_NAMESPACE}}}grapheme").text = grapheme
            phoneme = ET.SubElement(
                lexeme,
                f"{{{_PLS_NAMESPACE}}}phoneme",
                {"alphabet": "ipa"},
            )
            phoneme.text = entry.ipa
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
