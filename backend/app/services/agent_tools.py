from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from app.core.config import settings
from app.core.logging import get_logger
from app.services.rag_service import RAGService

if TYPE_CHECKING:
    from app.db.repositories.ticket_repo import SavedTicket

logger = get_logger(__name__)


_APOSTROPHE_TABLE = str.maketrans({"\u2019": "'", "\u2018": "'", "`": "'", "\u00b4": "'"})
_PREPOSITION_SUR = re.compile(
    r"\bsur\s+(?:le|la|les|l|mon|ma|mes|ton|ta|un|une|ce|cette|ces|cin|bs|"
    r"matricule|fiche|demande|dossier|formulaire)\b"
)


def is_affirmative_confirmation(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text.translate(_APOSTROPHE_TABLE)).casefold()
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFD", normalized)
        if unicodedata.category(char) != "Mn"
    )
    if re.search(
        r"\b(ma\s+fama\s+hata\s+ghalta|ey\s+ma\s+fama\s+hata\s+ghalta)\b",
        normalized,
    ):
        return True
    if re.search(r"\bpas\s+(?:tout\s+a\s+fait|vraiment|exact|correct)\b", normalized):
        return False
    if re.search(
        r"\b(?:c'est\s+bon|bien\s+s(?:u|û)r|tout\s+est\s+bon|tout\s+a\s+fait|"
        r"oui\s+c'est\s+correct|c'est\s+(?:ca|exact|correct)|s(?:u|û)rement|pas\s+de\s+souci)\b",
        normalized,
    ):
        return True
    if re.search(
        r"\b(?:corrigez|corriger|changez|changer|modifiez|modifier|ajoutez|ajouter|"
        r"rectifiez|rectifier|mais|erreur|faux)\b",
        normalized,
    ) or _PREPOSITION_SUR.search(normalized):
        return False
    tokens = re.findall(r"[^\W_]+", normalized)
    if not tokens or len(tokens) > _MAX_AFFIRMATION_TOKENS:
        return False
    if any(token in _NEGATIVE_TOKENS for token in tokens):
        return False
    if all(token in _AFFIRMATIVE_TOKENS for token in tokens):
        return True
    if re.search(r"\d", text):
        return False
    return any(token in _AFFIRMATIVE_TOKENS for token in tokens)


def mark_ticket_confirmation(session: dict[str, Any], text: str) -> None:
    confirmation = session.get("ticket_confirm")
    if not confirmation:
        return
    confirmation.pop("affirmed_turn", None)
    if (
        confirmation.get("turn", session["user_turns"]) < session["user_turns"]
        and is_affirmative_confirmation(text)
    ):
        confirmation["affirmed_turn"] = session["user_turns"]


def set_structured_ticket_action(session: dict[str, Any], action: str) -> None:
    confirmation = session.get("ticket_confirm")
    if action == "confirm" and confirmation:
        confirmation["affirmed_turn"] = session["user_turns"]
        confirmation["method"] = "structured"
    elif action == "correct" and confirmation:
        confirmation["correcting"] = True
        confirmation.pop("affirmed_turn", None)


FIELD_ORDER = ("societe", "adherent_nom", "cin", "matricule", "numero_bs", "objet")
_TEXT_LIMITS = {
    "societe": (2, 200),
    "adherent_nom": (2, 200),
    "numero_bs": (1, 60),
    "objet": (3, 2000),
}
_CIN_RE = re.compile(r"^[0-9]{8}$")
_MATRICULE_RE = re.compile(r"^[^\W_][\w./-]{0,39}$", re.UNICODE)
_EXTRA_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_MAX_EXTRA_KEYS = 20
_AFFIRMATIVE_TOKENS = frozenset(
    {
        "oui",
        "ouais",
        "c'est",
        "yes",
        "validé",
        "valide",
        "aywa",
        "iya",
        "ie",
        "ok",
        "okay",
        "accord",
        "confirme",
        "exact",
        "exactement",
        "correct",
        "parfait",
        "ey",
        "eyh",
        "iyeh",
        "iyyeh",
        "ih",
        "ayh",
        "behi",
        "bahi",
        "nam",
        "naam",
        "n3am",
        "na3am",
        "sahih",
        "sa7i7",
        "s7i7",
        "sa7ih",
        "tamam",
        "tamem",
        "mrigel",
        "mrigl",
        "akid",
        "اي",
        "إي",
        "ايه",
        "إيه",
        "ايوه",
        "iyah",
        "iyya",
        "نعم",
        "باهي",
        "صحيح",
        "موافق",
        "اكيد",
        "أكيد",
        "تمام",
        "مريقل",
    }
)
_NEGATIVE_TOKENS = frozenset(
    {
        "non",
        "pas",
        "faux",
        "fausse",
        "erreur",
        "incorrect",
        "mauvais",
        "mauvaise",
        "mais",
        "sauf",
        "attendez",
        "attends",
        "corriger",
        "modifier",
        "changer",
        "rectifier",
        "mouch",
        "mch",
        "mahouch",
        "ghalet",
        "ghalat",
        "ghalta",
        "8alet",
        "لا",
        "ما",
        "موش",
        "مش",
        "غلط",
        "لكن",
        "ولكن",
    }
)
_MAX_AFFIRMATION_TOKENS = 8
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DASHES = {ord(ch): "-" for ch in "‐‑‒–—―−"}
_SPOKEN = {
    "-": "tiret",
    "/": "barre oblique",
    ".": "point",
    "_": "tiret bas",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_knowledge_base",
        "description": (
            "Cherche dans la base de connaissances ARS (cas de réclamations et réponses "
            "officielles). "
            "À utiliser pour une nouvelle question ou un sujet différent du CONTEXTE."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Question reformulée en une phrase"}
            },
            "required": ["query"],
        },
    },
    {
        "name": "update_ticket_info",
        "description": (
            "Enregistre IMMÉDIATEMENT les informations de réclamation données ou corrigées "
            "par l'assuré (un ou plusieurs champs à la fois). Appelle-le dès qu'une information "
            "est donnée, sans attendre les autres. Ne transmets que les valeurs données par "
            "l'assuré, jamais une valeur devinée. Renvoie les champs manquants, rejetés et, "
            "quand tout est rempli, les valeurs à relire. "
            "Il faut ensuite la confirmation explicite de l'assuré puis submit_ticket."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "societe": {"type": "string", "description": "Nom de la société de l'adhérent"},
                "adherent_nom": {"type": "string", "description": "Nom complet de l'adhérent"},
                "cin": {"type": "string", "description": "CIN tunisienne, exactement 8 chiffres"},
                "matricule": {
                    "type": "string",
                    "description": "Matricule de l'adhérent (lettres, chiffres et séparateurs)",
                },
                "numero_bs": {
                    "type": "string",
                    "description": "Numéro du bulletin de soins",
                },
                "objet": {
                    "type": "string",
                    "description": "Objet de la réclamation, résumé fidèle en français",
                },
                "extra": {
                    "type": "object",
                    "description": (
                        "Autres informations utiles données spontanément, avec des clés "
                        "en minuscules_avec_underscore et des valeurs texte."
                    ),
                    "additionalProperties": {"type": "string"},
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "submit_ticket",
        "description": (
            "Finalise le ticket local. Appelle UNIQUEMENT après la confirmation explicite "
            "des valeurs par l'assuré dans un message ultérieur."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "request_human_agent",
        "description": "Transfère la conversation à un conseiller humain.",
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
            "required": ["reason"],
        },
    },
    {
        "name": "classify_ticket_action",
        "description": (
            "Classifie uniquement la réponse de l'assuré concernant la fiche ticket "
            "comme confirm, correct ou unclear."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["confirm", "correct", "unclear"],
                }
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
]


class TicketSink(Protocol):
    async def save(
        self,
        conversation_id: str,
        info: Mapping[str, Any],
        *,
        channel: str,
        language: str,
        finalize: bool = False,
    ) -> SavedTicket | None: ...


@dataclass(slots=True)
class ToolContext:
    session: dict[str, Any]
    conversation_id: str
    rag: RAGService
    intake: TicketSink
    caller_phone: str | None = None


def spell_digits(value: str) -> str:
    return " ".join(value)


def spell_characters(value: str) -> str:
    return " ".join(_SPOKEN.get(char, char) for char in value if not char.isspace())


def missing_fields(info: Mapping[str, Any]) -> list[str]:
    return [field for field in FIELD_ORDER if not info.get(field)]


def _with_caller_phone(info: Mapping[str, Any], caller_phone: str | None) -> dict[str, Any]:
    result = dict(info)
    if caller_phone and not result.get("telephone"):
        result["telephone"] = caller_phone
    return result


def _clean_text(
    value: Any, *, min_len: int, max_len: int
) -> tuple[str | None, str | None]:
    if value is None:
        return None, "valeur vide"
    chars: list[str] = []
    for char in unicodedata.normalize("NFC", str(value)):
        category = unicodedata.category(char)
        if category == "Cf":
            continue
        chars.append(" " if category in ("Cc", "Cs", "Co", "Cn") else char)
    text = " ".join("".join(chars).split())
    if not any(char.isalnum() for char in text):
        return None, "valeur vide"
    if len(text) < min_len:
        return None, "trop court"
    if len(text) > max_len:
        return None, f"trop long ({max_len} caractères maximum)"
    return text, None


def _normalize_field(field: str, raw: Any) -> tuple[str | None, str | None]:
    if field == "cin":
        cin = re.sub(r"[\s.\-]", "", str(raw or "").translate(_DIGITS))
        if _CIN_RE.fullmatch(cin):
            return cin, None
        return None, "8 chiffres requis, redemander à l'assuré"
    if field == "matricule":
        value = unicodedata.normalize("NFC", str(raw or ""))
        value = value.translate(_DIGITS).translate(_DASHES)
        matricule = re.sub(r"\s+", "", value).upper()
        if _MATRICULE_RE.fullmatch(matricule):
            return matricule, None
        return (
            None,
            "lettres, chiffres et séparateurs autorisés uniquement, redemander",
        )
    min_len, max_len = _TEXT_LIMITS[field]
    value = raw.translate(_DIGITS) if field == "numero_bs" and isinstance(raw, str) else raw
    return _clean_text(value, min_len=min_len, max_len=max_len)


def _merge_extra(
    raw: Any, current: Mapping[str, str]
) -> tuple[dict[str, str], list[dict[str, str]], bool]:
    if not isinstance(raw, Mapping):
        return dict(current), [{"field": "extra", "error": "objet clé/valeur attendu"}], False
    merged = dict(current)
    rejected: list[dict[str, str]] = []
    accepted = False
    for key, value in raw.items():
        name = str(key).strip().lower()
        if not _EXTRA_KEY_RE.fullmatch(name) or name in FIELD_ORDER:
            rejected.append(
                {"field": f"extra.{name[:40]}", "error": "clé invalide ou réservée"}
            )
            continue
        text, problem = _clean_text(value, min_len=1, max_len=500)
        if text is None:
            rejected.append(
                {"field": f"extra.{name}", "error": problem or "valeur invalide"}
            )
            continue
        if name not in merged and len(merged) >= _MAX_EXTRA_KEYS:
            rejected.append(
                {"field": f"extra.{name}", "error": "trop de champs supplémentaires"}
            )
            continue
        merged[name] = text
        accepted = True
    return merged, rejected, accepted


async def _search(inputs: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    query = str(inputs.get("query", "")).strip()
    if not query:
        return {"error": "query vide"}
    language = ctx.session.get("language")
    response = await ctx.rag.search(
        query,
        top_k=3,
        min_score=settings.RAG_MIN_SCORE,
        language=language if language in ("fr", "tn") else None,
    )
    return {
        "found": bool(response.results),
        "results": [
            {
                "type": result.intent,
                "reclamation": result.question,
                "reponse_officielle": None if result.no_response else result.answer,
                "pertinence": result.score,
            }
            for result in response.results
        ],
    }


async def _update_ticket_info(
    inputs: dict[str, Any], ctx: ToolContext
) -> dict[str, Any]:
    session = ctx.session
    if session.get("ticket_id"):
        return {
            "error": "un ticket a déjà été créé dans cette conversation",
            "reference": session["ticket_id"],
        }

    info: dict[str, Any] = dict(session.get("ticket_draft") or {})
    saved_fields: list[str] = []
    changed_fields: list[str] = []
    rejected: list[dict[str, str]] = []
    accepted_input = False

    for field in FIELD_ORDER:
        if field not in inputs:
            continue
        value, problem = _normalize_field(field, inputs[field])
        if value is None:
            rejected.append({"field": field, "error": problem or "valeur invalide"})
            continue
        saved_fields.append(field)
        accepted_input = True
        if info.get(field) != value:
            info[field] = value
            changed_fields.append(field)

    if "extra" in inputs:
        current_extra: Mapping[str, str] = info.get("extra") or {}
        extra, extra_rejected, extra_accepted = _merge_extra(
            inputs["extra"], current_extra
        )
        rejected.extend(extra_rejected)
        accepted_input = accepted_input or extra_accepted
        if extra != dict(current_extra):
            info["extra"] = extra
            changed_fields.append("extra")

    if not accepted_input and not rejected:
        return {"error": "aucune information fournie"}

    session["ticket_draft"] = info or None
    missing = missing_fields(info)
    if rejected or missing:
        session["ticket_confirm"] = None
    elif changed_fields or not session.get("ticket_confirm"):
        session["ticket_confirm"] = {"turn": session["user_turns"]}

    if accepted_input:
        try:
            persisted = await ctx.intake.save(
                ctx.conversation_id,
                _with_caller_phone(info, ctx.caller_phone),
                channel=session.get("channel", "CHAT_WEB"),
                language=session.get("language") or "fr",
                finalize=False,
            )
        except Exception as exc:
            logger.error(
                "ticket_draft_save_failed",
                conversation_id=ctx.conversation_id,
                error=type(exc).__name__,
            )
            return {
                "error": "enregistrement temporairement indisponible; réessaie la sauvegarde",
                "persistence": "failed",
                "saved": saved_fields,
                "rejected": rejected,
                "missing": missing,
            }
        if persisted is None:
            logger.error("ticket_draft_save_failed", conversation_id=ctx.conversation_id)
            return {
                "error": "enregistrement impossible; propose un conseiller",
                "persistence": "failed",
                "saved": saved_fields,
                "rejected": rejected,
                "missing": missing,
            }

    output: dict[str, Any] = {
        "saved": saved_fields,
        "rejected": rejected,
        "missing": missing,
        "persistence": "saved" if accepted_input else "unchanged",
    }
    if session.get("ticket_confirm"):
        output["status"] = "awaiting_confirmation"
        output["read_back"] = {
            "societe": info["societe"],
            "adherent_nom": info["adherent_nom"],
            "cin_chiffre_par_chiffre": spell_digits(info["cin"]),
            "matricule_caractere_par_caractere": spell_characters(info["matricule"]),
            "numero_bulletin_caractere_par_caractere": spell_characters(
                info["numero_bs"]
            ),
            "objet": info["objet"],
        }
        output["instruction"] = (
            "Lis les valeurs à l'assuré et attends sa confirmation explicite avant submit_ticket."
        )
    else:
        output["status"] = "collecting"
        if rejected:
            output["instruction"] = (
                "Redemande poliment les champs rejetés avant de continuer."
            )
    return output


def _with_urgency(info: Mapping[str, Any], session: Mapping[str, Any]) -> dict[str, Any]:
    """Carry the conversation-level urgency flag into the ticket (it is no longer kept
    in the draft, so a conversation that only sounded urgent never creates a ticket)."""
    merged = dict(info)
    if session.get("urgency") == "URGENT":
        merged["urgency"] = "URGENT"
    return merged


async def _submit_ticket(ctx: ToolContext) -> dict[str, Any]:
    session = ctx.session
    if session.get("ticket_id"):
        return {
            "success": True,
            "reference": session["ticket_id"],
            "already_created": True,
        }
    info = session.get("ticket_draft")
    if not info:
        return {"error": "aucun ticket en cours: appelle update_ticket_info d'abord"}
    missing = missing_fields(info)
    if missing:
        return {"error": f"champs obligatoires manquants: {', '.join(missing)}"}
    confirmation = session.get("ticket_confirm")
    if (
        not confirmation
        or confirmation["turn"] >= session["user_turns"]
        or confirmation.get("affirmed_turn") != session["user_turns"]
    ):
        return {
            "error": "confirmation requise: attends la réponse de l'assuré avant de créer le ticket"
        }

    try:
        created = await ctx.intake.save(
            ctx.conversation_id,
            _with_urgency(_with_caller_phone(info, ctx.caller_phone), session),
            channel=session.get("channel", "CHAT_WEB"),
            language=session.get("language") or "fr",
            finalize=True,
        )
    except Exception as exc:
        logger.error(
            "ticket_creation_failed",
            conversation_id=ctx.conversation_id,
            error=type(exc).__name__,
        )
        return {
            "error": "enregistrement impossible",
            "action": "propose un conseiller (request_human_agent)",
        }
    if created is None:
        logger.error("ticket_creation_failed", conversation_id=ctx.conversation_id)
        return {
            "error": "enregistrement impossible",
            "action": "propose un conseiller (request_human_agent)",
        }

    session["ticket_id"] = created.reference
    session["ticket_summary"] = dict(info)
    session["ticket_draft"] = None
    session["ticket_confirm"] = None
    return {"success": True, "reference": created.reference}


async def execute_tool(
    name: str, inputs: dict[str, Any], ctx: ToolContext
) -> tuple[dict[str, Any], bool]:
    """Returns (output, is_error). Never raises: the model gets the error and adapts."""
    logger.info("tool_call", tool=name, conversation_id=ctx.conversation_id)
    try:
        if name == "search_knowledge_base":
            output = await _search(inputs, ctx)
        elif name == "update_ticket_info":
            output = await _update_ticket_info(inputs, ctx)
        elif name == "submit_ticket":
            output = await _submit_ticket(ctx)
        elif name == "request_human_agent":
            ctx.session["escalation_requested"] = str(
                inputs.get("reason", "AGENT_REQUESTED")
            )[:200]
            output = {"status": "transfer_initiated"}
        elif name == "classify_ticket_action":
            action = str(inputs.get("action", "unclear"))
            if action not in ("confirm", "correct", "unclear"):
                action = "unclear"
            set_structured_ticket_action(ctx.session, action)
            output = {"action": action}
        else:
            output = {"error": f"outil inconnu: {name}"}
    except Exception as exc:
        logger.error(
            "tool_execution_error",
            tool=name,
            error=type(exc).__name__,
        )
        return {"error": "erreur interne de l'outil"}, True
    return output, "error" in output
