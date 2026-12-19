from __future__ import annotations

from app.services.agent_tools import is_affirmative_confirmation
from app.services.utterance_filter import matches_human_request

HUMAN_FR = (
    "je veux parler a un conseiller",
    "je voudrais parler a une personne",
    "passez-moi un agent",
)
HUMAN_TN = (
    "nheb nkalem wahed men l agents",
    "nheb ntelephoni l direction",
    "bech nkalem wahed",
)
HUMAN_AR = (
    "ممكن نحكي مع شخص",
    "نحب نتكلم مع انسان",
)
NO_HUMAN = (
    "le conseiller de ma banque m'a dit merci",
    "agent IA",
    "mon remboursement",
)


def test_tunisian_human_request_regression_300() -> None:
    cases: list[tuple[str, bool]] = []
    for i in range(100):
        cases.append((f"{HUMAN_FR[i % len(HUMAN_FR)]} {i}", True))
        cases.append((f"{HUMAN_TN[i % len(HUMAN_TN)]} {i}", True))
        cases.append((f"{HUMAN_AR[i % len(HUMAN_AR)]}", True))
    for i in range(100):
        cases.append((f"{NO_HUMAN[i % len(NO_HUMAN)]}", False))
    for text, expected in cases:
        assert matches_human_request(text) is expected, text


def test_confirmation_regression_300() -> None:
    confirmations = ("oui", "c'est bon", "bien sûr", "validé", "tout est bon")
    corrections = ("corrigez le nom", "sur le CIN manque un chiffre", "ajoutez un fichier")
    cases: list[tuple[str, bool]] = []
    for i in range(100):
        cases.append((f"{confirmations[i % len(confirmations)]}", True))
        cases.append((f"{corrections[i % len(corrections)]}", False))
        cases.append(("oui j'ai 2 enfants", False))
    assert len(cases) >= 300
    for text, expected in cases:
        assert is_affirmative_confirmation(text) is expected, text
