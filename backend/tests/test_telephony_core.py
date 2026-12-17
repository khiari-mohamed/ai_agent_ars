import asyncio
import uuid

import numpy as np

from app.telephony.audio import (
    FRAME_BYTES,
    Decimate2,
    Endpointer,
    to_int16,
    upsample_8k_to_16k,
)
from app.telephony.audiosocket import (
    T_AUDIO,
    T_HANGUP,
    T_UUID,
    AudioSocketServer,
    encode_frame,
    read_frame,
)


def _tone(sr, secs, hz=440, amp=8000):
    t = np.arange(int(sr * secs)) / sr
    return to_int16(amp * np.sin(2 * np.pi * hz * t))


def test_frame_encoding():
    f = encode_frame(T_AUDIO, b"\x01\x02")
    assert f == b"\x10\x00\x02\x01\x02"


def test_resample_lengths_across_odd_byte_chunks():
    pcm8 = _tone(8000, 1.0)
    assert abs(len(upsample_8k_to_16k(pcm8)) // 2 - 16000) <= 2
    d = Decimate2()
    out = b"".join(
        d.process(c) for c in [_tone(16000, 0.5)[i : i + 3201] for i in range(0, 16000, 3201)]
    )
    assert abs(len(out) // 2 - 4000) <= 4


def test_endpointer_detects_utterance():
    ep = Endpointer()
    silence = b"\x00" * FRAME_BYTES
    tone = _tone(8000, 0.02)
    events = []
    for _ in range(20):
        events += ep.feed(silence)
    for _ in range(50):  # 1 s speech
        events += ep.feed(tone)
    for _ in range(40):  # 800 ms silence
        events += ep.feed(silence)
    kinds = [e[0] for e in events]
    assert kinds == ["start", "end"]
    assert len(events[-1][1]) > 50 * FRAME_BYTES


def test_endpointer_ignores_blip():
    ep = Endpointer()
    silence = b"\x00" * FRAME_BYTES
    tone = _tone(8000, 0.02)
    ev = []
    for _ in range(20):
        ev += ep.feed(silence)
    for _ in range(5):
        ev += ep.feed(tone)
    for _ in range(50):
        ev += ep.feed(silence)
    assert [e[0] for e in ev] in ([], ["start", "abort"])


def test_server_shutdown_hangs_up_active_call():
    async def go():
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(conn):
            started.set()
            await release.wait()

        server = AudioSocketServer(handler, host="127.0.0.1", port=0, max_calls=1)
        await server.start()
        port = server._server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(encode_frame(T_UUID, uuid.uuid4().bytes))
        await writer.drain()
        await asyncio.wait_for(started.wait(), timeout=1)
        assert len(server.active) == 1

        try:
            received_hangup = asyncio.create_task(read_frame(reader))
            await asyncio.wait_for(server.stop(), timeout=2)
            kind, payload = await asyncio.wait_for(received_hangup, timeout=1)
            assert (kind, payload) == (T_HANGUP, b"")
        finally:
            release.set()
            writer.close()
            await writer.wait_closed()

        for _ in range(20):
            if not server.active:
                break
            await asyncio.sleep(0.01)
        assert not server.active

    asyncio.run(go())
