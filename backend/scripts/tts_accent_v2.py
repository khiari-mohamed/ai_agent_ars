"""Compare plain and native-reviewed vocalized Darija across fine-tuned models.

This script makes paid ElevenLabs API requests and writes local audio plus an
HTML/report pair. Keep VOCALIZED_APPROVED false until a native Tunisian speaker
has reviewed every vocalized line.
"""

from __future__ import annotations

import asyncio
import html
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import settings
from scripts.tts_audition import _audio_extension, _response_detail

PLAIN = {
    "L1": (
        "أهلا بيك في آ إر إس. أنا المساعدة الافتراضية متاع آ إر إس، "
        "كيفاش نجم نعاونك؟"
    ),
    "L1b": (
        "أهلا بيك في آ إر إس. أنا المساعدة الافتراضية متاع آ إر إس، "
        "كيفاش نجم نعاونك؟"
    ),
    "L2": (
        "باهي، نجم نسجّلك تعطيل في الرومبورسمون. "
        "أعطيني من فضلك إسمك الكامل."
    ),
}
VOCALIZED = {
    "L1": (
        "أَهْلا بِيك في آ إر إس. أَنا المُساعِدة الافْتِراضِيّة مْتاع آ إر إس، "
        "كِيفاش نِجَّم نْعاوْنِك؟"
    ),
    "L1b": (
        "أَهْلا بِيك في آ إِر إِس. أَنا المُساعِدة الافْتِراضِيّة مْتاع آ إِر إِس، "
        "كِيفاش نِجَّم نْعاوْنِك؟"
    ),
    "L2": (
        "باهِي، نِجَّم نْسَجِّلِّك تَعْطِيل في الرُّومْبُورْسْمُون. "
        "أعْطِينِي مِن فَضْلِك إِسْمِك الكامِل."
    ),
}
VOCALIZED_APPROVED = True
VOICE_SETTINGS = {"stability": 0.5, "similarity_boost": 1.0}
MAX_MODELS = 4
OUT = Path("tts_accent_v2_out")


@dataclass(frozen=True, slots=True)
class AccentResult:
    line_id: str
    form: str
    text: str
    model: str
    status: str
    audio_file: str | None = None
    detail: str = ""


def _select_models(
    states: object, configured_model: str, limit: int = MAX_MODELS
) -> list[str]:
    fine_tuned = (
        [model for model, state in states.items() if isinstance(model, str) and state == "fine_tuned"]
        if isinstance(states, dict)
        else []
    )
    fine_tuned = list(dict.fromkeys(fine_tuned))
    fine_tuned.sort(key=lambda model: (model != configured_model, model))
    return (fine_tuned or [configured_model])[:limit]


def _render_html(results: list[AccentResult], models: list[str]) -> str:
    result_map = {
        (result.line_id, result.form, result.model): result for result in results
    }
    headers = "".join(
        f"<th scope=\"col\">{html.escape(model)}</th>" for model in models
    )
    rows: list[str] = []
    for line_id, plain_text in PLAIN.items():
        for form, text in (("plain", plain_text), ("vocalized", VOCALIZED[line_id])):
            cells: list[str] = []
            for model in models:
                result = result_map[(line_id, form, model)]
                if result.audio_file:
                    player = (
                        '<audio controls preload="none" '
                        f'aria-label="{html.escape(line_id + " " + form + " " + model, quote=True)}" '
                        f'src="{html.escape(result.audio_file, quote=True)}"></audio>'
                    )
                else:
                    player = (
                        f"<small>{html.escape(result.status)}: "
                        f"{html.escape(result.detail)}</small>"
                    )
                cells.append(f"<td>{player}</td>")
            rows.append(
                f'<tr><th scope="row">{html.escape(line_id)} / {html.escape(form)}</th>'
                f'<td dir="rtl" lang="ar">{html.escape(text)}</td>'
                f'{"".join(cells)}</tr>'
            )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Darija TTS accent comparison</title><style>"
        "body{font-family:system-ui,sans-serif;max-width:1200px;margin:auto;padding:20px;color:#172033}"
        ".notice{background:#fff7ed;padding:12px 16px;border-radius:8px;line-height:1.5}"
        ".table-wrap{overflow-x:auto;margin-top:16px}"
        "table{border-collapse:collapse;width:100%;min-width:800px}"
        "td,th{border:1px solid #cbd5e1;padding:10px;text-align:left;vertical-align:middle}"
        "thead{background:#e2e8f0}audio{width:min(100%,240px)}small{color:#9f1239}"
        "</style></head><body><h1>Darija TTS accent comparison</h1>"
        '<div class="notice"><p>Compare plain Arabic with native-reviewed vocalized Arabic. '
        f"Voice settings: stability {VOICE_SETTINGS['stability']:.2f}, "
        f"similarity {VOICE_SETTINGS['similarity_boost']:.2f}.</p>"
        "<p>L1 and L2 vocalized text were reviewed by a native Tunisian speaker. "
        "L1b keeps L1's vowel marks and additionally marks the acronym letters to "
        "test whether ARS sounds like French letter names. Listen for accent and "
        "whether the spoken words match the displayed text.</p></div>"
        '<div class="table-wrap"><table><thead><tr><th>Line / text form</th>'
        f"<th>Exact text sent</th>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        '<p>Listener notes belong in <code>results.txt</code>.</p></body></html>'
    )


def _render_report(
    results: list[AccentResult], models: list[str], output_format: str
) -> str:
    succeeded = sum(result.status == "OK" for result in results)
    lines = [
        "ARS Tunisia Darija TTS accent comparison",
        f"Generated (UTC): {datetime.now(UTC).isoformat()}",
        f"Models: {', '.join(models)}",
        f"Output format: {output_format}",
        f"Voice settings: stability={VOICE_SETTINGS['stability']:.2f}, "
        f"similarity_boost={VOICE_SETTINGS['similarity_boost']:.2f}",
        f"Requests: {succeeded} succeeded, {len(results) - succeeded} failed",
        "L1 and L2 vocalized strings were reviewed by a native Tunisian speaker. "
        "L1b is an acronym pronunciation experiment.",
    ]
    for line_id, plain_text in PLAIN.items():
        for form, text in (("plain", plain_text), ("vocalized", VOCALIZED[line_id])):
            lines.extend(("", f"{line_id} / {form}", f"Exact text sent: {text}"))
            for model in models:
                result = next(
                    item
                    for item in results
                    if item.line_id == line_id
                    and item.form == form
                    and item.model == model
                )
                lines.append(
                    f"  {model}: {result.status}"
                    + (f" — {result.detail}" if result.detail else "")
                )
                lines.append(f"    Audio file: {result.audio_file or 'none'}")
            lines.append("  Listener notes (accent / words heard / expected words): ")
    lines.extend(
        (
            "",
            "LISTENER SUMMARY (fill in after listening)",
            "Best model for Tunisian accent: ",
            "Best model for naturalness: ",
            "Did vocalization prevent words from changing? Give examples: ",
            "Words or sounds that still sound Algerian / non-Tunisian: ",
            "Does the voice still sound like Oumaima? ",
            "Other comments: ",
            "",
            "Interpretation note: a spoken word differing from the input is evidence "
            "of an output mismatch, but does not by itself prove whether it came from "
            "text normalization, pronunciation, or listener perception.",
        )
    )
    return "\n".join(lines) + "\n"


def _render_review_html() -> str:
    rows = []
    for line_id, plain_text in PLAIN.items():
        vocalized_text = VOCALIZED[line_id]
        rows.append(
            f'<tr><th scope="row">{html.escape(line_id)}</th>'
            f'<td dir="rtl" lang="ar">{html.escape(plain_text)}</td>'
            f'<td dir="rtl" lang="ar">{html.escape(vocalized_text)}</td></tr>'
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Review Darija vocalization drafts</title><style>"
        "body{font-family:system-ui,sans-serif;max-width:1000px;margin:auto;padding:20px;color:#172033}"
        ".notice{background:#fff7ed;padding:12px 16px;border-radius:8px;line-height:1.5}"
        ".table-wrap{overflow-x:auto;margin-top:16px}"
        "table{border-collapse:collapse;width:100%;min-width:700px}"
        "td,th{border:1px solid #cbd5e1;padding:12px;text-align:left;vertical-align:top}"
        "thead{background:#e2e8f0}"
        "</style></head><body><h1>Review Darija vocalization drafts</h1>"
        '<div class="notice"><p><strong>No audio has been generated.</strong> '
        "This page is for a native Tunisian speaker to check the diacritics and "
        "spellings before the paid voice audition.</p>"
        "<p>Send corrected vocalized lines back to the assistant so it can update "
        "the script. Do not approve the current drafts unless they are correct.</p></div>"
        '<div class="table-wrap"><table><thead><tr><th>Line</th>'
        "<th>Plain Arabic input</th><th>Vocalized draft to review</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        '<p>Review notes can be entered in <code>results.txt</code>.</p>'
        "</body></html>"
    )


def _render_review_report() -> str:
    lines = [
        "ARS Tunisia Darija TTS accent comparison — review required",
        "No ElevenLabs requests have been made and no audio has been generated.",
        "Have a native Tunisian speaker review the vocalized drafts.",
        "Send corrected lines back to the assistant to update the script. "
        "The audition remains blocked until those strings are reviewed and approved.",
    ]
    for line_id, plain_text in PLAIN.items():
        lines.extend(
            (
                "",
                line_id,
                f"Plain Arabic: {plain_text}",
                f"Vocalized draft: {VOCALIZED[line_id]}",
                "Corrected vocalized line: ",
                "Native reviewer / notes: ",
            )
        )
    return "\n".join(lines) + "\n"


async def main() -> int:
    if not VOCALIZED_APPROVED:
        OUT.mkdir(exist_ok=True)
        review_html = OUT / "index.html"
        review_report = OUT / "results.txt"
        review_html.write_text(_render_review_html(), encoding="utf-8")
        review_report.write_text(_render_review_report(), encoding="utf-8")
        print(
            "REVIEW ONLY: no ElevenLabs requests made and no audio generated.\n"
            "Have a native Tunisian speaker correct the vocalized drafts, then send "
            "the corrected lines back to the assistant.\n"
            f"HTML -> {review_html.resolve()}\n"
            f"Report -> {review_report.resolve()}"
        )
        return 0

    key, voice = settings.ELEVENLABS_API_KEY, settings.ELEVENLABS_VOICE_ID
    if not key or not voice:
        print("FAIL: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is empty in .env")
        return 1

    base = settings.ELEVENLABS_BASE_URL.rstrip("/")
    headers = {"xi-api-key": key}
    output_format = settings.ELEVENLABS_OUTPUT_FORMAT
    extension = _audio_extension(output_format)
    OUT.mkdir(exist_ok=True)
    results: list[AccentResult] = []

    async with httpx.AsyncClient(timeout=90) as client:
        info = await client.get(
            f"{base}/v1/voices/{quote(voice, safe='')}", headers=headers
        )
        info.raise_for_status()
        states = (info.json().get("fine_tuning") or {}).get("state")
        models = _select_models(states, settings.ELEVENLABS_MODEL_ID)
        print("models:", ", ".join(models))

        for line_id, plain_text in PLAIN.items():
            for form, text in (
                ("plain", plain_text),
                ("vocalized", VOCALIZED[line_id]),
            ):
                for model in models:
                    try:
                        response = await client.post(
                            f"{base}/v1/text-to-speech/{quote(voice, safe='')}",
                            params={"output_format": output_format},
                            headers=headers,
                            json={
                                "text": text,
                                "model_id": model,
                                "voice_settings": VOICE_SETTINGS,
                            },
                        )
                    except httpx.HTTPError as exc:
                        result = AccentResult(
                            line_id,
                            form,
                            text,
                            model,
                            "REQUEST_FAILED",
                            detail=type(exc).__name__,
                        )
                    else:
                        if response.status_code == 200 and response.content:
                            safe_model = re.sub(r"[^A-Za-z0-9_.-]+", "_", model)
                            filename = (
                                f"{line_id}_{form}_{safe_model}.{extension}"
                            )
                            (OUT / filename).write_bytes(response.content)
                            result = AccentResult(
                                line_id,
                                form,
                                text,
                                model,
                                "OK",
                                audio_file=filename,
                            )
                        else:
                            status = (
                                f"HTTP_{response.status_code}"
                                if response.status_code != 200
                                else "EMPTY_AUDIO"
                            )
                            result = AccentResult(
                                line_id,
                                form,
                                text,
                                model,
                                status,
                                detail=_response_detail(response),
                            )
                    results.append(result)
                    print(f"{line_id} / {form} / {model}: {result.status}")

    (OUT / "index.html").write_text(
        _render_html(results, models), encoding="utf-8"
    )
    (OUT / "results.txt").write_text(
        _render_report(results, models, output_format),
        encoding="utf-8",
    )
    succeeded = sum(result.status == "OK" for result in results)
    print(
        f"OK {succeeded}, failed {len(results) - succeeded}\n"
        f"HTML -> {(OUT / 'index.html').resolve()}\n"
        f"Report -> {(OUT / 'results.txt').resolve()}"
    )
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
