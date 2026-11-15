from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

Language = Literal["fr", "tn"]
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_FIELD = {
    name: re.compile(rf'"{name}"\s*:\s*')
    for name in ("display_text", "language", "tts_text")
}
_SAFE_FALLBACK: dict[Language, str] = {
    "fr": "Je rencontre un problème de réponse. Pouvez-vous reformuler ?",
    "tn": "سامحني، صار خلل في الجواب. عاودلي السؤال من فضلك.",
}


@dataclass(frozen=True, slots=True)
class Reply:
    language: Language
    display_text: str  # shown to the user (fr: French; tn: configured script)
    tts_text: str      # spoken (fr: French; tn: Arabic script)
    degraded: bool = False  # True when the model broke the output contract
    malformed: bool = False


def _extract_string(text: str, field: str) -> str | None:
    match = _FIELD[field].search(text)
    if match is None:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, match.end())
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, str) else None


def parse_reply(raw: str, fallback_language: Language = "fr") -> Reply:
    """Parses the model's JSON reply. Never raises: a contract violation yields a
    degraded Reply (display text kept and unusable Darija TTS omitted) and is
    logged by the caller."""
    text = (raw or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            display_value = data.get("display_text")
            tts_value = data.get("tts_text")
            lang = data.get("language")
            language: Language = lang if lang in ("fr", "tn") else fallback_language
            display = display_value.strip() if isinstance(display_value, str) else ""
            tts = tts_value.strip() if isinstance(tts_value, str) else ""
            if display:
                if language == "tn" and not _ARABIC.search(tts):
                    return Reply(language, display, "", degraded=True)
                return Reply(language, display, tts or display, degraded=not bool(tts))

    display = _extract_string(text, "display_text")
    if display:
        lang_value = _extract_string(text, "language")
        language = lang_value if lang_value in ("fr", "tn") else fallback_language
        tts = _extract_string(text, "tts_text") or ""
        if language == "tn" and not _ARABIC.search(tts):
            tts = ""
        spoken = tts.strip() or (display.strip() if language == "fr" else "")
        return Reply(language, display.strip(), spoken, degraded=True)

    if text.startswith("{") or _FIELD["display_text"].search(text):
        language_value = _extract_string(text, "language")
        language = language_value if language_value in ("fr", "tn") else fallback_language
        fallback = _SAFE_FALLBACK[language]
        return Reply(language, fallback, fallback, degraded=True, malformed=True)

    return Reply(fallback_language, text, text, degraded=True)
