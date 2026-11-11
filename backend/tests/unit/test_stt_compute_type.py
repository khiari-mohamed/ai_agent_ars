from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from app.core.exceptions import STTError
from app.services.stt_service import STTService


@pytest.mark.parametrize(
    ("device", "requested", "supported", "expected"),
    [
        ("cpu", "float16", {"int8", "float32"}, "int8"),
        ("cpu", "auto", {"int8", "float32"}, "int8"),
        ("cpu", "float32", {"int8", "float32"}, "float32"),
        ("cuda", "auto", {"float16", "int8_float16", "int8", "float32"}, "float16"),
        ("cuda", "float16", {"int8", "float32"}, "int8"),
    ],
)
def test_resolve_compute_type(
    device: str, requested: str, supported: set[str], expected: str
) -> None:
    assert STTService._resolve_compute_type(device, requested, supported) == expected


def test_resolve_compute_type_nothing_supported() -> None:
    with pytest.raises(STTError):
        STTService._resolve_compute_type("cpu", "auto", set())


def test_load_degrades_unsupported_float16_on_cpu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "model.bin").write_bytes(b"\x00")
    captured: dict[str, str] = {}

    class FakeModel:
        def __init__(self, path: str, device: str, compute_type: str) -> None:
            captured.update(device=device, compute_type=compute_type)

        def detect_language(self, audio: object) -> tuple[str, float, list[tuple[str, float]]]:
            return "fr", 1.0, [("fr", 1.0)]

    monkeypatch.setitem(
        sys.modules,
        "ctranslate2",
        types.SimpleNamespace(
            get_cuda_device_count=lambda: 0,
            get_supported_compute_types=lambda device: {"int8", "float32"},
        ),
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))

    service = STTService(
        model_path=str(tmp_path),
        device="auto",
        compute_type="float16",
        beam_size=5,
        vad_filter=True,
        max_audio_seconds=60,
    )
    service._load_sync()
    assert captured == {"device": "cpu", "compute_type": "int8"}


def _fake_runtime(
    monkeypatch: pytest.MonkeyPatch, *, cuda_count: int, cuda_fails: bool
) -> list[str]:
    attempts: list[str] = []

    class FakeModel:
        def __init__(self, path: str, device: str, compute_type: str) -> None:
            self.device = device
            attempts.append(f"{device}/{compute_type}")

        def detect_language(self, audio: object) -> tuple[str, float, list[tuple[str, float]]]:
            if self.device == "cuda" and cuda_fails:
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return "fr", 1.0, [("fr", 1.0)]

    supported = {"cuda": {"float16", "int8", "float32"}, "cpu": {"int8", "float32"}}
    monkeypatch.setitem(
        sys.modules,
        "ctranslate2",
        types.SimpleNamespace(
            get_cuda_device_count=lambda: cuda_count,
            get_supported_compute_types=lambda device: supported[device],
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        types.SimpleNamespace(WhisperModel=FakeModel),
    )
    return attempts


def _service(model_dir: Path, device: str) -> STTService:
    (model_dir / "model.bin").write_bytes(b"\x00")
    return STTService(
        model_path=str(model_dir),
        device=device,
        compute_type="auto",
        beam_size=5,
        vad_filter=True,
        max_audio_seconds=60,
    )


def test_auto_device_falls_back_to_cpu_when_cuda_libraries_are_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    attempts = _fake_runtime(monkeypatch, cuda_count=1, cuda_fails=True)
    model = _service(tmp_path, "auto")._load_sync()
    assert model.device == "cpu"
    assert attempts == ["cuda/float16", "cpu/int8"]


def test_auto_device_keeps_cuda_when_it_works(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    attempts = _fake_runtime(monkeypatch, cuda_count=1, cuda_fails=False)
    assert _service(tmp_path, "auto")._load_sync().device == "cuda"
    assert attempts == ["cuda/float16"]


def test_explicit_cuda_never_falls_back_silently(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    attempts = _fake_runtime(monkeypatch, cuda_count=1, cuda_fails=True)
    with pytest.raises(RuntimeError):
        _service(tmp_path, "cuda")._load_sync()
    assert attempts == ["cuda/float16"]
