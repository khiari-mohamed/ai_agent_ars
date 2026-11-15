"""Create a local TTS comparison page.

The sample Darija needs native-speaker review. Running this sends the sample text
to ElevenLabs using the configured voice and saves generated audio locally.
"""

from __future__ import annotations

import asyncio
import html
import re
import sys
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import settings

LINES = [
    "أهلا بيك في آرس تونس. أنا المساعدة الافتراضية متاع آرس، كيفاش نجم نعاونك؟",
    "باهي، نجم نسجّلك تعطيل في الرومبورسمون. عطيني من فضلك إسمك الكامل.",
    "عطيني رقم بطاقة التعريف متاعك، الثمنية أرقام.",
    "الكنام ما بعثتش الملف لهذا الوقت، نسجّل شكاية ويتبعك مستشار.",
    "شكرا، تو نسجّل الشكاية متاعك وبعد نعطيك المرجع متاع التذكرة.",
]

SETTING_VARIANTS = {
    "stab50_sim85": {"stability": 0.5, "similarity_boost": 0.85},
    "stab30_sim90": {"stability": 0.3, "similarity_boost": 0.9},
}
SETTING_LABELS = {
    "stab50_sim85": "Stability 0.50 / Similarity 0.85",
    "stab30_sim90": "Stability 0.30 / Similarity 0.90",
}
MAX_MODELS = 4
OUT = Path("tts_audition_out")


def fine_tuned_model_ids(fine_tuning: object, configured_model: str) -> list[str]:
    """Extract model/state pairs from voice metadata, falling back to the configured model."""
    if not isinstance(fine_tuning, dict):
        return [configured_model]

    states = fine_tuning.get("state")
    if isinstance(states, dict):
        models = [model for model, state in states.items() if state == "fine_tuned"]
    else:
        model_states = fine_tuning.get("models")
        if isinstance(model_states, dict):
            models = [
                model for model, state in model_states.items() if state == "fine_tuned"
            ]
        elif isinstance(model_states, list):
            models = [
                item["model_id"]
                for item in model_states
                if isinstance(item, dict)
                and item.get("state") == "fine_tuned"
                and isinstance(item.get("model_id"), str)
            ]
        else:
            models = [configured_model]

    if configured_model in models:
        models.remove(configured_model)
        models.insert(0, configured_model)
    return models[:MAX_MODELS] or [configured_model]


def _safe_model_name(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", model).strip("._") or "model"


def _audio_extension(output_format: str) -> str:
    if output_format.startswith("mp3"):
        return "mp3"
    if output_format.startswith("pcm"):
        return "pcm"
    if output_format.startswith("ulaw"):
        return "ulaw"
    return "bin"


def _response_detail(response: httpx.Response) -> str:
    """Return bounded provider error text without exposing request credentials."""
    try:
        payload = response.json()
    except ValueError:
        return response.text[:120]
    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, dict):
            message = detail.get("message")
            if isinstance(message, str):
                return message[:120]
        if isinstance(detail, str):
            return detail[:120]
    return response.text[:120]


def _render_html(
    models: list[str], cells: dict[tuple[int, str, str], str]
) -> str:
    sections: list[str] = []
    for line_index, text in enumerate(LINES):
        rows = "".join(
            "<tr>"
            f'<th scope="row">{html.escape(model)}</th>'
            + "".join(
                f"<td>{cells[(line_index, model, setting_name)]}</td>"
                for setting_name in SETTING_VARIANTS
            )
            + "</tr>"
            for model in models
        )
        columns = "".join(
            f"<th scope=\"col\">{html.escape(SETTING_LABELS[name])}</th>"
            for name in SETTING_VARIANTS
        )
        sections.append(
            f'<section class="sample"><h2>Line {line_index + 1}</h2>'
            f'<p class="darija" dir="rtl" lang="ar">{html.escape(text)}</p>'
            '<div class="table-wrap"><table>'
            f'<caption>Same line across models and settings</caption>'
            f"<thead><tr><th scope=\"col\">Model</th>{columns}</tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Darija TTS audition</title><style>'
        "body{font-family:system-ui,sans-serif;max-width:1100px;margin:auto;padding:20px;color:#172033}"
        ".intro{background:#f1f5f9;padding:12px 16px;border-radius:8px;line-height:1.5}"
        ".sample{margin:24px 0;padding:16px;border:1px solid #cbd5e1;border-radius:10px}"
        ".sample h2{margin:0 0 8px;font-size:1.1rem}"
        ".darija{font-size:1.2rem;line-height:1.9;text-align:right;margin:8px 0 16px}"
        ".table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:680px}"
        "caption{text-align:left;color:#475569;padding:6px 0}"
        "td,th{border:1px solid #cbd5e1;padding:10px;text-align:left;vertical-align:middle}"
        "thead{background:#e2e8f0}tbody th{background:#f8fafc;white-space:nowrap}"
        "audio{width:min(100%,320px)}small{color:#9f1239}"
        "</style></head><body><h1>Darija TTS audition</h1>"
        '<div class="intro"><p>Each audio player speaks the exact same Arabic-script line. '
        "Compare pronunciation between models and the two voice-setting presets; the words "
        "do not change between players.</p>"
        "<p>The sample wording is a draft. Ask a native Tunisian speaker to validate the text "
        "and judge which pronunciation sounds natural. Use Play on each model row to compare "
        "the two settings side by side.</p></div>"
        + "".join(sections)
        + "</body></html>"
    )


async def main() -> int:
    key = settings.ELEVENLABS_API_KEY
    voice = settings.ELEVENLABS_VOICE_ID
    if not key or not voice:
        print("FAIL: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is empty in .env")
        return 1

    base = settings.ELEVENLABS_BASE_URL.rstrip("/")
    headers = {"xi-api-key": key}
    output_format = settings.ELEVENLABS_OUTPUT_FORMAT
    extension = _audio_extension(output_format)
    OUT.mkdir(exist_ok=True)

    ok = failed = 0
    cells: dict[tuple[int, str, str], str] = {}
    voice_url = f"{base}/v1/voices/{quote(voice, safe='')}"

    async with httpx.AsyncClient(timeout=90) as client:
        try:
            info_response = await client.get(voice_url, headers=headers)
        except httpx.HTTPError as exc:
            print(f"FAIL: voice lookup request failed ({type(exc).__name__})")
            return 1
        if info_response.status_code != 200:
            print(
                f"FAIL: voice lookup returned HTTP {info_response.status_code}: "
                f"{_response_detail(info_response)}"
            )
            return 1

        info = info_response.json()
        fine_tuning = info.get("fine_tuning")
        models = fine_tuned_model_ids(fine_tuning, settings.ELEVENLABS_MODEL_ID)
        print("models:", ", ".join(models))

        for line_index, text in enumerate(LINES):
            for model in models:
                for setting_name, voice_settings in SETTING_VARIANTS.items():
                    variant = f"{model} | {setting_name}"
                    try:
                        response = await client.post(
                            f"{base}/v1/text-to-speech/{quote(voice, safe='')}",
                            params={"output_format": output_format},
                            headers=headers,
                            json={
                                "text": text,
                                "model_id": model,
                                "voice_settings": voice_settings,
                            },
                        )
                    except httpx.HTTPError as exc:
                        cells[(line_index, model, setting_name)] = (
                            f"<small>Request failed: {html.escape(type(exc).__name__)}</small>"
                        )
                        failed += 1
                        print(f"line {line_index + 1} / {variant}: request failed ({type(exc).__name__})")
                        continue

                    if response.status_code == 200:
                        filename = (
                            f"l{line_index + 1}_{_safe_model_name(model)}_"
                            f"{setting_name}.{extension}"
                        )
                        (OUT / filename).write_bytes(response.content)
                        cells[(line_index, model, setting_name)] = (
                            f'<audio controls preload="none" '
                            f'aria-label="{html.escape(f"Line {line_index + 1}, {model}, {SETTING_LABELS[setting_name]}", quote=True)}" '
                            f'src="{html.escape(filename, quote=True)}"></audio>'
                        )
                        ok += 1
                    else:
                        detail = html.escape(_response_detail(response))
                        cells[(line_index, model, setting_name)] = (
                            f"<small>HTTP {response.status_code}: {detail}</small>"
                        )
                        failed += 1
                        print(f"line {line_index + 1} / {variant}: HTTP {response.status_code}: {_response_detail(response)}")

    (OUT / "index.html").write_text(_render_html(models, cells), encoding="utf-8")
    print(f"OK {ok}, failed {failed} -> {(OUT / 'index.html').resolve()}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
