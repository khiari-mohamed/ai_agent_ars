"""
Drive the live WebSocket endpoints end to end, without a browser.

    python -m scripts.ws_smoke chat "Bonjour" "chnowa el wthayek el matlouba ?"
    python -m scripts.ws_smoke voice clip1.wav my_recording.m4a --save-audio out

chat   one user turn per argument; prints each assistant reply.
voice  one utterance per audio file (any container/codec PyAV can decode); prints the
       transcript, the reply, server-side stage timings and what audio came back.
Both close the conversation at the end so summary post-processing runs.
The backend must be running (default ws://127.0.0.1:8000).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

import websockets

FRAME_BYTES = 64 * 1024
TURN_TIMEOUT_S = 90.0
GRACE_S = 0.5
ORIGIN = "http://localhost:3000"


class Turn:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.audio: list[bytes] = []

    def first(self, kind: str) -> dict[str, Any] | None:
        return next((event for event in self.events if event.get("type") == kind), None)

    def data(self, kind: str) -> dict[str, Any]:
        event = self.first(kind)
        return (event or {}).get("data") or {}


async def collect(ws: Any, stop: set[str], timeout: float = TURN_TIMEOUT_S) -> Turn:
    """Read frames until a stop event arrives, then drain briefly for trailing events."""
    turn = Turn()
    deadline = time.monotonic() + timeout
    stopped = False
    while True:
        wait = GRACE_S if stopped else deadline - time.monotonic()
        try:
            if wait <= 0:
                raise TimeoutError
            raw = await asyncio.wait_for(ws.recv(), timeout=wait)
        except (TimeoutError, websockets.ConnectionClosed):
            if stopped:
                return turn
            raise
        if isinstance(raw, bytes):
            turn.audio.append(raw)
            continue
        event = json.loads(raw)
        event["at"] = time.monotonic()
        turn.events.append(event)
        if event.get("type") in stop:
            stopped = True


def report(label: str, turn: Turn, sent_at: float | None) -> None:
    print(f"\n[{label}]")
    transcript = turn.data("transcript")
    if transcript:
        print(
            f"  transcript : {transcript.get('text')}  "
            f"({transcript.get('language')}, confidence {transcript.get('languageConfidence')})"
        )
    if turn.first("no_speech"):
        print("  no_speech  : the server heard no speech")
    message = turn.data("message")
    if message:
        print(f"  reply      : {message.get('content')}")
        tts_text = message.get("ttsText")
        if tts_text and tts_text != message.get("content"):
            print(f"  tts_text   : {tts_text}")
        print(
            f"  state      : {message.get('state')}  lang={message.get('language')}  "
            f"degraded={message.get('degraded')}  escalate={message.get('shouldEscalate')}"
        )
        timings = message.get("timings") or {}
        if timings:
            print(f"  stages     : STT {timings.get('sttMs')} ms | LLM+RAG {timings.get('llmMs')} ms")
    sentiment = turn.data("sentiment")
    if sentiment:
        print(f"  sentiment  : {sentiment.get('label')} ({sentiment.get('score')})")
    for event in turn.events:
        if event.get("type") == "error":
            error = event.get("data") or {}
            print(f"  error      : {error.get('code')} - {error.get('message')}")
    end = turn.data("audio_end")
    if end:
        size_kb = sum(len(chunk) for chunk in turn.audio) // 1024
        print(
            f"  tts        : first audio {end.get('ttsFirstMs')} ms, total {end.get('totalMs')} ms, "
            f"{len(turn.audio)} frames / {size_kb} KB"
        )
    reply = turn.first("message")
    if reply and sent_at is not None:
        print(f"  client     : reply received {reply['at'] - sent_at:.2f} s after sending")
    if turn.first("conversation_closed"):
        print(f"  closed     : {turn.data('conversation_closed').get('reason')}")


def save_audio(turn: Turn, directory: Path | None, name: str) -> None:
    if directory is None or not turn.audio:
        return
    audio_format = str(turn.data("audio_start").get("format", ""))
    target = directory / f"{name}.{'mp3' if audio_format.startswith('mp3') else 'bin'}"
    target.write_bytes(b"".join(turn.audio))
    print(f"  saved      : {target}")


async def run(args: argparse.Namespace) -> int:
    voice = args.mode == "voice"
    url = f"{args.url.rstrip('/')}/ws/{args.mode}"
    opening_stop = (
        {"audio_end", "error", "conversation_closed"}
        if voice
        else {"message", "error", "conversation_closed"}
    )
    turn_stop = {"audio_end", "error", "no_speech", "conversation_closed"} if voice else opening_stop
    save_dir = Path(args.save_audio) if args.save_audio else None
    if save_dir:
        save_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    ended = False

    async with websockets.connect(url, max_size=None, origin=ORIGIN) as ws:
        try:
            opening = await collect(ws, opening_stop, timeout=20.0)
            report("opening", opening, None)
            save_audio(opening, save_dir, "opening")
        except TimeoutError:
            print("(no opening message received)")

        for number, item in enumerate(args.items, start=1):
            try:
                if voice:
                    payload = Path(item).read_bytes()
                    await ws.send(json.dumps({"type": "audio_start", "format": "container"}))
                    for offset in range(0, len(payload), FRAME_BYTES):
                        await ws.send(payload[offset : offset + FRAME_BYTES])
                    sent_at = time.monotonic()
                    await ws.send(json.dumps({"type": "end_of_speech"}))
                else:
                    sent_at = time.monotonic()
                    await ws.send(json.dumps({"type": "message", "content": item}))
                turn = await collect(ws, turn_stop)
            except (TimeoutError, websockets.ConnectionClosed) as exc:
                print(f"\n[turn {number}] {type(exc).__name__}: no complete reply")
                failures += 1
                ended = True
                break
            report(f"turn {number}: {item}", turn, sent_at)
            save_audio(turn, save_dir, f"turn{number}")
            if turn.first("message") is None:
                failures += 1
            if turn.first("conversation_closed"):
                print("  (the server ended the conversation)")
                ended = True
                break

        if not ended:
            try:
                await ws.send(json.dumps({"type": "close"}))
                closing = await collect(ws, {"conversation_closed"}, timeout=30.0)
                report("closing", closing, None)
                save_audio(closing, save_dir, "closing")
            except (TimeoutError, websockets.ConnectionClosed):
                pass
    return 1 if failures else 0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("mode", choices=("chat", "voice"))
    parser.add_argument("items", nargs="+", help="chat: texts; voice: audio files")
    parser.add_argument("--url", default="ws://127.0.0.1:8000")
    parser.add_argument("--save-audio", metavar="DIR", help="write returned TTS audio here")
    args = parser.parse_args()
    if args.mode == "voice":
        missing = [item for item in args.items if not Path(item).is_file()]
        if missing:
            sys.exit(f"Audio file(s) not found: {', '.join(missing)}")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
