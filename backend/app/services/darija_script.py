from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.db.repositories.app_setting_repo import AppSettingRepository
from app.db.session import AsyncSessionLocal

DarijaScript = Literal["arabizi", "arabic"]
DEFAULT_SCRIPT: DarijaScript = "arabizi"
DARIJA_SCRIPT_SETTING_KEY = "darija_script"
TUNISIAN_NORMALIZER_SETTING_KEY = "tunisian_normalizer_enabled"


@dataclass(frozen=True, slots=True)
class DarijaSettings:
    script: DarijaScript = DEFAULT_SCRIPT
    normalizer_enabled: bool = False

_ARABIC_RANGES = (
    "\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF"
    "\uFB50-\uFDFF\uFE70-\uFEFF"
)
_ARABIC_RE = re.compile(f"[{_ARABIC_RANGES}]")
_LATIN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
MAX_LATIN_WORD_RATIO = 0.25

_ARABIZI_MAP = {
    "ا": "a", "أ": "a", "إ": "a", "آ": "a", "ٱ": "a", "ى": "a", "ة": "a",
    "ب": "b", "پ": "p", "ت": "t", "ث": "th", "ج": "j", "ح": "7", "خ": "5",
    "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "ch", "ص": "s",
    "ض": "d", "ط": "t", "ظ": "dh", "ع": "3", "غ": "gh", "ف": "f", "ڤ": "v",
    "ق": "9", "ك": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "ه": "h",
    "و": "w", "ؤ": "w", "ي": "y", "ئ": "y", "ء": "2",
    "،": ",", "؟": "?", "؛": ";", "٫": ".", "٪": "%",
}
_ARABIC_INDIC_DIGITS = {ord("٠") + i: str(i) for i in range(10)}


def parse_darija_script(value: str) -> DarijaScript:
    if value == "arabizi":
        return "arabizi"
    if value == "arabic":
        return "arabic"
    raise ValueError(f"Unknown Darija script setting: {value!r}")


def has_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text))


def mixed_script_words(text: str) -> list[str]:
    """Return words containing both Latin and Arabic letters."""
    return [
        word for word in _WORD_RE.findall(text)
        if _ARABIC_RE.search(word) and _LATIN_RE.search(word)
    ]


def _latin_word_ratio(text: str) -> float:
    words = [
        word for word in _WORD_RE.findall(text)
        if _ARABIC_RE.search(word) or _LATIN_RE.search(word)
    ]
    if not words:
        return 0.0
    latin_words = [
        word for word in words
        if _LATIN_RE.search(word)
        and not _ARABIC_RE.search(word)
        and not (word.isupper() and len(word) <= 5)
    ]
    return len(latin_words) / len(words)


def violates(text: str, script: DarijaScript) -> bool:
    """Check that Tunisian Arabic text follows the configured writing script."""
    if mixed_script_words(text):
        return True
    if script == "arabizi":
        return has_arabic(text)
    return _latin_word_ratio(text) > MAX_LATIN_WORD_RATIO


def to_arabizi(text: str) -> str:
    """Transliterate Arabic characters as a last-resort script consistency repair."""
    text = _DIACRITICS_RE.sub("", text).translate(_ARABIC_INDIC_DIGITS)
    return "".join(
        _ARABIZI_MAP.get(
            character,
            "?" if _ARABIC_RE.fullmatch(character) else character,
        )
        for character in text
    )


def prompt_rule(script: DarijaScript) -> str:
    """Return the writing rule for Tunisian replies."""
    if script == "arabic":
        return (
            "Pour toute réponse en darija tunisienne, écris display_text en alphabet arabe. "
            "Garde en lettres latines uniquement les sigles courts (ARS, CIN) et les chiffres. "
            "Écris les mots français comme ils se prononcent en alphabet arabe. "
            "Ne mélange jamais les lettres arabes et latines dans un même mot. "
            "tts_text reste en alphabet arabe."
        )
    return (
        "Pour toute réponse en darija tunisienne, écris display_text uniquement en arabizi "
        "(lettres latines et chiffres, notamment 3, 7, 9, 5 et 2). "
        "N'utilise aucune lettre arabe dans display_text et ne mélange jamais les deux alphabets "
        "dans un même mot. tts_text reste en alphabet arabe."
    )


def correction_instruction(script: DarijaScript) -> str:
    return (
        "Réécris uniquement ta dernière réponse en conservant exactement son sens, ses faits, "
        "les éventuelles références et le JSON obligatoire. Respecte cette règle d'écriture: "
        f"{prompt_rule(script)}"
    )


async def get_configured_darija_script() -> DarijaScript:
    async with AsyncSessionLocal() as db:
        value = await AppSettingRepository(db).get_value(DARIJA_SCRIPT_SETTING_KEY)
    return DEFAULT_SCRIPT if value is None else parse_darija_script(value)


async def get_configured_darija_settings() -> DarijaSettings:
    async with AsyncSessionLocal() as db:
        repository = AppSettingRepository(db)
        script_value = await repository.get_value(DARIJA_SCRIPT_SETTING_KEY)
        normalizer_value = await repository.get_value(TUNISIAN_NORMALIZER_SETTING_KEY)
    if normalizer_value not in (None, "true", "false"):
        raise ValueError(f"Unknown Tunisian normalizer setting: {normalizer_value!r}")
    return DarijaSettings(
        script=DEFAULT_SCRIPT if script_value is None else parse_darija_script(script_value),
        normalizer_enabled=normalizer_value == "true",
    )
