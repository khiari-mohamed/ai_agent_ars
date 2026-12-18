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
    r"\b(parler|parle|puis.je.parler|vouloir.parler|contacter|joindre)\b"
    r".{0,25}\b(un.conseiller|une.conseillere|un.humain|une.personne|un.agent|superviseur)\b"
    r"|\b(conseiller|conseillere|superviseur|operateur|operatrice|standardiste)\b"
    r".{0,25}\b(merci|s.il.vous.plait|svp|maintenant)\b"
    r"|\\b(nheb|n7eb|nhebb|bech|bch)\\b.{0,25}"
    r"\\b(nahki|nehki|nkalem|nkallem|n7ki|nekalem|ntelephoni)\\b.{0,25}"
    r"\\b(wahed|wahad|personne|conseiller|agent|m3a|ma3a|direction)\\b"
    r"|\\b(nheb|n7eb|nhebb)\\b.{0,15}\\b(nkalem|nkallem|nahki|nehki)\\b"
    r".{0,15}\\b(wahed|wahad)\\b"
    r"|\\b(get.me.a.human|human.agent|speak.to.a.person|talk.to.a.person|agent.now)\\b"
    r"|ممكن.{0,20}(نحكي|نكلم).{0,20}(شخص|مسوول|مسول|موظف|مستشار)"
    r"|نحب.{0,20}(نتكلم|نكلم).{0,20}(مسوول|مسول|موظف|مستشار|شخص)"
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


def matches_human_request(text: str) -> bool:
    """Explicit request for a human. Phrase-level on purpose: a bare 'agent' or
    'personne' must NOT trigger it ('personne ne m'a répondu', 'agent IA')."""
    normalized = normalize_for_search(text)
    if _HUMAN_REQUEST.search(normalized) is not None:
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
