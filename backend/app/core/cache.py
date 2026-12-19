from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.exceptions import RateLimitError
from app.core.logging import get_logger

logger = get_logger(__name__)

_redis: aioredis.Redis[Any] | None = None


async def get_redis() -> aioredis.Redis[Any]:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
            retry_on_timeout=True,
            health_check_interval=30,
        )
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis:
        await _redis.close()
        _redis = None


# ── Session state (conversation orchestrator) ─────────────────────────────────

async def get_session(session_id: str) -> dict[str, Any] | None:
    r = await get_redis()
    raw = await r.get(f"session:{session_id}")
    if raw is None:
        return None
    data: dict[str, Any] = json.loads(raw)
    return data


async def set_session(session_id: str, data: dict[str, Any], ttl: int | None = None) -> None:
    r = await get_redis()
    ttl = ttl or settings.REDIS_SESSION_TTL_SECONDS
    await r.setex(f"session:{session_id}", ttl, json.dumps(data, default=str))


async def delete_session(session_id: str) -> None:
    r = await get_redis()
    await r.delete(f"session:{session_id}")


async def extend_session_ttl(session_id: str) -> None:
    r = await get_redis()
    await r.expire(f"session:{session_id}", settings.REDIS_SESSION_TTL_SECONDS)


async def allow_websocket_connection(ip_address: str) -> bool:
    """Atomically apply a fixed-window connection limit without retaining raw IPs."""
    digest = hashlib.sha256(ip_address.encode("utf-8")).hexdigest()
    key = f"rate:ws:{digest}"
    r = await get_redis()
    count = int(await r.eval(  # type: ignore[no-untyped-call]
        "local c=redis.call('INCR',KEYS[1]); "
        "if c==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; "
        "return c",
        1,
        key,
        "60",
    ))
    return count <= settings.WS_MAX_CONNECTIONS_PER_MINUTE


async def acquire_conversation_slot(slot_id: str | None = None) -> tuple[str, bool]:
    slot_id = slot_id or secrets.token_hex(16)
    now = time.time()
    expires = now + 7200
    r = await get_redis()
    acquired = int(await r.eval(  # type: ignore[no-untyped-call]
        "redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',ARGV[1]); "
        "if redis.call('ZCARD',KEYS[1])>=tonumber(ARGV[3]) then return 0 end; "
        "redis.call('ZADD',KEYS[1],ARGV[2],ARGV[4]); return 1",
        1,
        "rate:conversations:global",
        str(now),
        str(expires),
        str(settings.GLOBAL_MAX_CONCURRENT_CONVERSATIONS),
        slot_id,
    ))
    return slot_id, bool(acquired)


async def release_conversation_slot(slot_id: str) -> None:
    r = await get_redis()
    await r.eval(  # type: ignore[no-untyped-call]
        "redis.call('ZREM',KEYS[1],ARGV[1])",
        1,
        "rate:conversations:global",
        slot_id,
    )


async def allow_anonymous_turn(ip_address: str) -> bool:
    import time

    digest = hashlib.sha256(ip_address.encode("utf-8")).hexdigest()
    day = time.strftime("%Y%m%d", time.gmtime())
    key = f"rate:anonymous-turn:{day}:{digest}"
    r = await get_redis()
    count = int(await r.eval(  # type: ignore[no-untyped-call]
        "local c=redis.call('INCR',KEYS[1]); "
        "if c==1 then redis.call('EXPIRE',KEYS[1],86400) end; "
        "return c",
        1,
        key,
        "86400",
    ))
    return count <= settings.ANONYMOUS_DAILY_TURN_LIMIT


@asynccontextmanager
async def session_lock(
    session_id: str, timeout: int = 300, wait: float = 30.0
) -> AsyncIterator[None]:
    """Serialises turns of one session. Raises RateLimitError if the previous
    turn is still running after `wait` seconds."""
    r = await get_redis()
    lock = r.lock(f"lock:session:{session_id}", timeout=timeout, blocking_timeout=wait)
    if not await lock.acquire():
        raise RateLimitError()
    try:
        yield
    finally:
        try:
            await lock.release()
        except Exception as exc:  # lock expired mid-turn
            logger.warning("session_lock_release_failed", error=str(exc))


# ── OTP store ────────────────────────────────────────────────────────────────

async def store_otp(session_id: str, otp: str) -> None:
    r = await get_redis()
    key = f"otp:{session_id}"
    await r.setex(key, settings.SMS_OTP_EXPIRE_SECONDS, otp)


async def verify_and_consume_otp(session_id: str, provided: str) -> bool:
    r = await get_redis()
    key = f"otp:{session_id}"
    stored = await r.get(key)
    if stored is None:
        return False
    # Constant-time comparison
    import hmac as _hmac
    valid = _hmac.compare_digest(stored.strip(), provided.strip())
    if valid:
        await r.delete(key)
    return valid


# ── Generic cache ────────────────────────────────────────────────────────────

async def cache_get(key: str) -> Any | None:
    r = await get_redis()
    raw = await r.get(f"cache:{key}")
    if raw is None:
        return None
    return json.loads(raw)


async def cache_set(key: str, value: Any, ttl: int | None = None) -> None:
    r = await get_redis()
    ttl = ttl or settings.REDIS_CACHE_TTL_SECONDS
    await r.setex(f"cache:{key}", ttl, json.dumps(value, default=str))


async def cache_delete(key: str) -> None:
    r = await get_redis()
    await r.delete(f"cache:{key}")


# ── Auth lockout ─────────────────────────────────────────────────────────────

async def get_auth_attempts(key: str) -> int:
    r = await get_redis()
    val = await r.get(f"auth_attempts:{key}")
    return int(val) if val else 0


async def increment_auth_attempts(key: str) -> int:
    r = await get_redis()
    pipe = r.pipeline()
    pipe.incr(f"auth_attempts:{key}")
    pipe.expire(f"auth_attempts:{key}", settings.AUTH_LOCKOUT_DURATION_SECONDS)
    results = await pipe.execute()
    count: int = results[0]
    return count


async def clear_auth_attempts(key: str) -> None:
    r = await get_redis()
    await r.delete(f"auth_attempts:{key}")


async def is_locked_out(key: str) -> tuple[bool, int]:
    attempts = await get_auth_attempts(key)
    if attempts >= settings.AUTH_MAX_ATTEMPTS:
        r = await get_redis()
        ttl: int = await r.ttl(f"auth_attempts:{key}")
        return True, max(ttl, 0)
    return False, 0


# ── Pub/Sub for admin dashboard live feed ────────────────────────────────────

async def publish_event(channel: str, data: dict[str, Any]) -> None:
    try:
        r = await get_redis()
        await r.publish(channel, json.dumps(data, default=str))
    except Exception as exc:
        logger.warning("redis_publish_failed", channel=channel, error=str(exc))
