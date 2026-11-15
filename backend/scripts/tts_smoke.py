from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx

from app.core.config import settings

SAMPLES = {
    "fr": "Bonjour, je suis l'assistante virtuelle d'ARS Tunisie. Comment puis-je vous aider ?",
    "tn": "Aaslema, ena el mosa3da el virtuelle mta3 ARS Tunisie. Kifech nنجم نعاونك ؟",
}


async def main() -> int:
    key = settings.ELEVENLABS_API_KEY
    voice = settings.ELEVENLABS_VOICE_ID
    if not key or not voice:
        print("FAIL: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is empty in .env")
        return 1

    base = settings.ELEVENLABS_BASE_URL.rstrip("/")
    headers = {"xi-api-key": key}
    out_dir = Path("tts_smoke_out")
    out_dir.mkdir(exist_ok=True)
    fmt = settings.ELEVENLABS_OUTPUT_FORMAT
    ext = "mp3" if fmt.startswith("mp3") else "pcm" if fmt.startswith("pcm") else "bin"

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(f"{base}/v1/voices/{voice}", headers=headers)
        print("voice lookup:", response.status_code)
        if response.status_code != 200:
            print("FAIL:", response.text[:300])
            return 1
        info = response.json()
        print("name:", info.get("name"), "| category:", info.get("category"))
        print("fine_tuning:", (info.get("fine_tuning") or {}).get("state"))

        for language, text in SAMPLES.items():
            response = await client.post(
                f"{base}/v1/text-to-speech/{voice}",
                params={"output_format": fmt},
                headers=headers,
                json={"text": text, "model_id": settings.ELEVENLABS_MODEL_ID},
            )
            print(f"tts {language}:", response.status_code, f"{len(response.content)} bytes")
            if response.status_code != 200:
                print("FAIL:", response.text[:300])
                return 1
            (out_dir / f"{language}.{ext}").write_bytes(response.content)

    print("OK ->", out_dir.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
