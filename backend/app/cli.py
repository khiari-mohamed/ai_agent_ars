from __future__ import annotations

import argparse
import asyncio
from getpass import getpass

import pyotp
from pydantic import ValidationError

from app.core.audit import audit
from app.core.security import hash_password
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.user_repo import UserRepository
from app.db.session import AsyncSessionLocal
from app.models.schemas.user import UserCreateSchema


async def _create_first_admin(
    *, email: str, nom: str, prenom: str, password: str
) -> str:
    payload = UserCreateSchema(
        email=email,
        nom=nom,
        prenom=prenom,
        password=password,
        role="ADMIN",
    )
    async with AsyncSessionLocal() as db:
        users = await UserRepository(db).list_all()
        if any(user.active and user.role == "ADMIN" for user in users):
            raise RuntimeError("Un administrateur actif existe déjà.")
        if any(user.email.lower() == payload.email.lower() for user in users):
            raise RuntimeError("Cette adresse email existe déjà.")

        totp_secret = pyotp.random_base32()
        user = await UserRepository(db).create(
            nom=payload.nom,
            prenom=payload.prenom,
            email=str(payload.email).lower(),
            hashed_password=hash_password(payload.password),
            role="ADMIN",
            totp_secret=totp_secret,
        )
        await AuditRepository(db).write(
            audit.build_event(
                event_type="ADMIN_BOOTSTRAPPED",
                actor_type="SYSTEM",
                actor_id="cli-bootstrap",
                action="create_first_admin",
                resource=f"user:{user.id}",
                result="SUCCESS",
                ip_address="127.0.0.1",
                details={"email": user.email},
            )
        )
        await db.commit()
    return pyotp.TOTP(totp_secret).provisioning_uri(
        name=str(payload.email), issuer_name="ARS Tunisie"
    )


async def _run_create_first_admin(args: argparse.Namespace) -> int:
    password = getpass("Mot de passe administrateur: ")
    confirmation = getpass("Confirmez le mot de passe: ")
    if password != confirmation:
        print("Les mots de passe ne correspondent pas.")
        return 2
    try:
        uri = await _create_first_admin(
            email=args.email,
            nom=args.nom,
            prenom=args.prenom,
            password=password,
        )
    except (RuntimeError, ValidationError) as exc:
        print(f"Création impossible: {exc}")
        return 1
    print("Compte administrateur créé.")
    print("Scannez cette URI TOTP maintenant; elle ne sera pas réaffichée:")
    print(uri)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create_admin = commands.add_parser(
        "create-admin", help="Créer le premier administrateur avec TOTP"
    )
    create_admin.add_argument("--email", required=True)
    create_admin.add_argument("--nom", default="Admin")
    create_admin.add_argument("--prenom", default="Root")
    args = parser.parse_args()
    if args.command == "create-admin":
        return asyncio.run(_run_create_first_admin(args))
    parser.error("Commande inconnue")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
