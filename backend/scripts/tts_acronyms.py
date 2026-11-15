"""Compare TTS spellings for Tunisian and French acronym pronunciation.

The script sends the sample text to ElevenLabs using the configured voice. It
creates local audio and HTML playback files plus a text report for listener notes.
"""

from __future__ import annotations

import asyncio
import html
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import settings
from scripts.tts_audition import _audio_extension, _response_detail

AR_ARS = "أهلا بيك في {X}. أنا المساعدة الافتراضية متاع {X}."
FR_ARS = "Bonjour, bienvenue à {X} Tunisie."
AR_CIN = "عطيني رقم {X} متاعك، الثمنية أرقام."
AR_CNAM = "ملفك مازال عند {X}، نسجّل شكاية."

CASES = [
    ("ARS / Tunisian Arabic", AR_ARS, ["آرس", "ARS", "A R S", "A.R.S.", "آ إر إس", "آ، إر، إس"]),
    ("ARS / French", FR_ARS, ["ARS", "A.R.S.", "A R S", "A. R. S."]),
    ("CIN / Tunisian Arabic", AR_CIN, ["CIN", "C I N", "سي إي إن", "بطاقة التعريف"]),
    ("CNAM / Tunisian Arabic", AR_CNAM, ["الكنام", "CNAM", "C N A M", "سي إن آ إم"]),
]
VOICE_SETTINGS = {"stability": 0.4, "similarity_boost": 0.85}
OUT = Path("tts_acronyms_out")


@dataclass(frozen=True, slots=True)
class AuditionResult:
    case_label: str
    variant: str
    sentence: str
    status: str
    audio_file: str | None = None
    detail: str = ""


def _fine_tuned_models(fine_tuning: object) -> tuple[list[str], str]:
    if not isinstance(fine_tuning, dict):
        return [], "fine_tuning metadata unavailable"

    states = fine_tuning.get("state")
    if isinstance(states, dict):
        return (
            [model for model, state in states.items() if state == "fine_tuned"],
            "model states listed in fine_tuning.state",
        )

    model_states = fine_tuning.get("models")
    if isinstance(model_states, dict):
        return (
            [model for model, state in model_states.items() if state == "fine_tuned"],
            "model states listed in fine_tuning.models",
        )
    if isinstance(model_states, list):
        return (
            [
                item["model_id"]
                for item in model_states
                if isinstance(item, dict)
                and item.get("state") == "fine_tuned"
                and isinstance(item.get("model_id"), str)
            ],
            "model states listed in fine_tuning.models",
        )

    state_summary = states if isinstance(states, str) else "not provided"
    return [], f"model-specific states unavailable; overall state: {state_summary}"


def _render_html(results: list[AuditionResult], model: str) -> str:
    sections: list[str] = []
    for case_index, (case_label, template, variants) in enumerate(CASES, start=1):
        rows: list[str] = []
        language = "fr" if case_label.endswith("French") else "ar"
        for variant_index, variant in enumerate(variants, start=1):
            result = results[
                sum(len(case[2]) for case in CASES[: case_index - 1]) + variant_index - 1
            ]
            player = (
                f'<audio controls preload="none" '
                f'aria-label="{html.escape(case_label + ": " + variant, quote=True)}" '
                f'src="{html.escape(result.audio_file, quote=True)}"></audio>'
                if result.audio_file
                else f"<small>{html.escape(result.status)}: {html.escape(result.detail)}</small>"
            )
            rows.append(
                f"<tr><th scope=\"row\">Option {variant_index}</th>"
                f'<td dir="auto">{html.escape(variant)}</td>'
                f'<td dir="auto" lang="{language}">'
                f"{html.escape(result.sentence)}</td><td>{player}</td></tr>"
            )
        sentence = template.replace("{X}", "…")
        sections.append(
            f'<section class="case"><h2>{html.escape(case_label)}</h2>'
            f'<p class="base" dir="auto">Sentence pattern: {html.escape(sentence)}</p>'
            "<div class=\"table-wrap\"><table>"
            "<thead><tr><th>Variant</th><th>Spelling</th><th>Exact text sent</th>"
            "<th>Audio</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div></section>"
        )

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Acronym pronunciation audition</title><style>"
        "body{font-family:system-ui,sans-serif;max-width:1200px;margin:auto;padding:20px;color:#172033}"
        ".intro{background:#f1f5f9;padding:12px 16px;border-radius:8px;line-height:1.5}"
        ".case{margin:24px 0;padding:16px;border:1px solid #cbd5e1;border-radius:10px}"
        ".case h2{margin:0 0 8px}.base{color:#475569}"
        ".table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:800px}"
        "td,th{border:1px solid #cbd5e1;padding:10px;text-align:left;vertical-align:middle}"
        "thead{background:#e2e8f0}audio{width:min(100%,300px)}small{color:#9f1239}"
        "</style></head><body><h1>Acronym pronunciation audition</h1>"
        '<div class="intro"><p>Each row plays the same sentence with a different spelling. '
        f"Model: <strong>{html.escape(model)}</strong>. Voice settings: stability "
        f"{VOICE_SETTINGS['stability']:.2f}, similarity {VOICE_SETTINGS['similarity_boost']:.2f}.</p>"
        "<p>Use Play to compare how ARS, CIN and CNAM sound in context. The exact text sent "
        "is shown beside each player. Ask a native Tunisian speaker to choose the natural "
        "pronunciation and record any words that still sound wrong in results.txt.</p></div>"
        + "".join(sections)
        + "</body></html>"
    )


def _render_report(
    results: list[AuditionResult],
    *,
    model: str,
    output_format: str,
    models: list[str],
    models_source: str,
) -> str:
    ok = sum(result.status == "OK" for result in results)
    failed = len(results) - ok
    lines = [
        "ARS Tunisia acronym pronunciation audition",
        f"Generated (UTC): {datetime.now(UTC).isoformat()}",
        "Purpose: compare TTS pronunciation of alternate acronym spellings.",
        "The same sentence and configured model/settings are used for each spelling variant.",
        "",
        f"Configured model: {model}",
        f"Voice settings: stability={VOICE_SETTINGS['stability']}, "
        f"similarity_boost={VOICE_SETTINGS['similarity_boost']}",
        f"Output format: {output_format}",
        f"Fine-tuned models found: {', '.join(models) if models else 'not available'}",
        f"Model-list source: {models_source}",
        f"Audio requests: {ok} succeeded, {failed} failed",
        "",
        "GENERATED TEST RESULTS",
    ]
    for case_label, _, variants in CASES:
        lines.extend(("", case_label))
        for variant in variants:
            result = next(
                item
                for item in results
                if item.case_label == case_label and item.variant == variant
            )
            lines.extend(
                (
                    f"  Spelling: {result.variant}",
                    f"  Text sent: {result.sentence}",
                    f"  Request: {result.status}"
                    + (f" — {result.detail}" if result.detail else ""),
                    f"  Audio file: {result.audio_file or 'none'}",
                )
            )
    lines.extend(
        (
            "",
            "NATIVE LISTENER FEEDBACK (fill in after listening)",
            "ARS in Tunisian Arabic — preferred spelling: ",
            "ARS in French — preferred spelling: ",
            "CIN — preferred spelling: ",
            "CNAM — preferred spelling: ",
            "Words that sounded wrong and what was heard: ",
            "How each word should sound: ",
            "Does the voice still sound like Oumaima? ",
            "Other comments on accent, naturalness, or robotic tone: ",
            "",
            "Note: the audio is generated from the exact text shown above. The script "
            "cannot judge pronunciation; a human listener must complete the feedback.",
        )
    )
    return "\n".join(lines) + "\n"


async def main() -> int:
    key, voice = settings.ELEVENLABS_API_KEY, settings.ELEVENLABS_VOICE_ID
    if not key or not voice:
        print("FAIL: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is empty in .env")
        return 1

    base = settings.ELEVENLABS_BASE_URL.rstrip("/")
    headers = {"xi-api-key": key}
    output_format = settings.ELEVENLABS_OUTPUT_FORMAT
    extension = _audio_extension(output_format)
    model = settings.ELEVENLABS_MODEL_ID
    voice_url = f"{base}/v1/voices/{quote(voice, safe='')}"
    OUT.mkdir(exist_ok=True)

    models: list[str] = []
    models_source = "voice metadata request failed"
    results: list[AuditionResult] = []
    async with httpx.AsyncClient(timeout=90) as client:
        try:
            voice_response = await client.get(voice_url, headers=headers)
        except httpx.HTTPError as exc:
            models_source = f"voice metadata request failed ({type(exc).__name__})"
            print(f"WARNING: {models_source}")
        else:
            if voice_response.status_code == 200:
                voice_info = voice_response.json()
                fine_tuning = (
                    voice_info.get("fine_tuning")
                    if isinstance(voice_info, dict)
                    else None
                )
                models, models_source = _fine_tuned_models(fine_tuning)
            else:
                models_source = (
                    f"voice metadata returned HTTP {voice_response.status_code}: "
                    f"{_response_detail(voice_response)}"
                )
                print(f"WARNING: {models_source}")

        print(f"model: {model}; settings: {VOICE_SETTINGS}")
        for case_index, (case_label, template, variants) in enumerate(CASES, start=1):
            for variant_index, variant in enumerate(variants, start=1):
                sentence = template.replace("{X}", variant)
                try:
                    response = await client.post(
                        f"{base}/v1/text-to-speech/{quote(voice, safe='')}",
                        params={"output_format": output_format},
                        headers=headers,
                        json={
                            "text": sentence,
                            "model_id": model,
                            "voice_settings": VOICE_SETTINGS,
                        },
                    )
                except httpx.HTTPError as exc:
                    result = AuditionResult(
                        case_label,
                        variant,
                        sentence,
                        "REQUEST_FAILED",
                        detail=type(exc).__name__,
                    )
                else:
                    if response.status_code == 200:
                        filename = (
                            f"c{case_index:02d}_v{variant_index:02d}.{extension}"
                        )
                        (OUT / filename).write_bytes(response.content)
                        result = AuditionResult(
                            case_label, variant, sentence, "OK", audio_file=filename
                        )
                    else:
                        result = AuditionResult(
                            case_label,
                            variant,
                            sentence,
                            f"HTTP_{response.status_code}",
                            detail=_response_detail(response),
                        )
                results.append(result)
                print(f"{case_label} | {variant}: {result.status}")

    (OUT / "index.html").write_text(_render_html(results, model), encoding="utf-8")
    (OUT / "results.txt").write_text(
        _render_report(
            results,
            model=model,
            output_format=output_format,
            models=models,
            models_source=models_source,
        ),
        encoding="utf-8",
    )
    ok = sum(result.status == "OK" for result in results)
    failed = len(results) - ok
    print(
        f"OK {ok}, failed {failed}\n"
        f"HTML -> {(OUT / 'index.html').resolve()}\n"
        f"Report -> {(OUT / 'results.txt').resolve()}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
