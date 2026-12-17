import pytest

from app.services.prompts import PHONE_GREETING
from app.services.utterance_filter import detect_language_choice


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("français", "fr"),
        ("En français s'il vous plaît", "fr"),
        ("francais", "fr"),
        ("tounsi", "tn"),
        ("بالتونسي", "tn"),
        ("derja", "tn"),
        ("tunisien", "tn"),
        ("français ou tunisien", None),
        ("je veux faire une réclamation", None),
        ("", None),
    ],
)
def test_detect_language_choice(text, expected):
    assert detect_language_choice(text) == expected


def test_phone_greeting_is_personal_and_asks_language():
    text = PHONE_GREETING.display_text.lower()
    assert "oumayma" in text
    assert "virtuel" not in text
    assert "français" in text and "tounsi" in text