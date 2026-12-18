from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import LLMError
from app.core.logging import get_logger
from app.core.privacy import redact_pii
from app.models.schemas.conversation import (
    ConversationSummarySchema,
    EmailDraftSchema,
)
from app.services.llm_service import get_llm_service

logger = get_logger(__name__)

SUMMARY_PROMPT = """Tu es un assistant administratif de l'ARS Tunisie.
Génère un résumé structuré de cette conversation de support et un brouillon d'email professionnel.

RETOURNE UNIQUEMENT un JSON valide avec cette structure exacte:
{
  "summary": {
    "assure_identifiant": "string",
    "canal": "CHAT_WEB|VOIP",
    "motif_principal": "string",
    "motifs_secondaires": [],
    "actions_effectuees": [],
    "resultat": "RESOLU|ESCALADE|ABANDONNE",
    "ticket_reference": "string|null",
    "points_attention": [],
    "sentiment_final": "SATISFAIT|NEUTRE|INSATISFAIT"
  },
  "email": {
    "subject": "string",
    "to": ["service-reclamations@ars.tn"],
    "cc": [],
    "body": "string (email professionnel en français)",
    "actions_requises": []
  }
}"""


def _extract_json_object(raw: str) -> dict[str, Any]:
    start = raw.find("{")
    if start < 0:
        raise ValueError("No JSON object in LLM summary response")
    value, _ = json.JSONDecoder().raw_decode(raw[start:])
    if not isinstance(value, dict):
        raise ValueError("LLM summary response must be a JSON object")
    return value


def _parse_summary(
    payload: dict[str, Any], session: dict[str, Any], result: str
) -> dict[str, Any]:
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("LLM summary response has no summary object")
    normalized = {
        **summary,
        "assure_identifiant": session.get("assure_cin")
        or session.get("assure_id")
        or "Non communiqué",
        "date_heure": datetime.now(UTC),
        "canal": session.get("channel", "CHAT_WEB"),
        "resultat": result,
        "ticket_reference": session.get("ticket_id"),
        "sentiment_final": session.get("sentiment_label", "NEUTRE"),
    }
    return ConversationSummarySchema.model_validate(normalized).model_dump(mode="json")


def _parse_email_draft(payload: dict[str, Any]) -> dict[str, Any]:
    email = payload.get("email")
    if not isinstance(email, dict):
        raise ValueError("LLM summary response has no email object")
    now = datetime.now(UTC)
    normalized = {
        **email,
        "generated_at": now,
        "validated": False,
        "validated_by": None,
        "sent_at": None,
    }
    return EmailDraftSchema.model_validate(normalized).model_dump(mode="json")


async def generate_summary_and_email(
    conversation_id: str,
    session: dict[str, Any],
    result: str,
) -> dict[str, Any]:
    """Generate structured summary and email draft, then persist to DB."""
    import uuid

    from app.db.repositories.conversation_repo import ConversationRepository
    from app.db.session import AsyncSessionLocal

    # Build transcript
    transcript = "\n".join(
        f"[{m['role'].upper()}]: {redact_pii(m['content'])}"
        for m in session.get("transcript", [])
    )

    context = f"""
Conversation ID: {conversation_id}
Assuré: déclaré dans la conversation (non vérifié)
Canal: {session.get('channel', 'CHAT_WEB')}
Résultat: {result}
Ticket créé: {session.get('ticket_id', 'Non')}
---
TRANSCRIPT:
{transcript}
"""

    summary: dict[str, Any] | None = None
    email: dict[str, Any] | None = None
    try:
        llm_result = await get_llm_service().complete(
            [{"role": "user", "content": context}],
            system=SUMMARY_PROMPT,
            temperature=0.2,
            max_tokens=1500,
        )
        data = _extract_json_object(llm_result.text)
    except LLMError as exc:
        logger.error(
            "summary_generation_failed",
            error=type(exc).__name__,
            conversation_id=conversation_id,
        )
        data = {}
    except ValueError as exc:
        logger.warning(
            "summary_response_invalid",
            error=str(exc),
            conversation_id=conversation_id,
        )
        data = {}

    if data:
        try:
            summary = _parse_summary(data, session, result)
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "summary_validation_failed",
                error=type(exc).__name__,
                conversation_id=conversation_id,
            )
        try:
            email = _parse_email_draft(data)
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "email_draft_validation_failed",
                error=type(exc).__name__,
                conversation_id=conversation_id,
            )

    async with AsyncSessionLocal() as db:
        repo = ConversationRepository(db)
        await repo.close(
            conv_id=uuid.UUID(conversation_id),
            status={"ESCALADE": "ESCALATED", "ABANDONNE": "ABANDONED"}.get(
                result, "RESOLVED"
            ),
            escalation_reason=session.get("escalation_reason"),
            summary=summary,
            email_draft=email,
            ticket_id=session.get("ticket_id"),
        )
        await db.commit()

    logger.info(
        "conversation_post_process_completed",
        conversation_id=conversation_id,
        summary_available=summary is not None,
        email_draft_available=email is not None,
    )
    return {"summary": summary, "email": email}
