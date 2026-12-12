"""Voice mode WebSocket: /api/interviews/{id}/live (ADR 0002).

Browser -> server: binary frames are 16 kHz 16-bit mono PCM; text frames are JSON
{"type": "text", "text": "..."} (typed answer) or {"type": "end"}.
Server -> browser: binary frames are 24 kHz 16-bit mono PCM; text frames are JSON events
(ready, transcript, progress, interrupted, turn_complete, ended, error).
"""

import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from app.services.errors import ConflictError, NotFoundError
from app.services.live_interview import (
    ClientAudio,
    ClientEnd,
    ClientMessage,
    ClientText,
    LiveInterviewRunner,
)

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 5_000
MAX_AUDIO_FRAME_BYTES = 64 * 1024


class _WebSocketChannel:
    def __init__(self, ws: WebSocket) -> None:
        self._ws = ws

    async def incoming(self) -> AsyncIterator[ClientMessage]:
        try:
            while True:
                message = await self._ws.receive()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes")
                if data is not None:
                    if 0 < len(data) <= MAX_AUDIO_FRAME_BYTES and len(data) % 2 == 0:
                        yield ClientAudio(data)
                    continue
                parsed = _parse(message.get("text"))
                if parsed is not None:
                    yield parsed
        except WebSocketDisconnect:
            return

    async def send_audio(self, data: bytes) -> None:
        await self._ws.send_bytes(data)

    async def send_event(self, event: dict[str, Any]) -> None:
        await self._ws.send_json(event)


def _parse(text: str | None) -> ClientMessage | None:
    try:
        body = json.loads(text or "")
    except json.JSONDecodeError:
        return None
    if not isinstance(body, dict):
        return None
    if body.get("type") == "end":
        return ClientEnd()
    if body.get("type") == "text" and isinstance(body.get("text"), str):
        return ClientText(body["text"][:MAX_TEXT_CHARS])
    return None


@router.websocket("/interviews/{interview_id}/live")
async def live(ws: WebSocket, interview_id: str) -> None:
    settings = ws.app.state.settings
    runner: LiveInterviewRunner | None = ws.app.state.live_runner
    # Browsers send Origin on WebSocket handshakes; reject other sites (cross-site hijacking).
    origin = ws.headers.get("origin")
    if origin is not None and origin not in settings.allowed_origins:
        logger.warning("Live connection from disallowed origin")
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await ws.accept()
    if runner is None:
        await ws.send_json({"type": "error", "message": "Voice mode is turned off on this server."})
        await ws.close()
        return
    try:
        await runner.run(interview_id, _WebSocketChannel(ws))
    except (ConflictError, NotFoundError) as exc:
        await ws.send_json({"type": "error", "message": str(exc)})
    except WebSocketDisconnect:
        return
    except Exception:
        logger.exception("Live session crashed: id=%s", interview_id)
        await _try_send(ws, {"type": "error", "message": "Something went wrong. Please reconnect."})
    await _try_close(ws)


async def _try_send(ws: WebSocket, event: dict[str, Any]) -> None:
    with contextlib.suppress(Exception):  # the browser may already be gone
        await ws.send_json(event)


async def _try_close(ws: WebSocket) -> None:
    with contextlib.suppress(Exception):
        await ws.close()
