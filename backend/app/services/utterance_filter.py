from __future__ import annotations

import re
from enum import Enum
from typing import Literal

from app.services.text_normalization import normalize_for_search


class UtteranceKind(str, Enum):
    CONTENT = "CONTENT"  # a real question/complaint → retrieve from the KB
    SOCIAL = "SOCIAL"    # greeting / thanks / goodbye / yes-no → no retrieval
    UNCLEAR = "UNCLEAR"  # empty / noise / ASR junk → no retrieval, ask to rephrase


# Normalised forms (see normalize_for_search): no accents, Arabic hamza/diacritics stripped.
_SOCIAL = {
    # FR
    "bonjour", "bonsoir", "salut", "coucou", "hello", "allo", "alo", "cc", "merci",
    "mercii", "beaucoup", "au", "revoir", "bye", "bonne", "journee", "soiree", "oui",
    "non", "ok", "okay", "d", "accord", "ca", "va", "bien", "tres", "super", "parfait",
    "a", "bientot", "pas", "de", "quoi",
    # Darija (arabizi)
    "salam", "salem", "aslema", "aslama", "asslema", "3aslema", "3asslema", "ahla",
    "ahlan", "marhba", "mar7ba", "labes", "lebes", "bik", "chokran", "shokran", "barcha",
    "ya3tik", "yaatik", "essa7a", "essaha", "3aychek", "aychek", "besslema", "bslema",
    "behi", "we", "wé", "eh", "e", "la", "le", "el", "yaaychek",
    # Darija (arabic script)
    "سلام", "عسلامة", "اهلا", "مرحبا", "لاباس", "شكرا", "بارشا", "يعطيك", "الصحة",
    "عيشك", "بسلامة", "باهي", "اي", "ايه", "لا",
}
_NOISE = {"test", "nul", "hein", "euh", "heu", "hmm", "hm", "ah", "oh", "aaa", "blabla", "mmm"}

_HUMAN_REQUEST = re.compile(
    r"\b(?:je\s+)?(?:veux|voudrais|besoin\s+d(?:'|e\s)?(?:un|une)?\s*)"
    r"(?:parler\s+(?:a|avec|de)\s*)?"
    r"(?:conseiller|agent|humain|personne|superviseur)\b",
    re.IGNORECASE,
)


def classify_utterance(text: str) -> UtteranceKind:
    tokens = normalize_for_search(text).split()
    if not tokens or sum(len(t) for t in tokens) < 3:
        return UtteranceKind.UNCLEAR
    if all(t in _NOISE for t in tokens):
        return UtteranceKind.UNCLEAR
    if all(t in _SOCIAL for t in tokens):
        return UtteranceKind.SOCIAL
    return UtteranceKind.CONTENT


def detect_urgency(text: str) -> bool:
    """Detect unmistakable urgent or sensitive escalation language."""
    normalized = normalize_for_search(text)
    urgent = (
        r"\b(?:urgence\s+medicale|urgent|danger\s+immediat|douleur\s+forte|immédiat)\b"
        r"|\b(?:sos|en\s+danger|mettre\s+ma\s+sante\s+en\s+danger)\b"
    )
    return re.search(urgent, normalized, re.IGNORECASE) is not None


def matches_human_request(text: str) -> bool:
    """Explicit request for a human. Phrase-level on purpose: a bare 'agent' or
    'personne' must NOT trigger it ('personne ne m'a répondu', 'agent IA')."""
    normalized = normalize_for_search(text)
    if re.search(
        r"\b(?:personne|charge)\s+(?:a|à)\s+charge\b",
        normalized,
    ):
        return False
    if re.search(
        r"\b(?:le|la|mon|ma)\s+(?:conseiller|agent|responsable)\b.{0,30}"
        r"\b(?:a\s+dit|m(?:'|e)?\s+a\s+dit|de\s+ma\s+banque|de\s+la\s+banque)\b",
        normalized,
    ):
        return False
    if _HUMAN_REQUEST.search(normalized) is not None:
        return True
    explicit_patterns = (
        r"\b(?:transfer(?:e|ez|er)|transferez|transferer)[- ]?moi\s+(?:a|à)\s+(?:un\s+)?(?:agent|conseiller)\b",
        r"\bj(?:'|e)?\s*(?:ai\s+)?besoin\s+d(?:'|u|un)\s+(?:un\s+)?conseiller\b",
        r"\bj\s+ai\s+besoin\s+d\s+un\s+conseiller\b",
        r"\bj\s+ai\s+besoin\s+d\s+conseiller\b",
        r"\bmettez[- ]moi\s+en\s+relation\s+avec\s+(?:un\s+)?conseiller\b",
        r"\bje\s+veux\s+parler\s+(?:au|avec\s+le)\s+responsable\b",
        r"\btransf(?:e|é)rez[- ]moi\s+(?:a|à)\s+(?:un\s+)?(?:agent|conseiller|responsable)\b",
        r"\bj(?:'|e)?\s*(?:ai\s+)?besoin\s+d(?:'|u|un)\s+(?:un\s+)?conseiller\b",
        r"\bmettez[- ]moi\s+en\s+relation\s+avec\s+(?:un\s+)?conseiller\b",
        r"\bje\s+veux\s+parler\s+(?:au|avec\s+le)\s+responsable\b",
        r"\bnheb\s+conseiller\b",
        r"\bnheb\s+nkalem\s+wa7ed\s+men\s+ال\s+agents\b",
        r"\bje\s+veux\s+(?:un\s+|une\s+)?(?:conseiller|agent|humain|personne)\b",
        r"\bun\s+humain\s+svp\b",
        r"\bpassez[- ]moi\s+(?:un\s+)?(?:agent|conseiller|responsable)\b",
        r"\bje\s+voudrais\s+parler\s+(?:a|avec)\s+(?:quelqu'un|une\s+personne)\b",
        r"\bje\s+voudrais\s+parler\s+(?:a|avec)\s+quelqu(?:'|-)?un\b",
        r"\bparlez[- ]moi\s+(?:a|avec)\s+(?:une\s+)?(?:vraie\s+)?personne\b",
        r"\bget\s+me\s+(?:a\s+)?human\b",
        r"\b(?:speak|talk)\s+to\s+(?:a\s+)?person\b",
        r"\bnheb\s+ntelephoni\s+l\s+direction\b",
        r"\bbech\s+nkalem\s+wahed\s+men\s+l\s+agents\b",
        r"\bbech\s+nkalem\s+wahed\b",
        r"(?:نحب|نريد).{0,20}(نحكي|نكلم).{0,20}(انسان|شخص|مسوول|موظف)",
        r"(?:نحب|نريد).{0,20}نتكلم.{0,20}(انسان|شخص|مسوول|موظف)",
        r"ممكن.{0,20}(نحكي|نكلم).{0,20}شخص",
    )
    if any(
        re.search(pattern, normalized) is not None
        or re.search(pattern, text) is not None
        for pattern in explicit_patterns
    ):
        return True
    if (
        re.search(
        r"\b(?:je\s+(?:veux|voudrais)|j(?:'|e)?\s*voudrais)\s+"
        r"(?:parler|contacter|joindre)\b.{0,30}"
        r"\b(?:conseiller|humain|personne|quelqu(?:'|-)?\s*un|agent)\b",
        normalized,
        )
        is not None
        or re.search(
            r"je\s+voudrais\s+parler.{0,30}(quelqu'un|une\s+personne|personne|agent|conseiller)",
            text,
            re.IGNORECASE,
        )
        is not None
    ):
        return True
    darija_subject = re.search(
        r"\b(nheb|n7eb|nhebb)\b.{0,20}"
        r"\b(nkalem|nkallem|nahki|nehki)\b.{0,20}"
        r"\b(wahed|wahad|personne|conseiller|agent|direction)\b",
        normalized,
    )
    if darija_subject:
        return True
    if bool(
        re.search(
            r"\b(parler|contacter|joindre)\b.{0,20}"
            r"\b(conseiller|agent|personne|humain)\b",
            normalized,
        )
    ):
        return True
    if re.search(
        r"\b(passez|passer|mettez|mettre)\b.{0,15}"
        r"\b(responsable|conseiller)\b",
        normalized,
    ):
        return True
    return bool(re.search(r"(نحب|نريد).{0,12}(مسؤول|مسوول|موظف|مستشار|شخص)", text))


_CHOICE_FR = re.compile(
    r"\b(francais|fransi|franci|frensi|fransais|french)\b|فرنس|فرانس"
)
_CHOICE_TN = re.compile(
    r"\b(tounsi|tounsy|tounsia|tunsi|tonsi|tunisien|tunisienne|derja|darija|dardja|dirja|3arbi|arbi)\b"
    r"|تونسي|دارج|عربي"
)


def detect_language_choice(text: str) -> Literal["fr", "tn"] | None:
    """Caller's answer to 'français ou tounsi ?'. None when absent or ambiguous."""
    normalized = normalize_for_search(text)
    fr = _CHOICE_FR.search(normalized) is not None
    tn = _CHOICE_TN.search(normalized) is not None
    if fr == tn:
        return None
    return "fr" if fr else "tn"
