import asyncio

from app.services.stt_service import Transcription
from app.telephony.handler import CallContext, PhoneCallHandler
from app.telephony.session import CallSession


def test_handler_flow_and_hangup(monkeypatch):
    async def go():
        async def no_meta(call_id):
            return {}

        monkeypatch.setattr("app.telephony.handler.registry.pop", no_meta)

        class Orch:
            def greeting(self):
                return {"tts_text": "Bonjour", "state": "GREETING"}

            async def process(self, text, *, language_hint=None):
                return {
                    "tts_text": "Merci, au revoir",
                    "state": "CLOSED",
                    "ticket_id": "TKT-000042",
                }

        class STT:
            async def transcribe_pcm16(self, pcm):
                return Transcription("salam", "tn", 0.9, 1.0, False, -0.2, 10)

        ended = []

        async def on_end(ctx):
            ended.append((ctx.finished, ctx.ticket_done))

        async def factory(call_id, meta):
            return CallContext(Orch(), None, on_end)

        async def synth(text, *, cache, previous_text, next_text):
            return b"\x01\x00" * 160

        h = PhoneCallHandler(context_factory=factory, stt=STT(), synth=synth, split=lambda t: [t])
        assert [c async for c in h.greeting("c1")]
        assert not h.should_hangup("c1")
        assert [c async for c in h.on_utterance("c1", b"\x00" * 6400)]
        assert h.should_hangup("c1")
        await h.on_call_end("c1")
        assert ended == [(True, True)] and not h.should_hangup("c1")

    asyncio.run(go())


def test_call_session_hangs_up_after_terminal_audio(monkeypatch):
    async def go():
        events: list[str] = []

        class Conn:
            call_id = "call-2"

            async def send_audio(self, frame):
                events.append("audio")

            async def hangup(self):
                events.append("hangup")

        class Handler:
            def should_hangup(self, call_id):
                return True

        async def no_wait(delay):
            return None

        monkeypatch.setattr("app.telephony.session.asyncio.sleep", no_wait)
        session = CallSession(Conn(), Handler())

        async def audio():
            yield b"\x00\x00" * 320

        await session._run_turn(audio())
        assert events == ["audio", "hangup"]

    asyncio.run(go())
