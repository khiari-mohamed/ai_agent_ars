import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.services.pronunciation_lexicon import normalize_tts_pronunciation
from app.services.tts_service import TTSService, split_for_tts


def _settings_without_env(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        APP_SECRET_KEY="test-secret",
        DATABASE_URL="postgresql+asyncpg://user:pass@localhost/db",
        JWT_SECRET_KEY="test-jwt",
        **overrides,
    )


def test_v4_payload_omits_zero_style(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TTS_STYLE", 0.0)
    monkeypatch.setattr(settings, "ELEVENLABS_STABILITY", 0.5)
    monkeypatch.setattr(settings, "ELEVENLABS_SIMILARITY", 1.0)

    payload = TTSService()._payload("Bonjour")

    assert payload["model_id"] == "eleven_v4_turbo"
    assert payload["voice_settings"] == {
        "stability": 0.5,
        "similarity_boost": 1.0,
        "use_speaker_boost": settings.TTS_USE_SPEAKER_BOOST,
    }


def test_elevenlabs_settings_accept_legacy_names_as_bounded_floats() -> None:
    configured = _settings_without_env(
        TTS_STABILITY="0.4",
        TTS_SIMILARITY_BOOST="0.7",
    )

    assert configured.ELEVENLABS_STABILITY == 0.4
    assert isinstance(configured.ELEVENLABS_STABILITY, float)
    assert configured.ELEVENLABS_SIMILARITY == 0.7
    assert isinstance(configured.ELEVENLABS_SIMILARITY, float)

    with pytest.raises(ValidationError):
        _settings_without_env(ELEVENLABS_STABILITY=1.01)
    with pytest.raises(ValidationError):
        _settings_without_env(ELEVENLABS_SIMILARITY=-0.01)


def test_pronunciation_dictionary_id_and_version_must_be_paired() -> None:
    with pytest.raises(ValidationError):
        _settings_without_env(ELEVENLABS_PRONUNCIATION_DICT_ID="dict-id")
    with pytest.raises(ValidationError):
        _settings_without_env(ELEVENLABS_PRONUNCIATION_DICT_VERSION="version-id")


def test_tts_payload_includes_style_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TTS_STYLE", 0.2)

    payload = TTSService()._payload("Bonjour")

    assert payload["voice_settings"]["style"] == 0.2


def test_tts_payload_includes_context_only_when_stitching_is_enabled(monkeypatch) -> None:
    service = TTSService()
    monkeypatch.setattr(settings, "TTS_CONTEXT_STITCHING", False)

    without_context = service._payload("Current", previous_text="Previous", next_text="Next")

    assert "previous_text" not in without_context
    assert "next_text" not in without_context

    monkeypatch.setattr(settings, "TTS_CONTEXT_STITCHING", True)
    with_context = service._payload("Current", previous_text="Previous", next_text="Next")

    assert with_context["previous_text"] == "Previous"
    assert with_context["next_text"] == "Next"
    assert "previous_text" not in service._payload("Current", next_text="Next")


def test_tts_payload_includes_pinned_pronunciation_dictionary(monkeypatch) -> None:
    service = TTSService()
    monkeypatch.setattr(settings, "ELEVENLABS_PRONUNCIATION_DICT_ID", "")
    monkeypatch.setattr(settings, "ELEVENLABS_PRONUNCIATION_DICT_VERSION", "")

    assert "pronunciation_dictionary_locators" not in service._payload("Bonjour")

    monkeypatch.setattr(settings, "ELEVENLABS_PRONUNCIATION_DICT_ID", "dict-id")
    monkeypatch.setattr(settings, "ELEVENLABS_PRONUNCIATION_DICT_VERSION", "version-id")
    payload = service._payload("Bonjour")

    assert payload["pronunciation_dictionary_locators"] == [
        {
            "pronunciation_dictionary_id": "dict-id",
            "version_id": "version-id",
        }
    ]


def test_context_stitching_changes_cache_key_when_enabled(monkeypatch) -> None:
    service = TTSService()
    monkeypatch.setattr(settings, "TTS_CONTEXT_STITCHING", True)

    assert service._cache_key("Current", previous_text="Previous") != service._cache_key(
        "Current", previous_text="Different"
    )


def test_tts_cache_key_includes_output_format(monkeypatch) -> None:
    service = TTSService()
    monkeypatch.setattr(settings, "ELEVENLABS_VOICE_ID", "voice")

    assert service._cache_key("Current", output_format="pcm_16000") != service._cache_key(
        "Current", output_format="mp3_44100_128"
    )


def test_synthesize_can_override_output_format(monkeypatch) -> None:
    import asyncio

    service = TTSService()
    monkeypatch.setattr(settings, "ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setattr(settings, "ELEVENLABS_VOICE_ID", "voice")
    requested: dict[str, object] = {}

    class Client:
        async def post(self, url, *, params, json):
            requested.update(params)

            class Response:
                status_code = 200
                content = b"\x00\x00"

            return Response()

    monkeypatch.setattr(service, "_http", lambda: Client())

    audio = asyncio.run(service.synthesize("Bonjour", output_format="pcm_16000"))

    assert audio == b"\x00\x00"
    assert requested == {"output_format": "pcm_16000"}


def test_split_for_tts_packs_later_sentences_but_keeps_first_alone() -> None:
    text = (
        "First sentence is long enough. "
        "Second sentence is long enough. "
        "Third sentence is long enough. "
        "Fourth sentence is long enough."
    )
    original = split_for_tts(text)

    packed = split_for_tts(text, pack_chars=63)

    assert packed == [original[0], f"{original[1]} {original[2]}", original[3]]
    assert packed[0] == original[0]
    assert all(len(chunk) <= 63 for chunk in packed[1:2])


def test_split_for_tts_zero_packing_preserves_existing_chunks() -> None:
    text = (
        "First sentence is long enough. "
        "Second sentence is long enough. "
        "Third sentence is long enough."
    )

    assert split_for_tts(text, pack_chars=0) == split_for_tts(text)


def test_tunisian_tts_pronounces_cnam_and_its_generated_soundalike() -> None:
    assert (
        normalize_tts_pronunciation(
            "إكرام تخلص الرومبورسمون.",
            display_text="CNAM تخلص الرومبورسمون.",
            language="tn",
        )
        == "الكنام تخلص الرومبورسمون."
    )


def test_tunisian_tts_expands_all_selected_acronym_spellings() -> None:
    source = "ARS، A R S، A.R.S.، آرس، CIN، و CNAM"

    spoken = normalize_tts_pronunciation(
        source,
        display_text=source,
        language="tn",
    )

    assert spoken == ("آ إر إس، آ إر إس، آ إر إس.، آ إر إس، بطاقة التعريف، " "و الكنام")


def test_tunisian_cin_expansion_removes_arabic_article() -> None:
    assert (
        normalize_tts_pronunciation(
            "رقم ال CIN متاعك",
            display_text="رقم ال CIN متاعك",
            language="tn",
        )
        == "رقم بطاقة التعريف متاعك"
    )
    assert (
        normalize_tts_pronunciation(
            "رقم الـCIN متاعك",
            display_text="رقم الـCIN متاعك",
            language="tn",
        )
        == "رقم بطاقة التعريف متاعك"
    )


def test_pronunciation_lexicon_does_not_change_french_names() -> None:
    assert (
        normalize_tts_pronunciation(
            "Ikram a appelé le CNAM.",
            display_text="Ikram a appelé le CNAM.",
            language="fr",
        )
        == "Ikram a appelé le CNAM."
    )


def test_tunisian_pronunciation_lexicon_accepts_dotted_acronym() -> None:
    assert (
        normalize_tts_pronunciation("C.N.A.M.", display_text="C.N.A.M.", language="tn") == "الكنام."
    )


def test_french_tts_keeps_ars_and_collapses_spelled_out_variants() -> None:
    assert (
        normalize_tts_pronunciation(
            "Bienvenue à ARS Tunisie.",
            display_text="Bienvenue à ARS Tunisie.",
            language="fr",
        )
        == "Bienvenue à ARS Tunisie."
    )
    assert (
        normalize_tts_pronunciation(
            "A R S et A.R.S.",
            display_text="A R S et A.R.S.",
            language="fr",
        )
        == "ARS et ARS."
    )


def test_tunisian_pronunciation_lexicon_is_idempotent() -> None:
    once = normalize_tts_pronunciation(
        "ARS, A R S, CIN, CNAM",
        display_text="ARS, A R S, CIN, CNAM",
        language="tn",
    )

    assert (
        normalize_tts_pronunciation(
            once,
            display_text="ARS, A R S, CIN, CNAM",
            language="tn",
        )
        == once
    )


@pytest.mark.parametrize("spelling", ["آرس", "أرس", "ارس", "إرس", "آر إس", "آر اس"])
def test_tunisian_ars_arabic_spellings_are_normalized_and_idempotent(
    spelling: str,
) -> None:
    source = f"أهلا بيك في {spelling} تونس."

    once = normalize_tts_pronunciation(source, display_text=source, language="tn")
    twice = normalize_tts_pronunciation(once, display_text=source, language="tn")

    assert once == "أهلا بيك في آ إر إس تونس."
    assert twice == once


def test_french_tts_keeps_arabic_ars_spellings_unchanged() -> None:
    source = "Bienvenue à ARS Tunisie."

    assert normalize_tts_pronunciation(source, display_text=source, language="fr") == source
