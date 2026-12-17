from __future__ import annotations

import io

import pytest

from app.services import attachment_service as svc


@pytest.mark.parametrize(
    ("data", "mime"),
    [
        (b"%PDF-1.7\n...", "application/pdf"),
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "image/png"),
        (b"RIFF\x24\x00\x00\x00WEBPVP8 ", "image/webp"),
    ],
)
def test_accepted_types_are_detected_by_content(
    data: bytes,
    mime: str,
) -> None:
    detected = svc.detect_type(data)
    assert detected is not None
    assert detected.mime == mime


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"MZ\x90\x00",
        b"<html><script>",
        b"GIF89a",
        b"RIFF\x24\x00\x00\x00WAVEfmt ",
        b"PK\x03\x04",
    ],
)
def test_other_content_is_rejected_whatever_the_name(data: bytes) -> None:
    assert svc.detect_type(data) is None


@pytest.mark.parametrize(
    ("raw", "extension", "expected"),
    [
        ("ordonnance.pdf", "pdf", "ordonnance.pdf"),
        ("..\\..\\windows\\system32\\evil.exe", "jpg", "evil.jpg"),
        ("/etc/passwd", "jpg", "passwd.jpg"),
        ("", "jpg", "document.jpg"),
        (None, "jpg", "document.jpg"),
        ("..", "jpg", "document.jpg"),
        ("rapport\x00\n final.png", "jpg", "rapport final.jpg"),
        ("وصفة طبية.jpg", "jpg", "وصفة طبية.jpg"),
    ],
)
def test_filenames_are_sanitised(
    raw: str | None,
    extension: str,
    expected: str,
) -> None:
    assert svc.sanitize_filename(raw, extension) == expected


def test_filename_length_is_capped() -> None:
    assert len(svc.sanitize_filename("a" * 500, "pdf")) <= 104


async def test_read_limited_stops_oversized_uploads() -> None:
    class Upload:
        def __init__(self, payload: bytes) -> None:
            self._buffer = io.BytesIO(payload)

        async def read(self, size: int = -1) -> bytes:
            return self._buffer.read(size)

    assert await svc.read_limited(Upload(b"x" * 100), 100) == b"x" * 100
    with pytest.raises(svc.UploadTooLarge):
        await svc.read_limited(Upload(b"x" * 101), 100)


def test_upload_token_is_bound_to_the_conversation() -> None:
    token = svc.make_upload_token("11111111-1111-1111-1111-111111111111")
    assert svc.verify_upload_token(
        "11111111-1111-1111-1111-111111111111",
        token,
    )
    assert not svc.verify_upload_token(
        "22222222-2222-2222-2222-222222222222",
        token,
    )
    assert not svc.verify_upload_token(
        "11111111-1111-1111-1111-111111111111",
        None,
    )
    assert not svc.verify_upload_token(
        "11111111-1111-1111-1111-111111111111",
        "forged",
    )
