"""Build a PLS file from validated IPA entries; upload only when explicitly asked."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from app.core.config import settings
from app.services.pronunciation import build_pls, get_lexicon

DEFAULT_OUTPUT = Path("pronunciation_out/tunisian.pls")


async def _upload(path: Path, content: bytes, name: str) -> int:
    if not settings.ELEVENLABS_API_KEY:
        print("FAIL: ELEVENLABS_API_KEY is empty in .env")
        return 1

    url = f"{settings.ELEVENLABS_BASE_URL.rstrip('/')}/v1/pronunciation-dictionaries/add-from-file"
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            url,
            headers={"xi-api-key": settings.ELEVENLABS_API_KEY},
            data={
                "name": name,
                "description": "Validated Tunisian Arabic IPA pronunciations",
            },
            files={"file": (path.name, content, "application/pls+xml")},
        )
    if response.status_code != 200:
        print(
            f"FAIL uploading pronunciation dictionary: HTTP {response.status_code}: "
            f"{response.text[:300]}"
        )
        return 1

    result = response.json()
    dictionary_id = result.get("id")
    version_id = result.get("version_id")
    if not isinstance(dictionary_id, str) or not isinstance(version_id, str):
        print("FAIL: upload response did not contain dictionary id and version_id")
        return 1
    print(f"Dictionary ID: {dictionary_id}")
    print(f"Dictionary version: {version_id}")
    print("Set both ELEVENLABS_PRONUNCIATION_DICT_* values in backend/.env to enable it.")
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--name", default="ars-tunisian-pronunciation")
    args = parser.parse_args()

    try:
        content = build_pls(get_lexicon())
    except ValueError as exc:
        print(f"FAIL: {exc}")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(content)
    print(f"PLS -> {args.output.resolve()}")
    if not args.upload:
        print("Not uploaded. Pass --upload to create a dictionary in ElevenLabs.")
        return 0
    if not args.name.strip():
        print("FAIL: --name must not be empty")
        return 1
    return await _upload(args.output, content, args.name.strip())


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
