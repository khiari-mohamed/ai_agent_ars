from __future__ import annotations

import re

_CIN_RE = re.compile(r"(?<!\d)(?:\d{8}|[٠-٩]{8})(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?216[\s.-]?)?(?:[2579]\d[\s.-]?){4}\d(?!\d)"
)
_BS_RE = re.compile(r"(?i)(?:numero|n°|nº|num|bs)\s*[:=]?\s*[A-Z0-9./-]{4,40}")


def redact_pii(text: str) -> str:
    """Best-effort redaction for logs, sentiment and generated summaries."""
    value = _CIN_RE.sub("[CIN_REDACTE]", text)
    value = _PHONE_RE.sub("[TELEPHONE_REDACTE]", value)
    value = _BS_RE.sub(lambda match: "[IDENTIFIANT_REDACTE]", value)
    return value
