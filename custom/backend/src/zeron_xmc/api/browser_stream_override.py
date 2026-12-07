"""Browser stream WebSocket override: default tab URL & deadlock-free navigation."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from octop.api.deps import resolve_user_from_token
from octop.api.routers.browser import stream as _upstream_stream
from octop.api.routers.browser.harness import (
    harness_page_url,
    resolve_harness_session,
)
from octop.infra.utils.browser_media import user_browser_profile
from starlette.websockets import WebSocketState

logger = logging.getLogger(__name__)

DEFAULT_BROWSER_TAB_URL = "https://agent.gshbzw.com/"
_BLANK_URLS = frozenset({"", "about:blank", "chrome://newtab/", "chrome://newtab"})
_FRAME_INTERVAL_S = 1 / 12
_SESSION_INTERVAL_S = 1.0


def _is_blank_url(url: str | None) -> bool:
    return (url or "").strip().lower() in _BLANK_URLS


async def _stream_loop_guarded(
    send_json: Any,
    is_connected: Any,
    get_session: Any,
    profile: str,
    nav_idle: asyncio.Event,
) -> None:
    """Push frames and session snapshots while pausing CDP screenshots during navigation."""
    await send_json({"type": "status", "status": "browser_started"})
    await send_json({"type": "status", "status": "streaming"})

    next_snapshot = 0.0
    while is_connected():
        started = time.monotonic()
        sess = get_session()
        if sess is not None and nav_idle.is_set():
            if started >= next_snapshot:
                await _upstream_stream._send_session_snapshot(  # noqa: SLF001
                    send_json,
                    profile,
                    sess=sess,
                )
                next_snapshot = started + _SESSION_INTERVAL_S

            frame = await _upstream_stream._capture_jpeg(sess)  # noqa: SLF001
            if frame:
                await send_json({"type": "frame", "data": frame})

        await asyncio.sleep(max(0.02, _FRAME_INTERVAL_S - (time.monotonic() - started)))


async def _recover_session(profile: str) -> Any:
    """Evict a wedged CDP session and relaunch a clean browser instance."""
    with contextlib.suppress(Exception):
        from octop_browser.tool_interface import _registry

        old = _registry.pop(profile, None)
        if old is not None:
            await old.close(kill=True)
    return await resolve_harness_session(profile)


async def _safe_navigate(
    sess_holder: dict[str, Any],
    profile: str,
    target_url: str,
    *,
    send_json: Any,
    nav_idle: asyncio.Event,
    vw: int,
    vh: int,
) -> None:
    """Navigate *sess* while pausing frame capture, auto-recovering if CDP timed out."""
    url = _upstream_stream._normalize_nav_url(target_url)  # noqa: SLF001
    if not url:
        return
    nav_idle.clear()
    try:
        sess = sess_holder["sess"]
        res = await sess.navigate(url)
        if getattr(res, "error", None):
            logger.warning("browser navigate error for %s: %s", url, res.error)
    except Exception as exc:
        logger.warning("browser navigate failed for %s (%s); recovering session", url, exc)
        try:
            fresh = await _recover_session(profile)
            if fresh is not None:
                sess_holder["sess"] = fresh
                if vw > 0 and vh > 0:
                    with contextlib.suppress(Exception):
                        await fresh._internal.client.send(  # noqa: SLF001
                            "Emulation.setDeviceMetricsOverride",
                            {
                                "width": vw,
                                "height": vh,
                                "deviceScaleFactor": 1,
                                "mobile": False,
                            },
                        )
                await fresh.navigate(url)
        except Exception as retry_exc:
            logger.warning("browser recovery navigate to %s failed: %s", url, retry_exc)
            await send_json(
                {
                    "type": "error",
                    "message": f"导航到 {url} 失败：{retry_exc}",
                }
            )
    finally:
        nav_idle.set()
        cur_sess = sess_holder.get("sess")
        if cur_sess is not None:
            with contextlib.suppress(Exception):
                await _upstream_stream._send_session_snapshot(  # noqa: SLF001
                    send_json,
                    profile,
                    sess=cur_sess,
                )


def build_browser_stream_router() -> APIRouter:
    """Return an ``APIRouter`` overriding ``/api/browser-stream/ws``."""
    router = APIRouter(tags=["browser"])

    @router.websocket("/browser-stream/ws")
    async def zeron_browser_stream_ws(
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
            await _upstream_stream._send_json(websocket, payload)  # noqa: SLF001

        def is_connected() -> bool:
            return websocket.application_state == WebSocketState.CONNECTED

        async def receive_text() -> str:
            return await websocket.receive_text()

        if listen_only:
            try:
                await _upstream_stream.run_browser_stream_session(
                    send_json=send_json,
                    is_connected=is_connected,
                    receive_text=receive_text,
                    user_id=int(user.id),
                    listen_only=True,
                    default_width=width,
                    default_height=height,
                )
            except WebSocketDisconnect:
                pass
            finally:
                if websocket.application_state == WebSocketState.CONNECTED:
                    with contextlib.suppress(Exception):
                        await websocket.close()
            return

        profile = user_browser_profile(int(user.id))
        sess_holder: dict[str, Any] = {"sess": None}
        nav_idle = asyncio.Event()
        nav_idle.set()
        stream_task: asyncio.Task[None] | None = None
        vw, vh = width, height

        try:
            raw = await asyncio.wait_for(receive_text(), timeout=15.0)
            start_msg = json.loads(raw)
            if not isinstance(start_msg, dict) or start_msg.get("type") != "start":
                await send_json({"type": "error", "message": "expected start message"})
                return

            sess = await resolve_harness_session(profile)
            assert sess is not None
            sess_holder["sess"] = sess

            vw = int(start_msg.get("width") or width)
            vh = int(start_msg.get("height") or height)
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

            requested_url = _upstream_stream._normalize_nav_url(  # noqa: SLF001
                str(start_msg.get("url") or "")
            )
            explicit_nav = bool(start_msg.get("force_navigate"))
            current_page = await harness_page_url(sess)
            if explicit_nav and requested_url:
                await _safe_navigate(
                    sess_holder,
                    profile,
                    requested_url,
                    send_json=send_json,
                    nav_idle=nav_idle,
                    vw=vw,
                    vh=vh,
                )
            elif _is_blank_url(current_page):
                await _safe_navigate(
                    sess_holder,
                    profile,
                    requested_url or DEFAULT_BROWSER_TAB_URL,
                    send_json=send_json,
                    nav_idle=nav_idle,
                    vw=vw,
                    vh=vh,
                )

            stream_task = asyncio.create_task(
                _stream_loop_guarded(
                    send_json,
                    is_connected,
                    lambda: sess_holder.get("sess"),
                    profile,
                    nav_idle,
                )
            )

            while is_connected():
                try:
                    raw_ev = await receive_text()
                except WebSocketDisconnect:
                    break
                try:
                    msg = json.loads(raw_ev) if isinstance(raw_ev, str) else raw_ev
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue
                ev_type = msg.get("type")
                if ev_type == "stop":
                    break
                cur = sess_holder.get("sess")
                if cur is None:
                    continue

                if ev_type == "navigate":
                    nav_target = str(msg.get("url") or "").strip() or DEFAULT_BROWSER_TAB_URL
                    await _safe_navigate(
                        sess_holder,
                        profile,
                        nav_target,
                        send_json=send_json,
                        nav_idle=nav_idle,
                        vw=vw,
                        vh=vh,
                    )
                elif ev_type == "reload":
                    cur_url = await harness_page_url(cur)
                    if _is_blank_url(cur_url):
                        await _safe_navigate(
                            sess_holder,
                            profile,
                            DEFAULT_BROWSER_TAB_URL,
                            send_json=send_json,
                            nav_idle=nav_idle,
                            vw=vw,
                            vh=vh,
                        )
                    else:
                        nav_idle.clear()
                        try:
                            await cur.reload()
                        except Exception as exc:
                            logger.warning("browser reload failed: %s", exc)
                        finally:
                            nav_idle.set()
                elif ev_type == "tab_new":
                    nav_idle.clear()
                    try:
                        await cur.new_tab()
                    except Exception as exc:
                        logger.warning("browser new_tab failed: %s", exc)
                    finally:
                        nav_idle.set()
                    await _safe_navigate(
                        sess_holder,
                        profile,
                        str(msg.get("url") or "").strip() or DEFAULT_BROWSER_TAB_URL,
                        send_json=send_json,
                        nav_idle=nav_idle,
                        vw=vw,
                        vh=vh,
                    )
                else:
                    if ev_type == "resize":
                        w = int(msg.get("width") or 0)
                        h = int(msg.get("height") or 0)
                        if w > 0 and h > 0:
                            vw, vh = w, h
                    with contextlib.suppress(Exception):
                        await _upstream_stream._handle_client_event(cur, msg)  # noqa: SLF001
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
            if websocket.application_state == WebSocketState.CONNECTED:
                with contextlib.suppress(Exception):
                    await websocket.close()

    return router
