import pytest

from app.services.darija_script import (
    has_arabic,
    mixed_script_words,
    parse_darija_script,
    prompt_rule,
    to_arabizi,
    violates,
)


def test_detects_mixed_word_from_the_demo() -> None:
    assert mixed_script_words("Kifeh nنجم na3awnek lyoum?") == ["nنجم"]


def test_arabizi_mode_rejects_arabic_script() -> None:
    assert not violates("Aslema, kifech nejjem na3awnek", "arabizi")
    assert violates("مرحبا بيك", "arabizi")


def test_arabic_mode_allows_short_acronyms_but_rejects_latin_sentences() -> None:
    assert not violates("أهلا بيك في ARS، عطيني رقم CIN متاعك", "arabic")
    assert violates("Aslema bik fi ARS kifech najem na3awnek", "arabic")


def test_to_arabizi_transliterates_arabic_and_arabic_indic_digits() -> None:
    output = to_arabizi("نجم ARS ٣ ﻻ")
    assert not has_arabic(output)
    assert "ARS" in output
    assert output.endswith("3 ?")


def test_prompt_rule_matches_selected_script() -> None:
    assert "arabizi" in prompt_rule("arabizi")
    assert "alphabet arabe" in prompt_rule("arabic")


def test_unknown_persisted_script_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown Darija script"):
        parse_darija_script("unknown")
