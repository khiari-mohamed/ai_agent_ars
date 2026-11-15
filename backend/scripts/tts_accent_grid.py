"""Compare Arabic-script and Arabizi TTS with three voice-setting presets.

The sample Darija needs native-speaker review. Running this sends the sample text
to ElevenLabs using the configured voice and writes local audio and report files.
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

LINES = {
    "L1": {
        "arabic": (
            "أهلا بيك في آ إر إس. أنا المساعدة الافتراضية متاع آ إر إس، "
            "كيفاش نجم نعاونك؟"
        ),
        "arabizi": (
            "Ahla bik fi ARS. Ena el mosa3da el virtuelle mta3 ARS, "
            "kifech nejjem n3awnek ?"
        ),
    },
    "L2": {
        "arabic": (
            "باهي، نجم نسجّلك تعطيل في الرومبورسمون. "
            "عطيني من فضلك إسمك الكامل."
        ),
        "arabizi": (
            "Behi, nejjem nsajjellek ta3til fel remboursement. "
            "A3tini men fadhlek ismek el kamel."
        ),
    },
}
SETTING_GRID = {
    "s30_sim85": {"stability": 0.30, "similarity_boost": 0.85},
    "s40_sim95": {"stability": 0.40, "similarity_boost": 0.95},
    "s50_sim100": {"stability": 0.50, "similarity_boost": 1.0},
}
OUT = Path("tts_accent_out")


@dataclass(frozen=True, slots=True)
class GridResult:
    line_id: str
    form: str
    text: str
    setting: str
    status: str
    audio_file: str | None = None
    detail: str = ""


def _render_html(results: list[GridResult], model: str) -> str:
    result_map = {
        (result.line_id, result.form, result.setting): result for result in results
    }
    rows: list[str] = []
    for line_id, forms in LINES.items():
        for form, text in forms.items():
            cells = []
            for setting_name in SETTING_GRID:
                result = result_map[(line_id, form, setting_name)]
                if result.audio_file:
                    player = (
                        '<audio controls preload="none" '
                        f'aria-label="{html.escape(line_id + " " + form + " " + setting_name, quote=True)}" '
                        f'src="{html.escape(result.audio_file, quote=True)}"></audio>'
                    )
                else:
                    player = (
                        f"<small>{html.escape(result.status)}: "
                        f"{html.escape(result.detail)}</small>"
                    )
                cells.append(f"<td>{player}</td>")
            direction = "rtl" if form == "arabic" else "ltr"
            rows.append(
                f"<tr><th scope=\"row\">{html.escape(line_id)} / {html.escape(form)}</th>"
                f'<td dir="{direction}" lang="{"ar" if form == "arabic" else "en"}">'
                f"{html.escape(text)}</td>{''.join(cells)}</tr>"
            )
    headers = "".join(
        f"<th scope=\"col\">Stability {values['stability']:.2f}<br>"
        f"Similarity {values['similarity_boost']:.2f}</th>"
        for values in SETTING_GRID.values()
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Darija accent comparison</title><style>"
        "body{font-family:system-ui,sans-serif;max-width:1200px;margin:auto;padding:20px;color:#172033}"
        ".intro{background:#f1f5f9;padding:12px 16px;border-radius:8px;line-height:1.5}"
        ".table-wrap{overflow-x:auto;margin-top:16px}"
        "table{border-collapse:collapse;width:100%;min-width:1000px}"
        "td,th{border:1px solid #cbd5e1;padding:10px;text-align:left;vertical-align:middle}"
        "thead{background:#e2e8f0}audio{width:min(100%,240px)}small{color:#9f1239}"
        "</style></head><body><h1>Darija accent comparison</h1>"
        '<div class="intro"><p>Compare the same two lines in Arabic script and Arabizi. '
        f"Model: <strong>{html.escape(model)}</strong>. Each column uses the displayed "
        "stability and similarity settings.</p>"
        "<p>The Arabic and Arabizi text forms are intentionally different inputs. Ask a "
        "native Tunisian speaker which version and settings sound most Tunisian, and note "
        "specific words or sounds that drift in results.txt.</p></div>"
        '<div class="table-wrap"><table><thead><tr><th>Line / text form</th><th>Exact text sent</th>'
        f"{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        "</body></html>"
    )


def _render_report(results: list[GridResult], model: str, output_format: str) -> str:
    succeeded = sum(result.status == "OK" for result in results)
    failed = len(results) - succeeded
    lines = [
        "ARS Tunisia Darija accent comparison",
        f"Generated (UTC): {datetime.now(UTC).isoformat()}",
        f"Model: {model}",
        f"Output format: {output_format}",
        f"Requests: {succeeded} succeeded, {failed} failed",
        "Settings grid:",
    ]
    for name, values in SETTING_GRID.items():
        lines.append(
            f"  {name}: stability={values['stability']:.2f}, "
            f"similarity_boost={values['similarity_boost']:.2f}"
        )
    lines.append("")
    for line_id, forms in LINES.items():
        for form, text in forms.items():
            lines.extend(("", f"{line_id} / {form}", f"Text sent: {text}"))
            for setting_name in SETTING_GRID:
                result = next(
                    item
                    for item in results
                    if item.line_id == line_id
                    and item.form == form
                    and item.setting == setting_name
                )
                lines.append(
                    f"  {setting_name}: {result.status}"
                    + (f" — {result.detail}" if result.detail else "")
                )
                lines.append(f"    Audio file: {result.audio_file or 'none'}")
            lines.append("  Listener: ")
    lines.extend(
        (
            "",
            "LISTENER SUMMARY (fill in after listening)",
            "Best line / text form / setting: ",
            "Does Arabizi sound more Tunisian than Arabic script? ",
            "Does higher similarity improve the accent? ",
            "Sounds or words that drift (what you heard / expected sound): ",
            "Does the voice still sound like Oumaima? ",
            "Does the voice sound less robotic in any cell? ",
            "Other comments: ",
            "",
            "Note: these are controlled playback tests, not automatic accent scoring. "
            "A native Tunisian listener should judge the accent.",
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
    voice_url = f"{base}/v1/text-to-speech/{quote(voice, safe='')}"
    OUT.mkdir(exist_ok=True)
    results: list[GridResult] = []

    async with httpx.AsyncClient(timeout=90) as client:
        for line_id, forms in LINES.items():
            for form, text in forms.items():
                for setting_name, voice_settings in SETTING_GRID.items():
                    try:
                        response = await client.post(
                            voice_url,
                            params={"output_format": output_format},
                            headers=headers,
                            json={
                                "text": text,
                                "model_id": model,
                                "voice_settings": voice_settings,
                            },
                        )
                    except httpx.HTTPError as exc:
                        result = GridResult(
                            line_id,
                            form,
                            text,
                            setting_name,
                            "REQUEST_FAILED",
                            detail=type(exc).__name__,
                        )
                    else:
                        if response.status_code == 200:
                            filename = f"{line_id}_{form}_{setting_name}.{extension}"
                            (OUT / filename).write_bytes(response.content)
                            result = GridResult(
                                line_id,
                                form,
                                text,
                                setting_name,
                                "OK",
                                audio_file=filename,
                            )
                        else:
                            result = GridResult(
                                line_id,
                                form,
                                text,
                                setting_name,
                                f"HTTP_{response.status_code}",
                                detail=_response_detail(response),
                            )
                    results.append(result)
                    print(
                        f"{line_id} / {form} / {setting_name}: {result.status}"
                    )

    (OUT / "index.html").write_text(_render_html(results, model), encoding="utf-8")
    (OUT / "results.txt").write_text(
        _render_report(results, model, output_format),
        encoding="utf-8",
    )
    succeeded = sum(result.status == "OK" for result in results)
    failed = len(results) - succeeded
    print(
        f"OK {succeeded}, failed {failed}\n"
        f"HTML -> {(OUT / 'index.html').resolve()}\n"
        f"Report -> {(OUT / 'results.txt').resolve()}"
    )
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
