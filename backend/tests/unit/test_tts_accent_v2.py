from scripts.tts_accent_v2 import (
    PLAIN,
    VOCALIZED,
    VOCALIZED_APPROVED,
    AccentResult,
    _render_html,
    _render_report,
    _render_review_html,
    _render_review_report,
    _select_models,
)


def _results(models: list[str]) -> list[AccentResult]:
    return [
        AccentResult(
            line_id=line_id,
            form=form,
            text=text,
            model=model,
            status="OK",
            audio_file=f"{line_id}_{form}_{model}.mp3",
        )
        for line_id, plain_text in PLAIN.items()
        for form, text in (("plain", plain_text), ("vocalized", VOCALIZED[line_id]))
        for model in models
    ]


def test_model_selection_prefers_configured_model_and_limits_results() -> None:
    states = {
        "eleven_v2": "fine_tuned",
        "eleven_v4_turbo": "fine_tuned",
        "eleven_v3": "fine_tuned",
        "eleven_flash_v2_5": "fine_tuned",
        "eleven_turbo_v2_5": "fine_tuned",
        "eleven_unsupported": "not_fine_tuned",
    }

    assert _select_models(states, "eleven_v4_turbo") == [
        "eleven_v4_turbo",
        "eleven_flash_v2_5",
        "eleven_turbo_v2_5",
        "eleven_v2",
    ]


def test_model_selection_falls_back_to_configured_model() -> None:
    assert _select_models({"eleven_v2": "training"}, "eleven_v4_turbo") == [
        "eleven_v4_turbo"
    ]


def test_accent_v2_html_shows_both_text_forms_and_audio() -> None:
    page = _render_html(_results(["eleven_v4_turbo"]), ["eleven_v4_turbo"])

    assert "plain" in page
    assert "vocalized" in page
    assert "native Tunisian speaker" in page
    assert "L1b" in page
    assert page.count("<audio controls") == 6


def test_native_reviewed_lines_match_the_confirmed_wording() -> None:
    assert VOCALIZED_APPROVED is True
    assert PLAIN["L2"].endswith("أعطيني من فضلك إسمك الكامل.")
    assert VOCALIZED["L2"].endswith(
        "أعْطِينِي مِن فَضْلِك إِسْمِك الكامِل."
    )
    assert PLAIN["L1b"] == PLAIN["L1"]
    assert VOCALIZED["L1b"] == (
        "أَهْلا بِيك في آ إِر إِس. أَنا المُساعِدة الافْتِراضِيّة مْتاع "
        "آ إِر إِس، كِيفاش نِجَّم نْعاوْنِك؟"
    )


def test_accent_v2_report_records_listener_feedback_fields() -> None:
    report = _render_report(
        _results(["eleven_v4_turbo"]),
        ["eleven_v4_turbo"],
        "mp3_44100_128",
    )

    assert "Did vocalization prevent words from changing?" in report
    assert "Best model for Tunisian accent:" in report
    assert "does not by itself prove" in report


def test_review_page_and_report_exist_before_any_audio_is_generated() -> None:
    page = _render_review_html()
    report = _render_review_report()

    assert "No audio has been generated" in page
    assert "Vocalized draft to review" in page
    assert "Corrected vocalized line:" in report
    assert "No ElevenLabs requests have been made" in report
