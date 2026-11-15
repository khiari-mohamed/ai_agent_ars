from __future__ import annotations

from scripts.tts_acronyms import (
    CASES,
    AuditionResult,
    _fine_tuned_models,
    _render_html,
    _render_report,
)


def test_fine_tuned_models_extracts_each_supported_metadata_shape() -> None:
    assert _fine_tuned_models(
        {"state": {"eleven_v4_turbo": "fine_tuned", "other": "training"}}
    ) == (["eleven_v4_turbo"], "model states listed in fine_tuning.state")
    assert _fine_tuned_models(
        {"models": [{"model_id": "model_a", "state": "fine_tuned"}]}
    ) == (["model_a"], "model states listed in fine_tuning.models")
    assert _fine_tuned_models({"state": "fine_tuned"})[0] == []


def _success_results() -> list[AuditionResult]:
    results: list[AuditionResult] = []
    for case_index, (case_label, template, variants) in enumerate(CASES, start=1):
        for variant_index, variant in enumerate(variants, start=1):
            results.append(
                AuditionResult(
                    case_label=case_label,
                    variant=variant,
                    sentence=template.replace("{X}", variant),
                    status="OK",
                    audio_file=f"c{case_index:02d}_v{variant_index:02d}.mp3",
                )
            )
    return results


def test_audition_html_has_context_and_audio_for_every_variant() -> None:
    results = _success_results()

    page = _render_html(results, "eleven_v4_turbo")

    assert "Acronym pronunciation audition" in page
    assert "أهلا بيك في آرس." in page
    assert "Bonjour, bienvenue à ARS Tunisie." in page
    assert page.count("<audio controls") == sum(len(case[2]) for case in CASES)
    assert "eleven_v4_turbo" in page


def test_report_records_request_results_and_listener_feedback_fields() -> None:
    results = _success_results()
    report = _render_report(
        results,
        model="eleven_v4_turbo",
        output_format="mp3_44100_128",
        models=["eleven_v4_turbo", "eleven_multilingual_v2"],
        models_source="model states listed in fine_tuning.state",
    )

    assert "Fine-tuned models found: eleven_v4_turbo, eleven_multilingual_v2" in report
    assert "ARS / Tunisian Arabic" in report
    assert "Text sent: أهلا بيك في آرس. أنا المساعدة الافتراضية متاع آرس." in report
    assert "ARS in Tunisian Arabic — preferred spelling:" in report
    assert "Words that sounded wrong and what was heard:" in report
