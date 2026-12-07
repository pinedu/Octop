"""Cloud-Brain-Local-Hands desktop workspace tunnel & PeerFileTarget registry.

Connects lightweight Electron desktop clients (via ``/api/ext/desktop-workspace/ws``)
to Octop's native ``TeamFileTargetMiddleware`` / ``PeerFileTarget`` protocol with
zero edits to upstream ``src/octop/``. Also provides a transparent fallback target
for ``-LocalSidecar`` / same-host local desktop execution.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import mimetypes
import os
import secrets
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from octop.infra.bridge.local_workspace import (
    open_local_workspace,
    register_peer_target,
    replace_peer_target,
)

logger = logging.getLogger(__name__)

_EXECUTE_CAP = 20_000
_DEFAULT_RPC_TIMEOUT = 120.0
_MAX_EXECUTE_TIMEOUT = 600.0
_MAX_FS_READ_BYTES = 2 * 1024 * 1024
_MAX_FS_IMAGE_BYTES = 6 * 1024 * 1024
_MAX_FS_LIST_ENTRIES = 500
_SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", ".mypy_cache"})


@dataclass(frozen=True)
class GrantedWorkspace:
    """One locally authorized project folder reported by a connected desktop client."""

    project_id: str
    local_path: str
    allow_execute: bool = True


@dataclass(frozen=True)
class ResolvedWorkspaceTarget:
    """Active target ready to stamp onto a chat turn or serve right-dock FS requests."""

    token: str
    project_id: str
    directory: str
    execute: bool
    device_id: str
    hostname: str
    platform: str
    source: str  # "tunnel" | "local-host"


@dataclass
class DesktopTunnelSession:
    """One authenticated Electron desktop WebSocket session."""

    session_id: str
    user_id: int
    device_id: str
    hostname: str
    platform: str
    ws: Any
    connected_at: int = field(default_factory=lambda: int(time.time()))
    last_seen_at: int = field(default_factory=lambda: int(time.time()))
    granted_projects: dict[str, GrantedWorkspace] = field(default_factory=dict)
    _send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _waiters: dict[str, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)
    closed: bool = False

    async def send_json(self, payload: dict[str, Any]) -> None:
        if self.closed:
            raise RuntimeError("desktop workspace tunnel is closed")
        async with self._send_lock:
            await self.ws.send_json(payload)

    def expect_workspace_result(self, req_id: str) -> asyncio.Future[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._waiters[req_id] = fut
        return fut

    def drop_workspace_waiter(self, req_id: str) -> None:
        self._waiters.pop(req_id, None)

    def resolve_workspace_result(self, req_id: str, payload: dict[str, Any]) -> None:
        self.last_seen_at = int(time.time())
        fut = self._waiters.pop(req_id, None)
        if fut is not None and not fut.done():
            fut.set_result(payload)

    def fail_all_waiters(self, reason: str = "desktop workspace disconnected") -> None:
        self.closed = True
        pending = list(self._waiters.values())
        self._waiters.clear()
        for fut in pending:
            if not fut.done():
                fut.set_result({"ok": False, "error": reason})


@dataclass
class DesktopPeerFileTarget:
    """PeerFileTarget-compatible proxy forwarding tool calls to an Electron desktop client."""

    token: str
    project_id: str
    directory: str
    execute: bool
    session: DesktopTunnelSession
    bridge_file_target: bool = True

    async def call(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        if self.session.closed:
            raise RuntimeError("desktop workspace is disconnected")
        req_id = uuid.uuid4().hex
        fut = self.session.expect_workspace_result(req_id)
        timeout = _DEFAULT_RPC_TIMEOUT
        if op == "execute":
            raw = args.get("timeout")
            if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                timeout = min(float(raw) + 15.0, _MAX_EXECUTE_TIMEOUT)
        try:
            await self.session.send_json(
                {
                    "type": "workspace.call",
                    "id": req_id,
                    "token": self.token,
                    "project_id": self.project_id,
                    "op": op,
                    "args": args,
                }
            )
            result = await asyncio.wait_for(fut, timeout)
        except TimeoutError as exc:
            raise RuntimeError("desktop workspace call timed out") from exc
        finally:
            self.session.drop_workspace_waiter(req_id)

        if not isinstance(result, dict) or not result.get("ok"):
            message = str(result.get("error") or "") if isinstance(result, dict) else ""
            raise RuntimeError(message or "desktop workspace call failed")
        return result

    async def call_text(self, op: str, args: dict[str, Any]) -> str:
        result = await self.call(op, args)
        text = str(result.get("text") or "")
        if op == "execute" and len(text) > _EXECUTE_CAP:
            text = text[-_EXECUTE_CAP:]
        return text or "(no output)"

    async def materialize(self, file_path: str) -> Path:
        result = await self.call("materialize", {"file_path": file_path})
        raw = base64.b64decode(str(result.get("b64") or ""))
        name = Path(str(result.get("name") or "file")).name or "file"
        folder = Path(tempfile.gettempdir()) / "zeron-desktop-send"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{uuid.uuid4().hex}-{name}"
        dest.write_bytes(raw)
        return dest


def _resolve_local_host_path(root: Path, rel_path: str, *, allow_missing: bool = False) -> Path:
    root_real = root.resolve()
    cleaned = (rel_path or "").strip().replace("\\", "/")
    if cleaned in ("", ".", "./", "/"):
        return root_real
    if cleaned.startswith("/"):
        cleaned = cleaned.lstrip("/")
    candidate = root_real / cleaned
    if allow_missing:
        probe = candidate
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        probe_real = probe.resolve()
        if probe_real != root_real and root_real not in probe_real.parents:
            raise ValueError("path escapes authorized project root")
        return candidate
    real = candidate.resolve()
    if real != root_real and root_real not in real.parents:
        raise ValueError("path escapes authorized project root")
    return real


def _local_host_fs_op(directory: str, op: str, args: dict[str, Any]) -> dict[str, Any]:
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"directory does not exist: {directory}")

    if op == "fs_list":
        rel = str(args.get("path") or "")
        target = _resolve_local_host_path(root, rel)
        if not target.is_dir():
            raise NotADirectoryError(rel or ".")
        entries: list[dict[str, Any]] = []
        with os.scandir(target) as it:
            for item in it:
                if item.name in _SKIP_DIRS and item.is_dir(follow_symlinks=False):
                    continue
                try:
                    st = item.stat(follow_symlinks=False)
                except OSError:
                    continue
                is_dir = item.is_dir(follow_symlinks=False)
                rel_posix = Path(item.path).resolve().relative_to(root).as_posix()
                entries.append(
                    {
                        "name": item.name,
                        "path": rel_posix,
                        "isDir": is_dir,
                        "size": 0 if is_dir else int(st.st_size),
                        "mtimeMs": int(st.st_mtime * 1000),
                    }
                )
                if len(entries) >= _MAX_FS_LIST_ENTRIES:
                    break
        entries.sort(key=lambda e: (not e["isDir"], e["name"].lower()))
        return {
            "ok": True,
            "rootPath": str(root),
            "path": target.relative_to(root).as_posix() if target != root else "",
            "entries": entries,
        }

    if op == "fs_read":
        rel = str(args.get("path") or args.get("file_path") or "")
        target = _resolve_local_host_path(root, rel)
        if not target.is_file():
            raise FileNotFoundError(rel)
        size = target.stat().st_size
        mime, _ = mimetypes.guess_type(target.name)
        mime_type = mime or "application/octet-stream"
        if mime_type.startswith("image/"):
            if size > _MAX_FS_IMAGE_BYTES:
                return {
                    "ok": True,
                    "kind": "binary",
                    "path": target.relative_to(root).as_posix(),
                    "size": size,
                    "mimeType": mime_type,
                    "truncated": True,
                }
            b64 = base64.b64encode(target.read_bytes()).decode("ascii")
            return {
                "ok": True,
                "kind": "image",
                "path": target.relative_to(root).as_posix(),
                "size": size,
                "mimeType": mime_type,
                "dataUrl": f"data:{mime_type};base64,{b64}",
            }
        raw = target.read_bytes()[: _MAX_FS_READ_BYTES + 1]
        truncated = len(raw) > _MAX_FS_READ_BYTES
        sample = raw[:4096]
        if b"\x00" in sample:
            return {
                "ok": True,
                "kind": "binary",
                "path": target.relative_to(root).as_posix(),
                "size": size,
                "mimeType": mime_type,
            }
        content = raw[:_MAX_FS_READ_BYTES].decode("utf-8", errors="replace")
        return {
            "ok": True,
            "kind": "text",
            "path": target.relative_to(root).as_posix(),
            "size": size,
            "mimeType": mime_type,
            "content": content,
            "truncated": truncated,
        }

    if op == "fs_write":
        rel = str(args.get("path") or args.get("file_path") or "")
        content = str(args.get("content") or "")
        target = _resolve_local_host_path(root, rel, allow_missing=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        st = target.stat()
        return {
            "ok": True,
            "path": target.relative_to(root).as_posix(),
            "size": int(st.st_size),
            "mtimeMs": int(st.st_mtime * 1000),
        }

    if op == "fs_stat":
        raw_paths = args.get("paths") or []
        stats: dict[str, dict[str, Any]] = {}
        for item in raw_paths:
            if not isinstance(item, str) or not item.strip():
                continue
            try:
                target = _resolve_local_host_path(root, item)
                if target.exists():
                    st = target.stat()
                    stats[item] = {
                        "exists": True,
                        "isDir": target.is_dir(),
                        "size": 0 if target.is_dir() else int(st.st_size),
                        "mtimeMs": int(st.st_mtime * 1000),
                    }
                else:
                    stats[item] = {"exists": False, "isDir": False, "size": 0, "mtimeMs": 0}
            except Exception:
                stats[item] = {"exists": False, "isDir": False, "size": 0, "mtimeMs": 0}
        return {"ok": True, "stats": stats}

    raise ValueError(f"unsupported local fs op: {op}")


@dataclass
class LocalHostPeerFileTarget:
    """Direct local-host target used in ``-LocalSidecar`` / single-machine mode."""

    token: str
    directory: str
    execute: bool
    bridge_file_target: bool = True

    async def call(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        if op.startswith("fs_"):
            return await asyncio.to_thread(_local_host_fs_op, self.directory, op, args)
        from octop.infra.agents.acp.team_workspace_mcp import (
            TeamWorkspaceScope,
            run_workspace_tool,
        )

        grant = await asyncio.to_thread(open_local_workspace, self.directory, "zeron-local-host")
        text = await run_workspace_tool(
            op,
            args,
            scope=TeamWorkspaceScope(
                host_agent_id="",
                directory=grant.directory,
                execute=self.execute and grant.execute,
            ),
            workspace=grant.workspace,
            backend=grant.backend,
        )
        if op == "execute" and len(text) > _EXECUTE_CAP:
            text = text[-_EXECUTE_CAP:]
        return {"ok": True, "text": text}

    async def call_text(self, op: str, args: dict[str, Any]) -> str:
        result = await self.call(op, args)
        return str(result.get("text") or "(no output)")

    async def materialize(self, file_path: str) -> Path:
        root = Path(self.directory).expanduser().resolve()
        target = _resolve_local_host_path(root, file_path)
        if not target.is_file():
            raise FileNotFoundError(file_path)
        return target


class DesktopWorkspaceRegistry:
    """In-memory registry of active desktop WS tunnels and registered PeerFileTargets."""

    def __init__(self) -> None:
        # Keyed by (user_id, device_id) -> active DesktopTunnelSession
        self._sessions: dict[tuple[int, str], DesktopTunnelSession] = {}
        # Stable per-(user_id, device_id, project_id) PeerFileTarget token
        self._tokens: dict[tuple[int, str, str], str] = {}
        # Local-host tokens for LocalSidecar fallback
        self._local_tokens: dict[tuple[int, str, str], str] = {}

    def register_session(
        self,
        *,
        user_id: int,
        device_id: str,
        hostname: str,
        platform: str,
        ws: Any,
        grants: list[GrantedWorkspace] | None = None,
    ) -> DesktopTunnelSession:
        key = (int(user_id), device_id.strip())
        previous = self._sessions.get(key)
        if previous is not None:
            previous.fail_all_waiters("replaced by newer desktop connection")

        session = DesktopTunnelSession(
            session_id=uuid.uuid4().hex,
            user_id=int(user_id),
            device_id=device_id.strip(),
            hostname=hostname.strip(),
            platform=platform.strip(),
            ws=ws,
        )
        self._sessions[key] = session
        if grants:
            self.update_grants(session, grants)
        logger.info(
            "zeron_xmc: desktop workspace tunnel connected user=%s device=%s grants=%d",
            user_id,
            device_id,
            len(session.granted_projects),
        )
        return session

    def unregister_session(self, session: DesktopTunnelSession) -> None:
        key = (session.user_id, session.device_id)
        current = self._sessions.get(key)
        if current is session:
            self._sessions.pop(key, None)
        session.fail_all_waiters("desktop workspace disconnected")
        logger.info(
            "zeron_xmc: desktop workspace tunnel disconnected user=%s device=%s",
            session.user_id,
            session.device_id,
        )

    def update_grants(
        self,
        session: DesktopTunnelSession,
        grants: list[GrantedWorkspace],
    ) -> None:
        session.last_seen_at = int(time.time())
        next_map: dict[str, GrantedWorkspace] = {}
        for item in grants:
            pid = item.project_id.strip()
            path = item.local_path.strip()
            if not pid or not path:
                continue
            grant = GrantedWorkspace(
                project_id=pid,
                local_path=path,
                allow_execute=bool(item.allow_execute),
            )
            next_map[pid] = grant
            self._bind_tunnel_peer_target(session, grant)
        session.granted_projects = next_map

    def _bind_tunnel_peer_target(
        self,
        session: DesktopTunnelSession,
        grant: GrantedWorkspace,
    ) -> str:
        tkey = (session.user_id, session.device_id, grant.project_id)
        token = self._tokens.get(tkey)
        if token is None:
            token = f"zdesk_{secrets.token_urlsafe(24)}"
            self._tokens[tkey] = token
        target = DesktopPeerFileTarget(
            token=token,
            project_id=grant.project_id,
            directory=grant.local_path,
            execute=grant.allow_execute,
            session=session,
        )
        # Register / hot-swap into upstream PeerFileTarget map so TeamFileTargetMiddleware
        # resolves it seamlessly on every tool call.
        register_peer_target(
            token,
            session=session,
            directory=grant.local_path,
            execute=grant.allow_execute,
        )
        replace_peer_target(token, target)
        return token

    def _bind_local_host_target(
        self,
        *,
        user_id: int,
        project_id: str,
        directory: str,
        execute: bool,
    ) -> str:
        lkey = (int(user_id), project_id, directory)
        token = self._local_tokens.get(lkey)
        if token is None:
            token = f"zlocal_{secrets.token_urlsafe(24)}"
            self._local_tokens[lkey] = token
        target = LocalHostPeerFileTarget(
            token=token,
            directory=directory,
            execute=execute,
        )
        replace_peer_target(token, target)
        return token

    def resolve_target_for_project(
        self,
        *,
        user_id: int,
        project_id: str,
        allow_execute: bool = True,
        preferred_device_id: str | None = None,
        fallback_bindings: tuple[Any, ...] = (),
    ) -> ResolvedWorkspaceTarget | None:
        uid = int(user_id)
        pid = project_id.strip()

        # 1. Preferred device online tunnel
        if preferred_device_id:
            session = self._sessions.get((uid, preferred_device_id.strip()))
            if session is not None and not session.closed and pid in session.granted_projects:
                grant = session.granted_projects[pid]
                eff_exec = bool(allow_execute and grant.allow_execute)
                token = self._bind_tunnel_peer_target(
                    session,
                    GrantedWorkspace(pid, grant.local_path, eff_exec),
                )
                return ResolvedWorkspaceTarget(
                    token=token,
                    project_id=pid,
                    directory=grant.local_path,
                    execute=eff_exec,
                    device_id=session.device_id,
                    hostname=session.hostname,
                    platform=session.platform,
                    source="tunnel",
                )

        # 2. Any online desktop tunnel for this user that has authorized this project
        best_session: DesktopTunnelSession | None = None
        for (s_uid, _), session in self._sessions.items():
            if s_uid != uid or session.closed or pid not in session.granted_projects:
                continue
            if best_session is None or session.last_seen_at > best_session.last_seen_at:
                best_session = session
        if best_session is not None:
            grant = best_session.granted_projects[pid]
            eff_exec = bool(allow_execute and grant.allow_execute)
            token = self._bind_tunnel_peer_target(
                best_session,
                GrantedWorkspace(pid, grant.local_path, eff_exec),
            )
            return ResolvedWorkspaceTarget(
                token=token,
                project_id=pid,
                directory=grant.local_path,
                execute=eff_exec,
                device_id=best_session.device_id,
                hostname=best_session.hostname,
                platform=best_session.platform,
                source="tunnel",
            )

        # 3. LocalSidecar / same-host fallback when OCTOP_DESKTOP_SHELL=1 or local-host binding
        local_shell_mode = os.environ.get("OCTOP_DESKTOP_SHELL", "").strip() == "1"
        for binding in fallback_bindings:
            b_dev = str(getattr(binding, "device_id", "") or "")
            b_path = str(getattr(binding, "local_path", "") or "").strip()
            if not b_path:
                continue
            if (local_shell_mode or b_dev == "local-host") and Path(b_path).expanduser().is_dir():
                resolved_dir = str(Path(b_path).expanduser().resolve())
                token = self._bind_local_host_target(
                    user_id=uid,
                    project_id=pid,
                    directory=resolved_dir,
                    execute=allow_execute,
                )
                return ResolvedWorkspaceTarget(
                    token=token,
                    project_id=pid,
                    directory=resolved_dir,
                    execute=allow_execute,
                    device_id=b_dev or "local-host",
                    hostname=str(getattr(binding, "hostname", "") or "localhost"),
                    platform=str(getattr(binding, "platform", "") or os.name),
                    source="local-host",
                )

        return None

    def online_status_for_user(
        self,
        user_id: int,
        *,
        projects: list[Any] | None = None,
    ) -> dict[str, dict[str, Any]]:
        uid = int(user_id)
        status_by_project: dict[str, dict[str, Any]] = {}
        for (s_uid, _), session in self._sessions.items():
            if s_uid != uid or session.closed:
                continue
            for pid, grant in session.granted_projects.items():
                prev = status_by_project.get(pid)
                if prev is not None and int(prev["last_seen_at"]) >= session.last_seen_at:
                    continue
                status_by_project[pid] = {
                    "online": True,
                    "source": "tunnel",
                    "device_id": session.device_id,
                    "hostname": session.hostname,
                    "platform": session.platform,
                    "local_path": grant.local_path,
                    "allow_execute": grant.allow_execute,
                    "last_seen_at": session.last_seen_at,
                }

        local_shell_mode = os.environ.get("OCTOP_DESKTOP_SHELL", "").strip() == "1"
        for project in projects or []:
            pid = str(getattr(project, "project_id", ""))
            if not pid or pid in status_by_project:
                continue
            for binding in getattr(project, "bindings", ()):
                b_dev = str(getattr(binding, "device_id", "") or "")
                b_path = str(getattr(binding, "local_path", "") or "").strip()
                if (
                    b_path
                    and (local_shell_mode or b_dev == "local-host")
                    and Path(b_path).expanduser().is_dir()
                ):
                    status_by_project[pid] = {
                        "online": True,
                        "source": "local-host",
                        "device_id": b_dev or "local-host",
                        "hostname": str(getattr(binding, "hostname", "") or "localhost"),
                        "platform": str(getattr(binding, "platform", "") or os.name),
                        "local_path": str(Path(b_path).expanduser().resolve()),
                        "allow_execute": bool(getattr(project, "allow_execute", True)),
                        "last_seen_at": int(time.time()),
                    }
                    break
        return status_by_project

    def connected_devices_for_user(self, user_id: int) -> list[dict[str, Any]]:
        uid = int(user_id)
        return [
            {
                "device_id": s.device_id,
                "hostname": s.hostname,
                "platform": s.platform,
                "connected_at": s.connected_at,
                "last_seen_at": s.last_seen_at,
                "project_ids": sorted(s.granted_projects.keys()),
            }
            for (s_uid, _), s in self._sessions.items()
            if s_uid == uid and not s.closed
        ]

    async def proxy_fs_op(
        self,
        *,
        user_id: int,
        project_id: str,
        op: str,
        args: dict[str, Any],
        preferred_device_id: str | None = None,
        fallback_bindings: tuple[Any, ...] = (),
    ) -> dict[str, Any]:
        resolved = self.resolve_target_for_project(
            user_id=user_id,
            project_id=project_id,
            preferred_device_id=preferred_device_id,
            fallback_bindings=fallback_bindings,
        )
        if resolved is None:
            raise RuntimeError("DESKTOP_WORKSPACE_OFFLINE")
        from octop.infra.bridge.local_workspace import lookup_peer_target

        target = lookup_peer_target(resolved.token)
        if target is None:
            raise RuntimeError("DESKTOP_WORKSPACE_OFFLINE")
        return await target.call(op, args)

    async def shutdown_all(self) -> None:
        sessions = list(self._sessions.values())
        self._sessions.clear()
        for session in sessions:
            session.fail_all_waiters("server shutting down")
            with contextlib.suppress(Exception):
                await session.ws.close(code=1001, reason="server shutting down")
