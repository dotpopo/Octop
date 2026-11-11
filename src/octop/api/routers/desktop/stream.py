"""WebSocket remote desktop stream — JPEG frames + OS input injection."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from functools import partial
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from octop.api.deps import resolve_user_from_token
from octop.infra.control.desktop.input import canvas_to_screen, run_desktop_action
from octop.infra.control.desktop.session import (
    DesktopSession,
    DesktopSessionLimitError,
    acquire_session,
    capture_executor,
    clear_user_stream,
    input_executor,
    release_session,
    supersede_user_stream,
)
from octop.infra.control.desktop.setup import desktop_status
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.users.identity import User
from octop.infra.users.permissions import user_has_permission
from octop.infra.utils.locale import resolve_request_locale

logger = logging.getLogger(__name__)

router = APIRouter()

_DEFAULT_FPS = 10
_MIN_QUALITY = 30
_MAX_QUALITY = 95
# Streaming does not need print quality. The dashboard sends 80 regardless of
# the screen content, and above ~70 the extra bytes buy nothing on a live view
# while costing encode time and bandwidth on every frame.
_STREAM_QUALITY_CAP = int(os.environ.get("OCTOP_DESKTOP_MAX_QUALITY", "70") or "70")
_MIN_FPS = 1.0
_MAX_FPS = 30.0
# Upper bound for the adaptive frame interval (see _stream_loop).
_MAX_FRAME_INTERVAL_S = 2.0
_CAPTURE_TIMEOUT_S = 5.0
_INPUT_TIMEOUT_S = 3.0
_START_TIMEOUT_S = 15.0


def _clamp_stream_params(quality: int, max_fps: float) -> tuple[int, float]:
    q = max(_MIN_QUALITY, min(_MAX_QUALITY, min(_STREAM_QUALITY_CAP, quality)))
    fps = max(_MIN_FPS, min(_MAX_FPS, max_fps))
    return q, fps


async def _send_json(ws: WebSocket, payload: dict[str, Any]) -> None:
    if ws.application_state == WebSocketState.CONNECTED:
        await ws.send_text(json.dumps(payload))


def _resolve_display() -> str | None:
    status = desktop_status()
    if status.display:
        return status.display
    env_display = os.environ.get("DISPLAY", "").strip()
    return env_display or None


async def _run_input(action: Any) -> None:
    loop = asyncio.get_running_loop()
    try:
        await asyncio.wait_for(
            loop.run_in_executor(input_executor(), action),
            timeout=_INPUT_TIMEOUT_S,
        )
    except TimeoutError:
        logger.warning("desktop input timed out")


async def _capture_frame(session: DesktopSession, quality: int) -> dict[str, Any] | None:
    loop = asyncio.get_running_loop()
    try:
        frame = await asyncio.wait_for(
            loop.run_in_executor(
                capture_executor(),
                partial(session.capture.capture_jpeg, quality=quality),
            ),
            timeout=_CAPTURE_TIMEOUT_S,
        )
    except TimeoutError:
        logger.warning("desktop capture timed out (display=%s)", session.display)
        return None
    if frame is None:
        return None
    return {
        "type": "frame",
        "data": frame.jpeg_b64,
        "width": frame.width,
        "height": frame.height,
    }


async def _stream_loop(
    ws: WebSocket,
    session: DesktopSession,
    *,
    quality: int,
    max_fps: float,
    frame_dims: list[int],
    screen_dims: list[int],
    locale: str,
) -> None:
    loop = asyncio.get_running_loop()
    monitors = await loop.run_in_executor(
        capture_executor(),
        session.capture.list_monitors,
    )
    await _send_json(ws, {"type": "display", "monitors": monitors})
    # Remember the real monitor size. Frames may be scaled for streaming, and
    # pointer mapping has to be done against the physical screen.
    for mon in monitors:
        if int(mon.get("id", -1)) == int(session.monitor):
            screen_dims[0] = int(mon.get("width") or 0)
            screen_dims[1] = int(mon.get("height") or 0)
            break
    if not screen_dims[0] and monitors:
        screen_dims[0] = int(monitors[0].get("width") or 0)
        screen_dims[1] = int(monitors[0].get("height") or 0)

    interval = 1.0 / max(max_fps, 1.0)
    # Adaptive pacing. Sending a frame can take longer than the frame interval
    # on a slow link; the old loop ignored that and just queued the next frame
    # behind it. The queue is what makes the picture drift seconds behind the
    # pointer, and a backed-up socket is what eventually drops the connection.
    send_interval = interval
    last_data: str | None = None
    miss_streak = 0
    while ws.application_state == WebSocketState.CONNECTED:
        loop_start = loop.time()
        payload = await _capture_frame(session, quality)
        if payload:
            miss_streak = 0
            frame_dims[0] = int(payload["width"])
            frame_dims[1] = int(payload["height"])
            # A static screen encodes to byte-identical JPEGs, so the cheapest
            # way to skip it is to compare the encoded frame. Sending the same
            # picture ten times a second is pure latency and bandwidth for
            # nothing.
            data = str(payload["data"])
            if data != last_data:
                last_data = data
                # Tell the client the real screen size alongside the scaled
                # frame size, so it can map pointer coordinates correctly.
                payload["screen_width"] = screen_dims[0]
                payload["screen_height"] = screen_dims[1]
                send_start = loop.time()
                await _send_json(ws, payload)
                send_cost = loop.time() - send_start
                if send_cost > interval:
                    send_interval = min(_MAX_FRAME_INTERVAL_S, send_cost * 1.2)
                else:
                    send_interval = max(interval, send_interval * 0.9)
        else:
            miss_streak += 1
            if miss_streak == 1:
                logger.warning("desktop capture returned no frame (display=%s)", session.display)
            if miss_streak >= 30:
                err = OctopError.localized(ErrorCode.DESKTOP_CAPTURE_FAILED, locale)
                await _send_json(
                    ws,
                    {
                        "type": "error",
                        "code": err.code.value,
                        "message": err.message,
                    },
                )
                break
        elapsed = loop.time() - loop_start
        await asyncio.sleep(max(0.0, send_interval - elapsed))


async def _handle_input(
    ws: WebSocket,
    session: DesktopSession,
    msg: dict[str, Any],
    *,
    frame_width: int,
    frame_height: int,
    screen_width: int = 0,
    screen_height: int = 0,
) -> None:
    t = msg.get("type")
    if t == "desktop_action":
        action = str(msg.get("action") or "")
        if action:
            loop = asyncio.get_running_loop()
            ok = await loop.run_in_executor(
                input_executor(),
                partial(
                    run_desktop_action, action, display=session.display, injector=session.input
                ),
            )
            await _send_json(ws, {"type": "action_result", "action": action, "ok": ok})
        return

    if t not in {
        "click",
        "dblclick",
        "mousedown",
        "mouseup",
        "mousemove",
        "scroll",
        "type",
        "keydown",
        "keyup",
    }:
        return

    raw_x = float(msg.get("x") or 0)
    raw_y = float(msg.get("y") or 0)
    cw = int(msg.get("canvas_width") or frame_width or 0)
    ch = int(msg.get("canvas_height") or frame_height or 0)
    # The stream may be scaled down, so the client reports the *frame* size as
    # screen_width. Pointer mapping has to use the real monitor size or every
    # click lands off-target; the server knows it, so the server wins.
    sw = int(screen_width or 0) or int(msg.get("screen_width") or frame_width or 0)
    sh = int(screen_height or 0) or int(msg.get("screen_height") or frame_height or 0)
    x, y = canvas_to_screen(
        raw_x,
        raw_y,
        canvas_width=cw or sw,
        canvas_height=ch or sh,
        screen_width=sw or cw,
        screen_height=sh or ch,
    )
    button = str(msg.get("button") or "left")
    inj = session.input

    if t == "click":
        await _run_input(partial(inj.click, x, y, button=button))
    elif t == "dblclick":
        await _run_input(partial(inj.click, x, y, button=button, clicks=2))
    elif t == "mousedown":
        await _run_input(partial(inj.mouse_down, x, y, button=button))
    elif t == "mouseup":
        await _run_input(partial(inj.mouse_up, x, y, button=button))
    elif t == "mousemove":
        await _run_input(partial(inj.mouse_move, x, y))
    elif t == "scroll":
        delta_x = float(msg.get("delta_x") or msg.get("deltaX") or 0)
        delta_y = float(msg.get("delta_y") or msg.get("deltaY") or 0)
        await _run_input(partial(inj.scroll, x, y, delta_x=delta_x, delta_y=delta_y))
    elif t == "type":
        text = str(msg.get("text") or "")
        if text:
            await _run_input(partial(inj.type_text, text))
    elif t == "keydown":
        key = str(msg.get("key") or "")
        if key:
            await _run_input(partial(inj.key_down, key))
    elif t == "keyup":
        key = str(msg.get("key") or "")
        if key:
            await _run_input(partial(inj.key_up, key))


def _auth_token_from_start(start_msg: dict[str, Any], query_token: str | None) -> str | None:
    token = start_msg.get("token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    if query_token and query_token.strip():
        return query_token.strip()
    return None


@router.websocket("/desktop-stream/ws")
async def desktop_stream_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    server = websocket.app.state.octop_server
    locale = resolve_request_locale(websocket)
    status = desktop_status(locale=locale)
    if status.setup_state != "ready" or not status.ok:
        await websocket.close(code=4003, reason=status.reason or status.setup_state)
        return

    await websocket.accept()
    user: User | None = None
    session: DesktopSession | None = None
    stream_task: asyncio.Task[None] | None = None
    frame_dims = [0, 0]
    screen_dims = [0, 0]
    user_id = ""
    replaced = False

    async def _force_disconnect() -> None:
        nonlocal stream_task, replaced
        replaced = True
        if stream_task is not None and not stream_task.done():
            stream_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stream_task
        if websocket.application_state == WebSocketState.CONNECTED:
            with contextlib.suppress(Exception):
                await websocket.close(code=4000, reason="replaced by new connection")

    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=_START_TIMEOUT_S)
        start_msg = json.loads(raw)
        if start_msg.get("type") != "start":
            await _send_json(websocket, {"type": "error", "message": "expected start message"})
            return

        auth_token = _auth_token_from_start(start_msg, token)
        if not auth_token:
            await _send_json(
                websocket, {"type": "error", "code": "AUTH_FAILED", "message": "missing token"}
            )
            await websocket.close(code=4001, reason="missing token")
            return
        try:
            user = resolve_user_from_token(server, auth_token)
        except Exception as exc:
            await _send_json(
                websocket, {"type": "error", "code": "AUTH_FAILED", "message": str(exc)}
            )
            await websocket.close(code=4001, reason=f"auth failed: {exc}")
            return
        if not user_has_permission(user, "desktop"):
            await websocket.close(code=4003, reason="permission required")
            return

        user_id = str(user.id)
        monitor = int(start_msg.get("monitor") or 0)
        quality, max_fps = _clamp_stream_params(
            int(start_msg.get("quality") or 80),
            float(start_msg.get("max_fps") or _DEFAULT_FPS),
        )
        display = _resolve_display()

        try:
            session = await acquire_session(
                user_id=user_id,
                display=display,
                monitor=monitor,
            )
        except DesktopSessionLimitError as exc:
            err = OctopError.localized(
                ErrorCode.DESKTOP_SESSION_LIMIT,
                locale,
                details={"limit": exc.limit},
            )
            await _send_json(
                websocket,
                {
                    "type": "error",
                    "code": err.code.value,
                    "message": err.message,
                    "details": err.details,
                },
            )
            await websocket.close(code=4029, reason=err.code.value)
            return

        await supersede_user_stream(user_id, _force_disconnect)

        stream_task = asyncio.create_task(
            _stream_loop(
                websocket,
                session,
                quality=quality,
                max_fps=max_fps,
                frame_dims=frame_dims,
                screen_dims=screen_dims,
                locale=locale,
            )
        )

        while websocket.application_state == WebSocketState.CONNECTED:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                break
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "stop":
                break
            if session is not None:
                try:
                    await _handle_input(
                        websocket,
                        session,
                        msg,
                        frame_width=frame_dims[0],
                        frame_height=frame_dims[1],
                        screen_width=screen_dims[0],
                        screen_height=screen_dims[1],
                    )
                except Exception:
                    logger.exception("desktop input failed")
    except TimeoutError:
        await _send_json(websocket, {"type": "error", "message": "timed out waiting for start"})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.exception("desktop stream failed")
        if websocket.application_state == WebSocketState.CONNECTED:
            await _send_json(websocket, {"type": "error", "message": str(exc)})
            await _send_json(websocket, {"type": "status", "status": "error"})
    finally:
        if user_id:
            await clear_user_stream(user_id, _force_disconnect)
        if stream_task is not None and not stream_task.done():
            stream_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stream_task
        if session is not None and user_id and not replaced:
            await release_session(user_id=user_id, session=session)
        if websocket.application_state == WebSocketState.CONNECTED:
            with contextlib.suppress(Exception):
                await websocket.close()
