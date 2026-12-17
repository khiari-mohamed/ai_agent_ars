from __future__ import annotations

from app.services.orchestrator import ConvState, Orchestrator
from app.services.reply import Reply
from app.services.ticket_card import build_ticket_card

FIELDS = {
    "societe": "Demo ARS",
    "adherent_nom": "Sana Test",
    "cin": "87654321",
    "matricule": "FR-TEST-2",
    "numero_bs": "BS-FR-001",
    "objet": "Remboursement",
}


def test_card_tracks_draft_confirmation_and_created_state() -> None:
    session = {
        "ticket_draft": {"societe": FIELDS["societe"], "cin": FIELDS["cin"]},
        "ticket_confirm": None,
        "ticket_id": None,
    }

    collecting = build_ticket_card(session)
    assert collecting is not None
    assert collecting["status"] == "collecting"
    assert collecting["progress"] == {"filled": 2, "total": 6}
    assert [field["key"] for field in collecting["fields"]] == list(FIELDS)
    assert collecting["fields"][1]["value"] is None

    session["ticket_confirm"] = {"turn": 3}
    confirming = build_ticket_card(session)
    assert confirming is not None
    assert confirming["status"] == "confirming"
    assert confirming["fields"][2]["value"] == "87654321"

    session.update(
        ticket_id="TKT-000004",
        ticket_draft=None,
        ticket_summary=FIELDS,
    )
    created = build_ticket_card(session)
    assert created is not None
    assert created["status"] == "created"
    assert created["reference"] == "TKT-000004"
    assert created["fields"][2]["value"] == "•••• 4321"


def test_card_is_absent_without_a_draft_or_created_ticket() -> None:
    assert build_ticket_card({"ticket_draft": None, "ticket_id": None}) is None


def test_confirming_display_is_short_without_changing_spoken_text() -> None:
    reply = Reply("fr", "Model repeats all six saved values.", "Spoken read-back.")
    session = {
        "state": ConvState.ACTIVE.value,
        "ticket_draft": FIELDS,
        "ticket_confirm": {"turn": 3},
        "ticket_id": None,
        "darija_script": "arabizi",
        "sentiment_score": 0.0,
        "sentiment_label": "NEUTRE",
    }

    result = Orchestrator._result(reply, session)

    assert result["text"] == "Merci de vérifier la fiche ci-dessous et de confirmer."
    assert result["tts_text"] == "Spoken read-back."
    assert result["ticket_card"]["status"] == "confirming"


def test_created_display_uses_plain_saved_reference() -> None:
    reply = Reply("fr", "A model-written ticket recap.", "Spoken reference.")
    session = {
        "state": ConvState.ACTIVE.value,
        "ticket_draft": None,
        "ticket_confirm": None,
        "ticket_id": "TKT-000004",
        "ticket_summary": FIELDS,
        "darija_script": "arabizi",
        "sentiment_score": 0.0,
        "sentiment_label": "NEUTRE",
    }

    result = Orchestrator._result(reply, session)

    assert result["text"] == "Votre réclamation est enregistrée. Référence TKT-000004."
    assert result["tts_text"] == "Spoken reference."
    assert result["ticket_card"]["fields"][2]["value"] == "•••• 4321"
