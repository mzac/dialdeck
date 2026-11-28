"""WebSocket bridge: browser (SIP over WSS) → app (checks login) → Asterisk on localhost."""

import asyncio
import logging
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from .. import config, database
from ..auth import COOKIE_NAME
from ..deps import user_from_cookie

router = APIRouter()
log = logging.getLogger("dialdeck.ws")


def _same_origin(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if not origin:
        return True  # non-browser client; still needs the cookie
    host = ws.headers.get("x-forwarded-host") or ws.headers.get("host", "")
    return urlparse(origin).netloc == host.split(",")[0].strip()


@router.websocket("/ws-sip")
async def ws_sip(ws: WebSocket):
    if not _same_origin(ws):
        await ws.close(code=4403)
        return
    async with database.SessionLocal() as db:
        user = await user_from_cookie(ws.cookies.get(COOKIE_NAME), db)
    if not user or user.must_change_password:
        await ws.close(code=4401)
        return

    try:
        upstream = await connect(
            f"ws://127.0.0.1:{config.ASTERISK_HTTP_PORT}/ws", subprotocols=["sip"], open_timeout=5, ping_interval=None
        )
    except (OSError, TimeoutError) as exc:
        log.warning("cannot reach Asterisk websocket: %s", exc)
        await ws.close(code=1013)
        return

    await ws.accept(subprotocol="sip")

    async def browser_to_asterisk():
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("text") if msg.get("text") is not None else msg.get("bytes")
            if data is not None:
                await upstream.send(data)

    async def asterisk_to_browser():
        async for data in upstream:
            if isinstance(data, bytes):
                await ws.send_bytes(data)
            else:
                await ws.send_text(data)

    tasks = [asyncio.create_task(browser_to_asterisk()), asyncio.create_task(asterisk_to_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (WebSocketDisconnect, ConnectionClosed):
        pass
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream.close()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001  browser already gone
            pass
