"""Secure chat attachment helpers."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.core.config import settings

_CHUNK = 64 * 1024
_NAME_MAX = 100
_MULTIPART_OVERHEAD = 64 * 1024


@dataclass(frozen=True, slots=True)
class DetectedType:
    mime: str
    extension: str


PDF = DetectedType("application/pdf", "pdf")
JPEG = DetectedType("image/jpeg", "jpg")
PNG = DetectedType("image/png", "png")
WEBP = DetectedType("image/webp", "webp")


class UploadTooLarge(Exception):
    pass


class _Readable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


def detect_type(data: bytes) -> DetectedType | None:
    head = data[:16]
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return WEBP
    return None


def sanitize_filename(name: str | None, extension: str) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(
        ch
        for ch in unicodedata.normalize("NFC", base)
        if not unicodedata.category(ch).startswith("C")
    )
    stem = Path(base).stem.strip(" .")
    stem = re.sub(r"\s+", " ", stem)[:_NAME_MAX].strip()
    return f"{stem or 'document'}.{extension}"


async def read_limited(file: _Readable, limit: int) -> bytes:
    buffer = bytearray()
    while chunk := await file.read(_CHUNK):
        buffer.extend(chunk)
        if len(buffer) > limit:
            raise UploadTooLarge
    return bytes(buffer)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def storage_root() -> Path:
    return Path(settings.UPLOAD_DIR).resolve()


def new_storage_path(conversation_id: uuid.UUID, extension: str) -> Path:
    return storage_root() / str(conversation_id) / f"{uuid.uuid4().hex}.{extension}"


def is_inside_storage(path: Path) -> bool:
    try:
        return path.resolve().is_relative_to(storage_root())
    except OSError:
        return False


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


async def write_file(path: Path, data: bytes) -> None:
    await asyncio.to_thread(_write_file, path, data)


async def remove_file(path: Path) -> None:
    if is_inside_storage(path):
        await asyncio.to_thread(path.unlink, missing_ok=True)


def make_upload_token(conversation_id: str) -> str:
    mac = hmac.new(
        settings.APP_SECRET_KEY.encode("utf-8"),
        f"upload:{conversation_id}".encode(),
        hashlib.sha256,
    )
    return mac.hexdigest()


def verify_upload_token(conversation_id: str, token: str | None) -> bool:
    if not token:
        return False
    return hmac.compare_digest(make_upload_token(conversation_id), token)


def make_feedback_token(conversation_id: str) -> str:
    mac = hmac.new(
        settings.APP_SECRET_KEY.encode("utf-8"),
        f"feedback:{conversation_id}".encode(),
        hashlib.sha256,
    )
    return mac.hexdigest()


def verify_feedback_token(conversation_id: str, token: str | None) -> bool:
    if not token:
        return False
    return hmac.compare_digest(make_feedback_token(conversation_id), token)


def request_over_limit(content_length: int | None) -> bool:
    if content_length is None:
        return False
    return content_length > settings.UPLOAD_MAX_BYTES + _MULTIPART_OVERHEAD
