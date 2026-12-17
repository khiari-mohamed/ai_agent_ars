"""Build a display card from the ticket fields saved in conversation state."""

from __future__ import annotations

from typing import Any

from app.services.agent_tools import FIELD_ORDER


def _mask_cin(value: str) -> str:
    return f"•••• {value[-4:]}" if len(value) >= 4 else "••••"


def _display_value(key: str, value: Any, status: str) -> str | None:
    if not value:
        return None
    text = str(value)
    if key == "cin" and status == "created":
        return _mask_cin(text)
    return text


def build_ticket_card(session: dict[str, Any]) -> dict[str, Any] | None:
    reference = session.get("ticket_id")
    if reference:
        info: dict[str, Any] = (
            session.get("ticket_summary") or session.get("ticket_draft") or {}
        )
        status = "created"
    else:
        draft = session.get("ticket_draft")
        if not draft:
            return None
        info = draft
        status = "confirming" if session.get("ticket_confirm") else "collecting"

    fields = [
        {
            "key": key,
            "value": _display_value(key, info.get(key), status),
            "filled": bool(info.get(key)),
        }
        for key in FIELD_ORDER
    ]
    return {
        "status": status,
        "reference": reference,
        "progress": {
            "filled": sum(1 for field in fields if field["filled"]),
            "total": len(fields),
        },
        "fields": fields,
    }
