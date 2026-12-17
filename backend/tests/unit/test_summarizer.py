from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.services.summarizer import _extract_json_object, _parse_email_draft, _parse_summary


def test_summary_metadata_comes_from_conversation_state() -> None:
    payload = {
        "summary": {
            "assure_identifiant": "invented",
            "canal": "VOIP",
            "motif_principal": "Remboursement",
            "motifs_secondaires": [],
            "actions_effectuees": ["Vérification"],
            "resultat": "ABANDONNE",
            "ticket_reference": "invented-ticket",
            "points_attention": [],
            "sentiment_final": "INSATISFAIT",
        }
    }

    summary = _parse_summary(
        payload,
        {
            "channel": "CHAT_WEB",
            "assure_cin": "12345678",
            "ticket_id": "TKT-42",
            "sentiment_label": "SATISFAIT",
        },
        "RESOLU",
    )

    assert summary["assure_identifiant"] == "12345678"
    assert summary["canal"] == "CHAT_WEB"
    assert summary["resultat"] == "RESOLU"
    assert summary["ticket_reference"] == "TKT-42"
    assert summary["sentiment_final"] == "SATISFAIT"


def test_json_extraction_handles_braces_inside_strings() -> None:
    payload = _extract_json_object(
        '```json\n{"summary": {}, "email": {"body": "code {x}"}}\n```'
    )

    assert payload["email"]["body"] == "code {x}"


def test_email_draft_rejects_invalid_addresses() -> None:
    with pytest.raises(ValidationError):
        _parse_email_draft(
            {
                "email": {
                    "subject": "Suivi",
                    "to": ["not-an-email"],
                    "cc": [],
                    "body": "Texte",
                    "actions_requises": [],
                }
            }
        )
