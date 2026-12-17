from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest

from app.db.repositories.ticket_repo import SavedTicket
from app.services.agent_tools import (
    ToolContext,
    execute_tool,
    is_affirmative_confirmation,
    mark_ticket_confirmation,
    missing_fields,
)

ALL = {
    "societe": "Société Tunisienne d'Électricité",
    "adherent_nom": "Ahmed Ben Salah",
    "cin": "12 345 678",
    "matricule": "ab 12-345",
    "numero_bs": "BS-2026/0042",
    "objet": "Remboursement non reçu pour une couronne dentaire.",
}


@pytest.fixture
def ctx() -> ToolContext:
    intake = AsyncMock()
    intake.save.return_value = SavedTicket(
        id=uuid.uuid4(), reference="TKT-000042", status="BROUILLON"
    )
    session = {
        "user_turns": 1,
        "language": "fr",
        "channel": "CHAT_WEB",
        "ticket_id": None,
        "ticket_draft": None,
        "ticket_confirm": None,
    }
    return ToolContext(
        session=session,
        conversation_id="c1",
        rag=AsyncMock(),
        intake=intake,
    )


async def test_partial_info_is_saved_immediately(ctx: ToolContext) -> None:
    output, error = await execute_tool("update_ticket_info", {"societe": "ACME"}, ctx)
    assert not error and output["status"] == "collecting"
    assert output["saved"] == ["societe"]
    assert output["missing"] == [
        "adherent_nom",
        "cin",
        "matricule",
        "numero_bs",
        "objet",
    ]
    ctx.intake.save.assert_awaited_once()
    assert ctx.intake.save.await_args.args[1]["societe"] == "ACME"
    assert ctx.intake.save.await_args.kwargs["finalize"] is False


async def test_phone_caller_id_is_saved_without_becoming_a_required_field(
    ctx: ToolContext,
) -> None:
    ctx.caller_phone = "+21670123456"

    output, error = await execute_tool("update_ticket_info", {"societe": "ACME"}, ctx)

    assert not error
    assert "telephone" not in output["missing"]
    assert "telephone" not in ctx.session["ticket_draft"]
    assert ctx.intake.save.await_args.args[1]["telephone"] == "+21670123456"


async def test_complete_ticket_normalizes_and_reads_back(ctx: ToolContext) -> None:
    output, error = await execute_tool("update_ticket_info", ALL, ctx)

    assert not error
    assert output["status"] == "awaiting_confirmation"
    assert output["missing"] == []
    draft = ctx.session["ticket_draft"]
    assert draft["cin"] == "12345678"
    assert draft["matricule"] == "AB12-345"
    read_back = output["read_back"]
    assert read_back["cin_chiffre_par_chiffre"] == "1 2 3 4 5 6 7 8"
    assert read_back["matricule_caractere_par_caractere"] == "A B 1 2 tiret 3 4 5"
    assert read_back["numero_bulletin_caractere_par_caractere"] == (
        "B S tiret 2 0 2 6 barre oblique 0 0 4 2"
    )


@pytest.mark.parametrize("cin", ["1234567", "123456789", "abcdefgh", ""])
async def test_invalid_cin_is_rejected_without_persistence(ctx: ToolContext, cin: str) -> None:
    output, error = await execute_tool("update_ticket_info", {"cin": cin}, ctx)

    assert not error
    assert output["rejected"][0]["field"] == "cin"
    assert ctx.session["ticket_draft"] is None
    ctx.intake.save.assert_not_awaited()


async def test_arabic_indic_digits_are_accepted_for_cin(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", {"cin": "١٢٣٤٥٦٧٨"}, ctx)
    assert ctx.session["ticket_draft"]["cin"] == "12345678"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ab 12-345", "AB12-345"),
        ("12/345", "12/345"),
        ("A–12", "A-12"),
        ("  x9y8 ", "X9Y8"),
        ("ع12", "ع12"),
    ],
)
async def test_matricule_accepts_letters_digits_and_separators(
    ctx: ToolContext, raw: str, expected: str
) -> None:
    await execute_tool("update_ticket_info", {"matricule": raw}, ctx)
    assert ctx.session["ticket_draft"]["matricule"] == expected


@pytest.mark.parametrize("raw", ["", "A" * 41, "-A"])
async def test_matricule_rejects_empty_overlong_or_control_values(
    ctx: ToolContext, raw: str
) -> None:
    output, _ = await execute_tool("update_ticket_info", {"matricule": raw}, ctx)
    assert output["rejected"][0]["field"] == "matricule"


async def test_free_text_fields_allow_punctuation_and_normalize_arabic_digits(
    ctx: ToolContext,
) -> None:
    await execute_tool(
        "update_ticket_info",
        {"societe": "STEG & Fils #3\x00", "numero_bs": "١٢٣-ع/45"},
        ctx,
    )
    draft = ctx.session["ticket_draft"]
    assert draft["societe"] == "STEG & Fils #3"
    assert draft["numero_bs"] == "123-ع/45"


async def test_extra_fields_are_stored_and_invalid_keys_rejected(
    ctx: ToolContext,
) -> None:
    output, _ = await execute_tool(
        "update_ticket_info",
        {"extra": {"telephone": "+216 20 123 456", "Bad Key": "x", "cin": "1"}},
        ctx,
    )
    assert ctx.session["ticket_draft"]["extra"] == {"telephone": "+216 20 123 456"}
    assert {item["field"] for item in output["rejected"]} == {
        "extra.bad key",
        "extra.cin",
    }


async def test_no_information_is_an_error(ctx: ToolContext) -> None:
    _, error = await execute_tool("update_ticket_info", {}, ctx)
    assert error


async def test_partial_save_failure_is_reported_and_retryable(
    ctx: ToolContext,
) -> None:
    ctx.intake.save.side_effect = RuntimeError("sensitive database detail")

    output, error = await execute_tool("update_ticket_info", {"societe": "ACME"}, ctx)

    assert error
    assert output["persistence"] == "failed"
    assert ctx.session["ticket_draft"]["societe"] == "ACME"


async def test_submit_refused_in_same_turn_as_completion(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)

    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert error and "confirmation" in output["error"]
    assert not any(call.kwargs.get("finalize") for call in ctx.intake.save.await_args_list)


async def test_submit_after_later_confirmation_turn_finalizes(
    ctx: ToolContext,
) -> None:
    ctx.caller_phone = "+21670123456"
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] += 1
    mark_ticket_confirmation(ctx.session, "Oui, c'est bon !")
    saved_summary = dict(ctx.session["ticket_draft"])

    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert not error and output["reference"] == "TKT-000042"
    assert ctx.intake.save.await_args.kwargs["finalize"] is True
    assert ctx.intake.save.await_args.args[1]["telephone"] == "+21670123456"
    assert ctx.session["ticket_id"] == "TKT-000042"
    assert ctx.session["ticket_summary"] == saved_summary
    assert "telephone" not in saved_summary
    assert ctx.session["ticket_draft"] is None
    assert ctx.session["ticket_confirm"] is None


async def test_submit_requires_explicit_affirmation(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] += 1

    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert error and "confirmation" in output["error"]
    assert not any(call.kwargs.get("finalize") for call in ctx.intake.save.await_args_list)


@pytest.mark.parametrize(
    "text",
    [
        "Oui",
        "oui c'est bon",
        "Ey behi",
        "iyeh sa7i7",
        "نعم صحيح",
        "باهي",
        "ok parfait merci",
        "إي",
    ],
)
def test_affirmations_in_french_arabizi_and_arabic(text: str) -> None:
    assert is_affirmative_confirmation(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "non",
        "oui mais le CIN est faux",
        "behi ama el matricule ghalet",
        "ey 12345678",
        "pas du tout",
        "oui oui oui oui oui oui oui oui oui",
    ],
)
def test_corrections_and_long_messages_are_not_affirmations(text: str) -> None:
    assert not is_affirmative_confirmation(text)


async def test_affirmation_expires_after_a_different_turn(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] = 2
    mark_ticket_confirmation(ctx.session, "oui")
    ctx.session["user_turns"] = 3
    mark_ticket_confirmation(ctx.session, "merci")

    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert error and "confirmation" in output["error"]


async def test_resaving_unchanged_fields_keeps_current_affirmation(
    ctx: ToolContext,
) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] = 2
    mark_ticket_confirmation(ctx.session, "oui")
    await execute_tool("update_ticket_info", ALL, ctx)

    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert not error and output["reference"] == "TKT-000042"


async def test_correction_rearms_confirmation_gate(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] = 2
    await execute_tool("update_ticket_info", {"cin": "87654321"}, ctx)

    output, error = await execute_tool("submit_ticket", {}, ctx)
    assert error and "confirmation" in output["error"]

    ctx.session["user_turns"] = 3
    mark_ticket_confirmation(ctx.session, "oui")
    output, error = await execute_tool("submit_ticket", {}, ctx)
    assert not error and output["reference"] == "TKT-000042"


async def test_rejected_correction_disarms_confirmation(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] = 2
    await execute_tool("update_ticket_info", {"cin": "123"}, ctx)
    ctx.session["user_turns"] = 3

    output, error = await execute_tool("submit_ticket", {}, ctx)
    assert error and "confirmation" in output["error"]


async def test_submit_requires_all_fields(ctx: ToolContext) -> None:
    await execute_tool("update_ticket_info", {"societe": "ACME"}, ctx)
    ctx.session["user_turns"] += 1

    output, error = await execute_tool("submit_ticket", {}, ctx)
    assert error and "adherent_nom" in output["error"]


async def test_submit_without_draft(ctx: ToolContext) -> None:
    _, error = await execute_tool("submit_ticket", {}, ctx)
    assert error


async def test_finalize_failure_is_reported_without_marking_ticket_created(
    ctx: ToolContext,
) -> None:
    await execute_tool("update_ticket_info", ALL, ctx)
    ctx.session["user_turns"] += 1
    mark_ticket_confirmation(ctx.session, "oui")
    ctx.intake.save.side_effect = RuntimeError("database unavailable")

    output, error = await execute_tool("submit_ticket", {}, ctx)
    assert error and "impossible" in output["error"]
    assert ctx.session["ticket_id"] is None


async def test_submit_is_idempotent_once_created(ctx: ToolContext) -> None:
    ctx.session["ticket_id"] = "TKT-000007"
    output, error = await execute_tool("submit_ticket", {}, ctx)

    assert not error and output["reference"] == "TKT-000007"
    ctx.intake.save.assert_not_awaited()


async def test_no_updates_after_ticket_creation(ctx: ToolContext) -> None:
    ctx.session["ticket_id"] = "TKT-000007"
    _, error = await execute_tool("update_ticket_info", {"societe": "ACME"}, ctx)
    assert error


def test_missing_fields_follow_collection_order() -> None:
    assert missing_fields({"cin": "12345678"}) == [
        "societe",
        "adherent_nom",
        "matricule",
        "numero_bs",
        "objet",
    ]


async def test_request_human_agent_flags_session(ctx: ToolContext) -> None:
    output, _ = await execute_tool("request_human_agent", {"reason": "colère"}, ctx)
    assert output["status"] == "transfer_initiated"
    assert ctx.session["escalation_requested"] == "colère"
