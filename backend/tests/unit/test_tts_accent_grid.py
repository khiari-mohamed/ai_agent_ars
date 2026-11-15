from __future__ import annotations

from scripts.tts_accent_grid import (
    LINES,
    SETTING_GRID,
    GridResult,
    _render_html,
    _render_report,
)


def _grid_results() -> list[GridResult]:
    return [
        GridResult(
            line_id=line_id,
            form=form,
            text=text,
            setting=setting,
            status="OK",
            audio_file=f"{line_id}_{form}_{setting}.mp3",
        )
        for line_id, forms in LINES.items()
        for form, text in forms.items()
        for setting in SETTING_GRID
    ]


def test_accent_grid_page_compares_both_text_forms_across_settings() -> None:
    page = _render_html(_grid_results(), "eleven_v4_turbo")

    assert "same two lines in Arabic script and Arabizi" in page
    assert "Similarity 0.85" in page
    assert "Similarity 0.95" in page
    assert "Similarity 1.00" in page
    assert "Ahla bik fi ARS." in page
    assert "أهلا بيك في آ إر إس." in page
    assert page.count("<audio controls") == 12


def test_accent_grid_report_contains_listener_feedback_fields() -> None:
    report = _render_report(_grid_results(), "eleven_v4_turbo", "mp3_44100_128")

    assert "12 succeeded, 0 failed" in report
    assert "L1 / arabizi" in report
    assert "Best line / text form / setting:" in report
    assert "Sounds or words that drift" in report
