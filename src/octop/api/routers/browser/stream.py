"""WebSocket browser screencast — attaches to octop-browser sessions.

Wire protocol matches the dashboard ``useBrowserStream`` hook (screencast)
and ``useBrowserSessionState`` (listen-only status):

Client → Server::

  {"type": "start", "url": "", "width": 1280, "height": 800,
   "reuse_session": true, "session_id": "<profile>"}
  {"type": "navigate", "url": "https://..."}
  {"type": "click", "x": 100, "y": 200}
  {"type": "mousedown", "x": 100, "y": 200, "button": "left", "buttons": 1}
  {"type": "mousemove", "x": 150, "y": 250, "button": "left", "buttons": 1}
  {"type": "mousemove", "x": 160, "y": 260, "button": "none", "buttons": 0}
  {"type": "mouseup", "x": 150, "y": 250, "button": "left", "buttons": 0}
  {"type": "stop"}

Server → Client::

  {"type": "status", "status": "streaming"}
  {"type": "frame", "data": "<base64 jpeg>"}
  {"type": "tabs", "tabs": [{id, url, title, active}]}
  {"type": "session_update", "session_id": "...", "current_url": "...", ...}
  {"type": "error", "message": "..."}

Auth: ``?token=<JWT>`` query param (browsers cannot set Authorization on WS).
Listen-only (``?listen_only=1``): still requires ``start``, but never launches
Chrome — attaches to an existing harness session or pushes idle updates.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from octop.api.deps import resolve_user_from_token
from octop.api.routers.browser.harness import (
    control_owner_for,
    harness_list_tabs,
    harness_page_url,
    resolve_harness_session,
)
from octop.infra.utils.browser_media import user_browser_profile
from octop.infra.utils.url import normalize_nav_url

logger = logging.getLogger(__name__)

router = APIRouter()

_FRAME_INTERVAL_S = 1 / 12
_SESSION_INTERVAL_S = 1.0
_SCREENCAST_QUALITY = 65  # 比轮询时的 80 低一档：体积 ~87KB → ~40KB
_SCREENCAST_IDLE_WAIT_S = 1.0  # 静止页面上等帧的超时（顺便当心跳）


def _normalize_nav_url(raw: str) -> str:
    """Thin alias of :func:`octop.infra.utils.url.normalize_nav_url`.

    单独留一层是为了让本文件里的调用点不用改；实现只有一份，
    避免两边行为漂移（例如一边认 file:// 一边不认）。
    """
    return normalize_nav_url(raw)


async def _capture_jpeg(sess: Any) -> str | None:
    try:
        # Check if internal session is fully connected to prevent race conditions during tab switching
        if not getattr(sess._internal, "_connected", False):  # noqa: SLF001
            return None

        # Wrap in a timeout to prevent hanging if the CDP client gets into an inconsistent state during reconnect
        result = await asyncio.wait_for(
            sess._internal.client.send(  # noqa: SLF001
                "Page.captureScreenshot",
                {"format": "jpeg", "quality": 80},
            ),
            timeout=1.5,
        )
        data = result.get("data")
        return str(data) if data else None
    except Exception as exc:
        logger.debug("capture jpeg failed: %s", exc)
        return None


async def _send_json(ws: WebSocket, payload: dict[str, Any]) -> None:
    if ws.application_state == WebSocketState.CONNECTED:
        await ws.send_text(json.dumps(payload))


async def _send_session_snapshot(
    send_json: Any,
    profile: str,
    *,
    sess: Any | None,
) -> None:
    """Push one session_update (+ tabs) frame for *profile*."""
    if sess is None:
        await send_json(
            {
                "type": "session_update",
                "session_id": profile,
                "conversation_id": profile,
                "channel_source": "dashboard",
                "state": "idle",
                "control_owner": control_owner_for(profile),
                "current_url": "",
            },
        )
        await send_json({"type": "tabs", "tabs": []})
        return

    url = await harness_page_url(sess)
    await send_json(
        {
            "type": "session_update",
            "session_id": profile,
            "conversation_id": profile,
            "channel_source": "dashboard",
            "state": "streaming" if url else "idle",
            "control_owner": control_owner_for(profile),
            "current_url": url,
        },
    )
    tabs = await harness_list_tabs(sess)
    await send_json({"type": "tabs", "tabs": tabs})


async def _poll_frames(
    send_json: Any,
    is_connected: Any,
    sess: Any,
    profile: str,
    *,
    listen_only: bool,
) -> None:
    """Fallback stream: poll ``Page.captureScreenshot``.

    Status messages are already sent by :func:`_stream_loop` before it decides
    which path to take, so this one must not send them again.
    """
    next_snapshot = 0.0
    while is_connected():
        started = time.monotonic()
        if started >= next_snapshot:
            await _send_session_snapshot(send_json, profile, sess=sess)
            next_snapshot = started + _SESSION_INTERVAL_S

        if not listen_only:
            frame = await _capture_jpeg(sess)
            if frame:
                await send_json({"type": "frame", "data": frame})

        await asyncio.sleep(max(0, _FRAME_INTERVAL_S - (time.monotonic() - started)))


async def _apply_viewport(client: Any, width: int, height: int) -> None:
    """Pin the page viewport so a freshly opened tab matches the panel size."""
    if width <= 0 or height <= 0:
        return
    with contextlib.suppress(Exception):
        await client.send(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )


async def _stream_loop(
    send_json: Any,
    is_connected: Any,
    sess: Any,
    profile: str,
    *,
    listen_only: bool,
    width: int = 1280,
    height: int = 800,
) -> None:
    await send_json({"type": "status", "status": "browser_started"})
    await send_json({"type": "status", "status": "streaming"})

    pump: _ScreencastPump | None = None
    if not listen_only and sess is not None:
        client = getattr(getattr(sess, "_internal", None), "client", None)  # noqa: SLF001
        if client is not None:
            candidate = _ScreencastPump(client)
            if await candidate.start(width=width, height=height):
                pump = candidate

    try:
        if pump is None:
            await _poll_frames(
                send_json, is_connected, sess, profile, listen_only=listen_only
            )
            return

        # Chromium 的 screencast 只在画面「变脏」时推帧。复用会话并停在同一个
        # 静态页面时，一帧都不会来，前端 canvas 会一直是空的。先补一帧兜底。
        initial = await _capture_jpeg(sess)
        if initial:
            await send_json({"type": "frame", "data": initial})

        # screencast 路径：画面变化才推帧，这里只负责转发 + 低频同步标签页信息。
        last_snapshot = 0.0
        while is_connected():
            # 切页签 / 新开页签时 octop-browser 会重连页面级 CDP 客户端
            # （switch_to_target）。screencast 是绑在具体客户端上的，
            # 不搬过去画面就停在旧页签的最后一帧。
            current = getattr(getattr(sess, "_internal", None), "client", None)  # noqa: SLF001
            if current is not None and current is not pump.client:
                await _apply_viewport(current, width, height)
                await pump.stop()
                replacement = _ScreencastPump(current)
                if not await replacement.start(width=width, height=height):
                    logger.info(
                        "screencast restart failed after tab switch; polling instead"
                    )
                    pump = None
                    break
                pump = replacement
                # 新页签可能是静态的（screencast 不会主动推帧），补一帧。
                switched = await _capture_jpeg(sess)
                if switched:
                    await send_json({"type": "frame", "data": switched})

            now = time.monotonic()
            if now - last_snapshot >= _SESSION_INTERVAL_S:
                await _send_session_snapshot(send_json, profile, sess=sess)
                last_snapshot = now

            frame = await pump.next_frame(_SCREENCAST_IDLE_WAIT_S)
            if frame:
                await send_json({"type": "frame", "data": frame})

        if pump is None and is_connected():
            await _poll_frames(
                send_json, is_connected, sess, profile, listen_only=listen_only
            )
    finally:
        if pump is not None:
            await pump.stop()


class _ScreencastPump:
    """CDP ``Page.startScreencast`` → latest-frame handoff.

    轮询 ``Page.captureScreenshot`` 每帧都要 CDP 往返 + 整页 JPEG 编码（实测
    ~377ms），再加固定 sleep，只能到 1.6fps。``Page.startScreencast`` 由
    Chromium 在画面变化时主动推帧并等待 ack，静止页面几乎零开销，交互时能到
    20-30fps。

    帧做「最新覆盖」处理：WS 发得比页面变得慢时丢弃中间帧，而不是排队，
    这样输入到画面的延迟是有界的。
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self._latest: str | None = None
        self._wake = asyncio.Event()
        self._listener: Any = None

    @property
    def client(self) -> Any:
        """The CDP client this pump is bound to (tabs switch → new client)."""
        return self._client

    async def _on_frame(self, params: dict[str, Any]) -> None:
        session_id = params.get("sessionId")
        if session_id is not None:
            try:
                await self._client.send(
                    "Page.screencastFrameAck",
                    {"sessionId": session_id},
                )
            except Exception as exc:  # noqa: BLE001 - ack 失败不该杀掉推流
                logger.debug("screencast ack failed: %s", exc)
        data = params.get("data")
        if data:
            self._latest = str(data)
            self._wake.set()

    async def start(self, *, width: int, height: int) -> bool:
        """Return True when Chromium accepted the screencast request."""
        with contextlib.suppress(Exception):
            await self._client.send("Page.enable")
        self._listener = self._on_frame
        self._client.on("Page.screencastFrame", self._listener)
        try:
            await self._client.send(
                "Page.startScreencast",
                {
                    "format": "jpeg",
                    "quality": _SCREENCAST_QUALITY,
                    "maxWidth": max(320, int(width)),
                    "maxHeight": max(240, int(height)),
                    "everyNthFrame": 1,
                },
            )
        except Exception as exc:  # noqa: BLE001 - 回落到轮询
            logger.info("screencast unavailable, falling back to polling: %s", exc)
            with contextlib.suppress(Exception):
                self._client.off("Page.screencastFrame", self._listener)
            self._listener = None
            return False
        return True

    async def next_frame(self, timeout: float) -> str | None:
        """Wait for the next pushed frame; ``None`` on timeout (idle page)."""
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return None
        self._wake.clear()
        frame = self._latest
        self._latest = None
        return frame

    async def stop(self) -> None:
        if self._listener is not None:
            with contextlib.suppress(Exception):
                self._client.off("Page.screencastFrame", self._listener)
            self._listener = None
        with contextlib.suppress(Exception):
            await self._client.send("Page.stopScreencast")


async def _listen_state_loop(
    send_json: Any,
    is_connected: Any,
    profile: str,
) -> None:
    """Push session_update events without launching Chrome or capturing frames.

    Re-resolves the harness registry each tick so a browser started later by
    the agent becomes visible without reconnecting. Idle (no session) ticks
    use a longer interval to avoid a request/render storm on the dashboard.
    """
    await send_json({"type": "status", "status": "streaming"})

    while is_connected():
        sess = await resolve_harness_session(profile, create=False)
        await _send_session_snapshot(send_json, profile, sess=sess)
        await asyncio.sleep(_SESSION_INTERVAL_S if sess is not None else 2.0)


_CDP_BUTTON_MASK = {"left": 1, "right": 2, "middle": 4, "none": 0}


def _cdp_button(raw: object) -> str:
    name = str(raw or "left").lower()
    return name if name in _CDP_BUTTON_MASK else "left"


def _cdp_buttons(msg: dict[str, Any], *, button: str, event: str) -> int:
    if "buttons" in msg and msg["buttons"] is not None:
        try:
            return max(0, int(msg["buttons"]))
        except (TypeError, ValueError):
            pass
    if event == "mouseup" or button == "none":
        return 0
    return _CDP_BUTTON_MASK.get(button, 0)


async def _dispatch_mouse(
    sess: Any,
    *,
    event_type: str,
    x: int,
    y: int,
    button: str = "none",
    buttons: int = 0,
    click_count: int = 0,
) -> None:
    params: dict[str, Any] = {
        "type": event_type,
        "x": x,
        "y": y,
        "button": button,
        "buttons": buttons,
    }
    if click_count:
        params["clickCount"] = click_count
    await sess._internal.client.send("Input.dispatchMouseEvent", params)  # noqa: SLF001


def _cdp_click_count(msg: dict[str, Any]) -> int:
    raw = msg.get("clickCount", msg.get("click_count", 1))
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        return 1


_KEY_CODES = {
    "Backspace": 8,
    "Tab": 9,
    "Enter": 13,
    "Escape": 27,
    "PageUp": 33,
    "PageDown": 34,
    "End": 35,
    "Home": 36,
    "ArrowLeft": 37,
    "ArrowUp": 38,
    "ArrowRight": 39,
    "ArrowDown": 40,
    "Delete": 46,
}


async def _dispatch_key(sess: Any, msg: dict[str, Any]) -> None:
    key = str(msg.get("key") or "")
    if not key or key in {"Process", "Dead", "Unidentified"}:
        return
    modifiers = sum(
        bit
        for field, bit in (("altKey", 1), ("ctrlKey", 2), ("metaKey", 4), ("shiftKey", 8))
        if msg.get(field)
    )
    key_code = _KEY_CODES.get(key, ord(key.upper()) if len(key) == 1 and key.isascii() else 0)
    params: dict[str, Any] = {
        "key": key,
        "code": str(msg.get("code") or key),
        "windowsVirtualKeyCode": int(msg.get("keyCode") or key_code),
        "modifiers": modifiers,
    }
    down = {**params, "type": "rawKeyDown", "autoRepeat": bool(msg.get("repeat"))}
    if key == "Enter":
        down.update(type="keyDown", text="\r", unmodifiedText="\r")
    if key.lower() == "a" and modifiers & 6 and not modifiers & 1:
        # Chromium's native editing shortcuts depend on the server OS. Keep
        # Ctrl+A / Cmd+A working when the dashboard and Chrome run on different OSes.
        down["commands"] = ["selectAll"]
    await sess._internal.client.send("Input.dispatchKeyEvent", down)  # noqa: SLF001
    await sess._internal.client.send(  # noqa: SLF001
        "Input.dispatchKeyEvent", {**params, "type": "keyUp"}
    )


async def _handle_client_event(sess: Any, msg: dict[str, Any]) -> None:
    t = msg.get("type")
    if t == "navigate":
        url = _normalize_nav_url(str(msg.get("url") or ""))
        if url:
            await sess.navigate(url)
    elif t == "goback":
        await sess.go_back()
    elif t == "goforward":
        await sess.go_forward()
    elif t == "reload":
        await sess.reload()
    elif t == "click":
        await sess.click(x=int(msg.get("x") or 0), y=int(msg.get("y") or 0))
    elif t == "dblclick":
        x, y = int(msg.get("x") or 0), int(msg.get("y") or 0)
        await sess.click(x=x, y=y)
        await sess.click(x=x, y=y)
    elif t in ("mousedown", "mouseup", "mousemove"):
        x, y = int(msg.get("x") or 0), int(msg.get("y") or 0)
        button = _cdp_button(msg.get("button"))
        buttons = _cdp_buttons(msg, button=button, event=str(t))
        click_count = _cdp_click_count(msg)
        if t == "mousedown":
            await _dispatch_mouse(
                sess,
                event_type="mousePressed",
                x=x,
                y=y,
                button=button if button != "none" else "left",
                buttons=buttons or _CDP_BUTTON_MASK.get(button, 1),
                click_count=click_count,
            )
        elif t == "mouseup":
            await _dispatch_mouse(
                sess,
                event_type="mouseReleased",
                x=x,
                y=y,
                button=button if button != "none" else "left",
                buttons=0,
                click_count=click_count,
            )
        else:
            await _dispatch_mouse(
                sess,
                event_type="mouseMoved",
                x=x,
                y=y,
                button=button,
                buttons=buttons,
            )
    elif t == "scroll":
        delta_x = float(msg.get("deltaX") or msg.get("delta_x") or 0)
        delta_y = float(msg.get("deltaY") or msg.get("delta_y") or 0)
        x = int(msg.get("x") or 0)
        y = int(msg.get("y") or 0)
        if abs(delta_x) > 0.5 or abs(delta_y) > 0.5:
            with contextlib.suppress(Exception):
                await _dispatch_mouse(sess, event_type="mouseMoved", x=x, y=y)
                await sess._internal.client.send(  # noqa: SLF001
                    "Input.dispatchMouseEvent",
                    {
                        "type": "mouseWheel",
                        "x": x,
                        "y": y,
                        "deltaX": delta_x,
                        "deltaY": delta_y,
                    },
                )
        else:
            direction = "down" if delta_y > 0 else "up"
            amount = max(int(abs(delta_y)), 50)
            await sess.scroll(direction=direction, amount=amount)
    elif t == "type":
        text = str(msg.get("text") or "")
        if text:
            # Committed IME / pasted text is one insertion, not one CDP round
            # trip per character. The page's input event still reaches the recorder.
            await sess._internal.client.send("Input.insertText", {"text": text})  # noqa: SLF001
    elif t == "keydown":
        await _dispatch_key(sess, msg)
    elif t == "tab_switch":
        tab_id = msg.get("tab_id")
        if tab_id is not None:
            await sess.switch_tab(str(tab_id))
    elif t == "tab_close":
        tab_id = msg.get("tab_id")
        if tab_id is not None:
            await sess.close_tab(str(tab_id))
    elif t == "tab_new":
        await sess.new_tab()
    elif t == "resize":
        w = int(msg.get("width") or 0)
        h = int(msg.get("height") or 0)
        if w > 0 and h > 0:
            with contextlib.suppress(Exception):
                await sess._internal.client.send(  # noqa: SLF001
                    "Emulation.setDeviceMetricsOverride",
                    {
                        "width": w,
                        "height": h,
                        "deviceScaleFactor": 1,
                        "mobile": False,
                    },
                )


@router.websocket("/browser-stream/ws")
async def browser_stream_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    listen_only: int = Query(default=0),
    width: int = Query(default=1280),
    height: int = Query(default=800),
) -> None:
    server = websocket.app.state.octop_server
    if not token:
        await websocket.close(code=4001, reason="missing token")
        return
    try:
        user = resolve_user_from_token(server, token)
    except Exception as exc:
        await websocket.close(code=4001, reason=f"auth failed: {exc}")
        return

    await websocket.accept()

    async def send_json(payload: dict[str, Any]) -> None:
        await _send_json(websocket, payload)

    def is_connected() -> bool:
        return websocket.application_state == WebSocketState.CONNECTED

    async def receive_text() -> str:
        return await websocket.receive_text()

    try:
        await run_browser_stream_session(
            send_json=send_json,
            is_connected=is_connected,
            receive_text=receive_text,
            user_id=int(user.id),
            listen_only=bool(listen_only),
            default_width=width,
            default_height=height,
        )
    except WebSocketDisconnect:
        pass
    finally:
        if websocket.application_state == WebSocketState.CONNECTED:
            with contextlib.suppress(Exception):
                await websocket.close()


async def run_browser_stream_session(
    *,
    send_json: Any,
    is_connected: Any,
    receive_text: Any,
    user_id: int,
    listen_only: bool = False,
    default_width: int = 1280,
    default_height: int = 800,
    start_msg: dict[str, Any] | None = None,
) -> None:
    """Run one screencast / listen-only session over arbitrary send/receive hooks.

    Used by the local dashboard WebSocket and by Bridge peer relay so both share
    the same Chrome / harness lifecycle.
    """
    sess: Any | None = None
    profile = user_browser_profile(user_id)
    stream_task: asyncio.Task[None] | None = None

    try:
        if start_msg is None:
            raw = await asyncio.wait_for(receive_text(), timeout=15.0)
            start_msg = json.loads(raw)
        if not isinstance(start_msg, dict) or start_msg.get("type") != "start":
            await send_json({"type": "error", "message": "expected start message"})
            return

        if listen_only:
            stream_task = asyncio.create_task(_listen_state_loop(send_json, is_connected, profile))
        else:
            sess = await resolve_harness_session(profile)
            assert sess is not None  # create=True always returns or raises

            start_url = _normalize_nav_url(str(start_msg.get("url") or ""))
            if start_url and start_url not in {"about:blank"}:
                try:
                    await sess.navigate(start_url)
                except Exception as exc:
                    logger.warning("initial navigate to %s failed: %s", start_url, exc)
                    await send_json(
                        {
                            "type": "error",
                            "message": f"导航到 {start_url} 失败：{exc}",
                        },
                    )

            vw = int(start_msg.get("width") or default_width)
            vh = int(start_msg.get("height") or default_height)
            if vw > 0 and vh > 0:
                with contextlib.suppress(Exception):
                    await sess._internal.client.send(  # noqa: SLF001
                        "Emulation.setDeviceMetricsOverride",
                        {
                            "width": vw,
                            "height": vh,
                            "deviceScaleFactor": 1,
                            "mobile": False,
                        },
                    )

            stream_task = asyncio.create_task(
                _stream_loop(
                    send_json,
                    is_connected,
                    sess,
                    profile,
                    listen_only=False,
                    width=vw,
                    height=vh,
                )
            )

        while is_connected():
            try:
                raw = await receive_text()
            except WebSocketDisconnect:
                break
            try:
                msg = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "stop":
                break
            if sess is not None:
                with contextlib.suppress(Exception):
                    await _handle_client_event(sess, msg)
    except TimeoutError:
        await send_json({"type": "error", "message": "timed out waiting for start"})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.exception("browser stream failed")
        if is_connected():
            await send_json({"type": "error", "message": str(exc)})
            await send_json({"type": "status", "status": "error"})
    finally:
        if stream_task is not None:
            stream_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stream_task
