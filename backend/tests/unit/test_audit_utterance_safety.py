from __future__ import annotations

from app.services.agent_tools import is_affirmative_confirmation
from app.services.utterance_filter import matches_human_request


def test_human_request_allowlist_rejects_company_role_mentions() -> None:
    assert not matches_human_request("le responsable de ma société a déposé le dossier")
    assert not matches_human_request("ma 3andi hata conseiller, bech nkhallesh bs")


def test_human_request_allowlist_accepts_explicit_requests() -> None:
    assert matches_human_request("je veux parler à un conseiller")
    assert matches_human_request("nheb nkalem wahed men l agents")
    assert matches_human_request("ممكن نحكي مع شخص")


def test_confirmation_accepts_common_valid_forms() -> None:
    assert is_affirmative_confirmation("c'est bon")
    assert is_affirmative_confirmation("bien sûr")
    assert is_affirmative_confirmation("yes")
    assert is_affirmative_confirmation("validé")
    assert is_affirmative_confirmation("tout est bon")
    assert is_affirmative_confirmation("aywa")
    assert is_affirmative_confirmation("ey ma fama hata ghalta")


def test_confirmation_rejects_numbered_or_negative_answers() -> None:
    assert not is_affirmative_confirmation("oui j'ai 2 enfants")
    assert not is_affirmative_confirmation("non, ce n'est pas correct")
