from app.core.privacy import redact_pii
from app.services.agent_tools import is_affirmative_confirmation
from app.services.utterance_filter import matches_human_request


def test_natural_human_requests_are_detected() -> None:
    phrases = [
        "je veux un conseiller",
        "un humain svp",
        "passez-moi un agent",
        "je voudrais parler à quelqu'un",
        "parlez-moi à une vraie personne",
        "get me a human",
        "speak to a person",
        "nheb ntelephoni l direction",
        "bech nkalem wahed men l agents",
        "نحب نحكي مع انسان",
    ]
    for phrase in phrases:
        assert matches_human_request(phrase), phrase


def test_consultant_mention_without_request_is_not_escalation() -> None:
    assert not matches_human_request("le conseiller de ma banque m'a dit merci")


def test_confirmation_single_tokens_are_not_accepted() -> None:
    for phrase in (
        "corrigez le nom sur la fiche",
        "sur le cin il manque un chiffre",
        "ajoutez un fichier sur la demande",
    ):
        assert not is_affirmative_confirmation(phrase)


def test_confirmation_whole_phrases_are_accepted() -> None:
    assert is_affirmative_confirmation("c'est bon")
    assert is_affirmative_confirmation("bien sûr")
    assert is_affirmative_confirmation("tout est bon")


def test_redaction_does_not_mangle_ordinary_words() -> None:
    assert redact_pii("absence") == "absence"
    assert redact_pii("observation") == "observation"
    assert redact_pii("abstention") == "abstention"
    assert redact_pii("obstacle") == "obstacle"
    assert redact_pii("98 123 456") == "[TELEPHONE_REDACTE]"
