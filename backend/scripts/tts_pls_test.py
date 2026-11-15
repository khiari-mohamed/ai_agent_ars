"""Audition ARS spelling and a temporary IPA pronunciation dictionary.

Running this script makes ElevenLabs requests and creates a persistent temporary
pronunciation dictionary in the account. The ghayn and IPA readings are hypotheses,
not production rules.
"""

from __future__ import annotations

import asyncio
import html
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import settings
from scripts.tts_audition import _audio_extension, _response_detail

_PLS_NAMESPACE = "http://www.w3.org/2005/01/pronunciation-lexicon"
_XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("", _PLS_NAMESPACE)

SENTENCE = (
    "أهلا بيك في {X}. أنا المساعدة الافتراضية متاع {X}، "
    "كيفاش نجم نعاونك؟"
)
ARS_IPA = "aɛʁɛs"
GRAPHEMES = ("آ إر إس", "ARS", "آرس")
VARIANTS = (
    ("A baseline", "آ إر إس", False),
    ("B ghayn", "آ إغ إس", False),
    ("C dictionary spaced", "آ إر إس", True),
    ("D dictionary Latin", "ARS", True),
    ("E dictionary unspaced", "آرس", True),
)
VOICE_SETTINGS = {"stability": 0.5, "similarity_boost": 1.0}
OUT = Path("tts_pls_out")


@dataclass(frozen=True, slots=True)
class PlsResult:
    label: str
    spelling: str
    text: str
    uses_dictionary: bool
    status: str
    audio_file: str | None = None
    detail: str = ""


def build_test_pls() -> bytes:
    root = ET.Element(
        f"{{{_PLS_NAMESPACE}}}lexicon",
        {
            "version": "1.0",
            "alphabet": "ipa",
            f"{{{_XML_NAMESPACE}}}lang": "ar",
        },
    )
    for grapheme in GRAPHEMES:
        lexeme = ET.SubElement(root, f"{{{_PLS_NAMESPACE}}}lexeme")
        ET.SubElement(lexeme, f"{{{_PLS_NAMESPACE}}}grapheme").text = grapheme
        phoneme = ET.SubElement(
            lexeme,
            f"{{{_PLS_NAMESPACE}}}phoneme",
            {"alphabet": "ipa"},
        )
        phoneme.text = ARS_IPA
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _render_html(results: list[PlsResult], dictionary_id: str, version_id: str) -> str:
    rows = []
    for result in results:
        if result.audio_file:
            player = (
                '<audio controls preload="none" '
                f'aria-label="{html.escape(result.label, quote=True)}" '
                f'src="{html.escape(result.audio_file, quote=True)}"></audio>'
            )
        else:
            player = (
                f"<small>{html.escape(result.status)}: "
                f"{html.escape(result.detail)}</small>"
            )
        rows.append(
            f"<tr><th>{html.escape(result.label)}</th>"
            f'<td dir="rtl" lang="ar">{html.escape(result.text)}</td>'
            f"<td>{'yes' if result.uses_dictionary else 'no'}</td>"
            f"<td>{player}</td></tr>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>ARS pronunciation dictionary audition</title><style>"
        "body{font-family:system-ui,sans-serif;max-width:1100px;margin:auto;padding:20px}"
        "td,th{border:1px solid #cbd5e1;padding:10px;text-align:left;vertical-align:top}"
        "table{border-collapse:collapse;width:100%}audio{width:240px}small{color:#9f1239}"
        "</style></head><body><h1>ARS spelling vs IPA dictionary</h1>"
        "<p>Model: "
        f"<strong>{html.escape(settings.ELEVENLABS_MODEL_ID)}</strong>. "
        f"Stability {VOICE_SETTINGS['stability']:.2f}; "
        f"similarity {VOICE_SETTINGS['similarity_boost']:.2f}.</p>"
        f"<p>Temporary dictionary ID: <code>{html.escape(dictionary_id)}</code>; "
        f"version: <code>{html.escape(version_id)}</code>. "
        "The French-R/غ and IPA readings are experiments, not validated production rules.</p>"
        "<table><thead><tr><th>Variant</th><th>Exact text sent</th>"
        "<th>Dictionary used</th><th>Audio</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        "<p>After listening, record which variant sounds like French A-R-S, "
        "whether the IPA dictionary changes the output, and whether غ is a "
        "useful approximation.</p>"
        "</body></html>"
    )


def _render_report(
    results: list[PlsResult],
    *,
    dictionary_id: str,
    version_id: str,
    created_at: str,
) -> str:
    succeeded = sum(result.status == "OK" for result in results)
    lines = [
        "ARS Tunisia pronunciation dictionary audition",
        f"Generated (UTC): {created_at}",
        f"Model: {settings.ELEVENLABS_MODEL_ID}",
        f"Voice settings: stability={VOICE_SETTINGS['stability']:.2f}, "
        f"similarity_boost={VOICE_SETTINGS['similarity_boost']:.2f}",
        f"IPA hypothesis: {ARS_IPA}",
        f"Dictionary ID: {dictionary_id}",
        f"Dictionary version: {version_id}",
        f"Requests: {succeeded} succeeded, {len(results) - succeeded} failed",
        "The test dictionary remains in the ElevenLabs account. Delete/archive it there "
        "after the audition if it is no longer needed.",
    ]
    for result in results:
        lines.extend(
            (
                "",
                result.label,
                f"Spelling: {result.spelling}",
                f"Dictionary used: {'yes' if result.uses_dictionary else 'no'}",
                f"Exact text sent: {result.text}",
                f"Status: {result.status}",
                f"Audio file: {result.audio_file or 'none'}",
                f"Detail: {result.detail}",
                "Listener notes: ",
            )
        )
    lines.extend(
        (
            "",
            "LISTENER SUMMARY",
            "Which variant sounds like French A-R-S? ",
            "Does the PLS dictionary change the result? Which grapheme matched? ",
            "Does the غ spelling help, or sound wrong? ",
            "Other comments: ",
        )
    )
    return "\n".join(lines) + "\n"


async def main() -> int:
    key, voice = settings.ELEVENLABS_API_KEY, settings.ELEVENLABS_VOICE_ID
    if not key or not voice:
        print("FAIL: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is empty in .env")
        return 1

    OUT.mkdir(exist_ok=True)
    pls_bytes = build_test_pls()
    (OUT / "ars_test.pls").write_bytes(pls_bytes)
    base = settings.ELEVENLABS_BASE_URL.rstrip("/")
    headers = {"xi-api-key": key}
    dictionary_name = f"ars-tn-test-{datetime.now(UTC):%Y%m%d%H%M%S}"
    created_at = datetime.now(UTC).isoformat()
    results: list[PlsResult] = []
    extension = _audio_extension(settings.ELEVENLABS_OUTPUT_FORMAT)

    async with httpx.AsyncClient(timeout=90) as client:
        created = await client.post(
            f"{base}/v1/pronunciation-dictionaries/add-from-file",
            headers=headers,
            data={
                "name": dictionary_name,
                "description": "Temporary ARS IPA audition; delete/archive after listening",
            },
            files={
                "file": ("ars_test.pls", pls_bytes, "application/pls+xml")
            },
        )
        if created.status_code != 200:
            print(
                f"FAIL creating test dictionary: HTTP {created.status_code}: "
                f"{created.text[:300]}"
            )
            return 1
        created_info = created.json()
        dictionary_id = created_info.get("id")
        version_id = created_info.get("version_id")
        if not isinstance(dictionary_id, str) or not isinstance(version_id, str):
            print("FAIL: dictionary response did not contain id and version_id")
            return 1
        print(f"Created test dictionary {dictionary_id} (version {version_id})")
        locators = [
            {
                "pronunciation_dictionary_id": dictionary_id,
                "version_id": version_id,
            }
        ]
        voice_url = f"{base}/v1/text-to-speech/{quote(voice, safe='')}"

        for label, spelling, use_dictionary in VARIANTS:
            text = SENTENCE.replace("{X}", spelling)
            payload: dict[str, object] = {
                "text": text,
                "model_id": settings.ELEVENLABS_MODEL_ID,
                "voice_settings": VOICE_SETTINGS,
            }
            if use_dictionary:
                payload["pronunciation_dictionary_locators"] = locators
            try:
                response = await client.post(
                    voice_url,
                    params={"output_format": settings.ELEVENLABS_OUTPUT_FORMAT},
                    headers=headers,
                    json=payload,
                )
            except httpx.HTTPError as exc:
                result = PlsResult(
                    label, spelling, text, use_dictionary, "REQUEST_FAILED",
                    detail=type(exc).__name__,
                )
            else:
                if response.status_code == 200 and response.content:
                    filename = f"{label[0]}.{extension}"
                    (OUT / filename).write_bytes(response.content)
                    result = PlsResult(
                        label, spelling, text, use_dictionary, "OK",
                        audio_file=filename,
                    )
                else:
                    status = (
                        f"HTTP_{response.status_code}"
                        if response.status_code != 200
                        else "EMPTY_AUDIO"
                    )
                    result = PlsResult(
                        label, spelling, text, use_dictionary, status,
                        detail=_response_detail(response),
                    )
            results.append(result)
            print(f"{label}: {result.status}")

    (OUT / "index.html").write_text(
        _render_html(results, dictionary_id, version_id), encoding="utf-8"
    )
    (OUT / "results.txt").write_text(
        _render_report(
            results,
            dictionary_id=dictionary_id,
            version_id=version_id,
            created_at=created_at,
        ),
        encoding="utf-8",
    )
    succeeded = sum(result.status == "OK" for result in results)
    print(
        f"OK {succeeded}, failed {len(results) - succeeded}\n"
        f"PLS -> {(OUT / 'ars_test.pls').resolve()}\n"
        f"HTML -> {(OUT / 'index.html').resolve()}\n"
        f"Report -> {(OUT / 'results.txt').resolve()}"
    )
    print(
        f"WARNING: temporary dictionary '{dictionary_name}' remains in the "
        "ElevenLabs account; delete/archive it after listening."
    )
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
