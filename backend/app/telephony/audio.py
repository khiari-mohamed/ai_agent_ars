"""Audio helpers for telephony: 8 kHz <-> 16 kHz, framing, endpointing."""
from __future__ import annotations

from collections import deque

import numpy as np

SR_TEL = 8000
SR_STT = 16000
FRAME_MS = 20
FRAME_SAMPLES = SR_TEL * FRAME_MS // 1000      # 160 samples
FRAME_BYTES = FRAME_SAMPLES * 2                # 320 bytes (slin16 mono)


def _lowpass(cutoff: float, numtaps: int) -> np.ndarray:
    """Windowed-sinc low-pass. cutoff in cycles/sample (0.5 = Nyquist)."""
    n = np.arange(numtaps) - (numtaps - 1) / 2
    h = np.sinc(2 * cutoff * n) * np.hamming(numtaps)
    return (h / h.sum()).astype(np.float32)


def to_int16(x: np.ndarray) -> bytes:
    return np.clip(np.rint(x), -32768, 32767).astype("<i2").tobytes()


def upsample_8k_to_16k(pcm8: bytes) -> bytes:
    """Whole-utterance 8k -> 16k (zero-stuff + low-pass). Not for tiny chunks."""
    x = np.frombuffer(pcm8, dtype="<i2").astype(np.float32)
    if x.size == 0:
        return b""
    up = np.zeros(x.size * 2, dtype=np.float32)
    up[::2] = x
    h = _lowpass(0.25 * 0.9, 63) * 2.0
    y = np.convolve(up, h, mode="same")
    return to_int16(y)


class Decimate2:
    """Streaming 16k -> 8k with anti-alias filter (keeps state across chunks)."""

    def __init__(self, numtaps: int = 63) -> None:
        self.h = _lowpass(0.25 * 0.9, numtaps)
        self.tail = np.zeros(numtaps - 1, dtype=np.float32)
        self.phase = 0
        self.pending_byte = b""

    def process(self, pcm16: bytes) -> bytes:
        pcm16 = self.pending_byte + pcm16
        if len(pcm16) % 2:
            self.pending_byte = pcm16[-1:]
            pcm16 = pcm16[:-1]
        else:
            self.pending_byte = b""
        if not pcm16:
            return b""
        x = np.frombuffer(pcm16, dtype="<i2").astype(np.float32)
        buf = np.concatenate([self.tail, x])
        y = np.convolve(buf, self.h, mode="valid")  # len == x.size
        self.tail = buf[-(len(self.h) - 1):]
        out = y[self.phase::2]
        self.phase = (self.phase - y.size) % 2
        return to_int16(out)


def rms_int16(frame: bytes) -> float:
    x = np.frombuffer(frame, dtype="<i2").astype(np.float32)
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(x * x)))


class Endpointer:
    """Energy-based utterance detector on 8 kHz 20 ms frames.

    feed(frame) -> list of (event, data):
      ("start", None)   speech began (use for barge-in)
      ("end", bytes)    utterance finished, 8k slin16 bytes
      ("abort", None)   too short, discarded
    """

    def __init__(
        self,
        start_frames: int = 4,        # 80 ms of speech to trigger
        end_ms: int = 700,            # silence to close the utterance
        min_utt_ms: int = 300,
        max_utt_ms: int = 15000,
        preroll_ms: int = 200,
        min_rms: float = 250.0,
        noise_factor: float = 3.0,
    ) -> None:
        self.start_frames = start_frames
        self.end_frames = end_ms // FRAME_MS
        self.min_frames = min_utt_ms // FRAME_MS
        self.max_frames = max_utt_ms // FRAME_MS
        self.min_rms = min_rms
        self.noise_factor = noise_factor
        self.floor = 80.0
        self._preroll: deque[bytes] = deque(maxlen=max(1, preroll_ms // FRAME_MS))
        self._run = 0
        self._speaking = False
        self._buf: list[bytes] = []
        self._silence = 0

    def _is_speech(self, r: float) -> bool:
        return r > max(self.min_rms, self.floor * self.noise_factor)

    def feed(self, frame: bytes) -> list[tuple[str, bytes | None]]:
        ev: list[tuple[str, bytes | None]] = []
        r = rms_int16(frame)
        speech = self._is_speech(r)
        if not speech and not self._speaking:
            self.floor = 0.95 * self.floor + 0.05 * r  # adapt noise floor

        if not self._speaking:
            self._preroll.append(frame)
            self._run = self._run + 1 if speech else 0
            if self._run >= self.start_frames:
                self._speaking = True
                self._buf = list(self._preroll)
                self._silence = 0
                ev.append(("start", None))
            return ev

        self._buf.append(frame)
        self._silence = 0 if speech else self._silence + 1
        if self._silence >= self.end_frames or len(self._buf) >= self.max_frames:
            voiced = len(self._buf) - self._silence
            data = b"".join(self._buf)
            ev.append(("end", data) if voiced >= self.min_frames else ("abort", None))
            self.reset()
        return ev

    def reset(self) -> None:
        self._speaking = False
        self._run = 0
        self._silence = 0
        self._buf = []
        self._preroll.clear()
