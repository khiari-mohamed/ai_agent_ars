from __future__ import annotations

import hmac
import json
import re
import uuid as uuid_lib
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Response
from redis.exceptions import RedisError

from app.core.cache import get_redis
from app.core.config import settings
from app.core.logging import get_logger

_TTL_S = 120
_PHONE_RE = re.compile(r"^\+?[0-9]{1,20}$")
_KEY_PREFIX = "telephony:call-meta:"
_POP_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if value then
    redis.call('DEL', KEYS[1])
end
return value
"""
logger = get_logger(__name__)


class CallMetaRegistry:
    async def put(self, call_id: str, meta: dict[str, Any]) -> None:
        redis = await get_redis()
        await redis.setex(f"{_KEY_PREFIX}{call_id}", _TTL_S, json.dumps(meta))

    async def pop(self, call_id: str) -> dict[str, Any]:
        redis = await get_redis()
        raw: str | None = await redis.eval(_POP_SCRIPT, 1, f"{_KEY_PREFIX}{call_id}")
        return json.loads(raw) if raw else {}


registry = CallMetaRegistry()
router = APIRouter(prefix="/api/telephony", tags=["telephony"])


@router.post("/call-meta", status_code=204)
async def call_meta(
    uuid: str = Form(..., max_length=36),
    caller: str = Form("", max_length=64),
    dnid: str = Form("", max_length=64),
    key: str = Form(..., max_length=256),
) -> Response:
    expected = settings.TELEPHONY_META_KEY
    if len(expected) < 32:  # fail closed
        raise HTTPException(status_code=503, detail="telephony meta disabled")
    if not hmac.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="unauthorized")
    try:
        call_id = str(uuid_lib.UUID(uuid))
    except ValueError:
        raise HTTPException(status_code=422, detail="bad uuid") from None
    try:
        await registry.put(
            call_id,
            {
                "caller": caller if _PHONE_RE.fullmatch(caller) else "",
                "dnid": dnid if _PHONE_RE.fullmatch(dnid) else "",
            },
        )
    except RedisError as exc:
        logger.error("telephony_meta_store_failed", error=type(exc).__name__)
        raise HTTPException(status_code=503, detail="telephony metadata unavailable") from exc
    return Response(status_code=204)
