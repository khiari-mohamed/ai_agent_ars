from __future__ import annotations

from unittest.mock import AsyncMock

from starlette.websockets import WebSocket

from app.routers.chat_session import client_ip


def test_websocket_client_ip_ignores_untrusted_forwarded_header() -> None:
    websocket = WebSocket(
        {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "scheme": "ws",
            "path": "/ws/chat",
            "raw_path": b"/ws/chat",
            "query_string": b"",
            "headers": [(b"x-forwarded-for", b"203.0.113.8")],
            "client": ("192.0.2.10", 1234),
            "server": ("localhost", 8000),
            "subprotocols": [],
        },
        receive=AsyncMock(),
        send=AsyncMock(),
    )

    assert client_ip(websocket) == "192.0.2.10"
