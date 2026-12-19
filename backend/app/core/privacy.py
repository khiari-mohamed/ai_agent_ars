from __future__ import annotations

import re

_CIN_RE = re.compile(r"(?<!\d)(?:\d{8}|[٠-٩]{8})(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+216[\s.-]?)?(?:[2579]\d(?:[\s.-]?\d){7,8})(?!\d)"
)
_PHONE_TN_RE = re.compile(
    r"(?<!\d)(?:[2579]\d(?:[\s.-]\d){7,8}|[2579]\d{7})(?!\d)"
)
_PHONE_SPACED_RE = re.compile(
    r"(?<!\d)[2579]\d(?:[\s.-]\d{3}){2}(?!\d)"
)
_BS_RE = re.compile(
    r"(?i)\b(?:numero|n°|nº|num|bs)\b\s*[:=]?\s*(?=[A-Z0-9./-]*\d)[A-Z0-9./-]{4,40}"
)


def redact_pii(text: str) -> str:
    """Best-effort redaction for logs, sentiment and generated summaries."""
    value = _CIN_RE.sub("[CIN_REDACTE]", text)
    value = _PHONE_RE.sub("[TELEPHONE_REDACTE]", value)
    value = _PHONE_SPACED_RE.sub("[TELEPHONE_REDACTE]", value)
    value = _PHONE_TN_RE.sub("[TELEPHONE_REDACTE]", value)
    value = _BS_RE.sub(lambda match: "[IDENTIFIANT_REDACTE]", value)
    return value
