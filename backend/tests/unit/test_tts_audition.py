from __future__ import annotations

from scripts.tts_audition import (
    LINES,
    SETTING_VARIANTS,
    _audio_extension,
    _render_html,
    _safe_model_name,
    fine_tuned_model_ids,
)


def test_fine_tuned_model_map_prioritizes_configured_model_and_limits_count() -> None:
    fine_tuning = {
        "state": {
            "eleven_v4_turbo": "fine_tuned",
            "eleven_multilingual_v2": "fine_tuned",
            "model_three": "fine_tuned",
            "model_four": "fine_tuned",
            "model_five": "fine_tuned",
            "unfinished": "not_fine_tuned",
        }
    }

    assert fine_tuned_model_ids(fine_tuning, "eleven_multilingual_v2") == [
        "eleven_multilingual_v2",
        "eleven_v4_turbo",
        "model_three",
        "model_four",
    ]


def test_fine_tuned_model_list_and_legacy_metadata_fall_back_safely() -> None:
    fine_tuning = {
        "models": [
            {"model_id": "model_one", "state": "fine_tuned"},
            {"model_id": "model_two", "state": "training"},
        ]
    }

    assert fine_tuned_model_ids(fine_tuning, "configured") == ["model_one"]
    assert fine_tuned_model_ids({"state": "fine_tuned"}, "configured") == ["configured"]


def test_output_filename_and_extension_are_filesystem_safe() -> None:
    assert _safe_model_name("publisher/model:version") == "publisher_model_version"
    assert _audio_extension("mp3_44100_128") == "mp3"
    assert _audio_extension("pcm_24000") == "pcm"
    assert _audio_extension("ulaw_8000") == "ulaw"


def test_audition_page_groups_settings_by_line_and_model() -> None:
    audio_a = '<audio controls aria-label="sample"></audio>'
    audio_b = '<audio controls aria-label="sample variant"></audio>'
    cells = {
        (line_index, "eleven_v4_turbo", setting_name): (
            audio_a if setting_name == "stab50_sim85" else audio_b
        )
        for line_index in range(len(LINES))
        for setting_name in SETTING_VARIANTS
    }

    page = _render_html(["eleven_v4_turbo"], cells)

    assert "the exact same Arabic-script line" in page
    assert "Stability 0.50 / Similarity 0.85" in page
    assert "Stability 0.30 / Similarity 0.90" in page
    assert "<th scope=\"row\">eleven_v4_turbo</th>" in page
    assert page.count("<section class=\"sample\">") == 5
    assert audio_a in page and audio_b in page
