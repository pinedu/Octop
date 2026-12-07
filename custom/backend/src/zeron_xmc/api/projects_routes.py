"""Project Workspace REST endpoints and Electron Desktop Workspace WebSocket tunnel."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from octop.api.deps import current_user, get_server, resolve_user_from_token
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.gateway.threads import thread_visible_to
from octop.infra.server import OctopServer
from octop.infra.users.identity import User
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketState

from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo
from zeron_xmc.desktop_tunnel import DesktopWorkspaceRegistry, GrantedWorkspace
from zeron_xmc.errors import (
    ZeronXmcError,
    desktop_workspace_offline_error,
    project_not_found_error,
)
from zeron_xmc.projects_repo import ProjectRecord, ProjectWorkspaceRepo, ThreadProjectRecord

logger = logging.getLogger(__name__)


class ProjectCreateBody(BaseModel):
    """Create a project workspace (optionally bound to a local desktop folder)."""

    name: str = Field(..., min_length=1, max_length=120, description="Project display name.")
    default_agent_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional default expert/agent id for new chats in this project.",
    )
    allow_execute: bool = Field(
        default=True,
        description="Whether shell command execution is allowed inside this project.",
    )
    device_id: str | None = Field(
        default=None,
        max_length=128,
        description="Desktop device id binding this project to a local folder.",
    )
    local_path: str | None = Field(
        default=None,
        max_length=1024,
        description="Absolute local folder path on the binding desktop device.",
    )
    hostname: str = Field(default="", max_length=128)
    platform: str = Field(default="", max_length=32)
    reuse_existing: bool = Field(
        default=True,
        description="If True and (device_id, local_path) already belongs to a project, reuse it.",
    )


class ProjectUpdateBody(BaseModel):
    """Partial update for a project workspace."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    default_agent_id: str | None = Field(default=None, max_length=128)
    clear_default_agent: bool = Field(
        default=False,
        description="Explicitly clear default_agent_id to null.",
    )
    allow_execute: bool | None = None


class ProjectBindingUpsertBody(BaseModel):
    """Bind or rebind a project to a local folder on a desktop device."""

    device_id: str = Field(..., min_length=1, max_length=128)
    local_path: str = Field(..., min_length=1, max_length=1024)
    hostname: str = Field(default="", max_length=128)
    platform: str = Field(default="", max_length=32)


class AssignThreadBody(BaseModel):
    """Assign a conversation thread to a project workspace."""

    agent_id: str = Field(default="", max_length=128)
    execution_mode: Literal["local", "cloud"] | None = None


class ThreadModeBody(BaseModel):
    """Switch a project thread between local folder execution and cloud fallback."""

    execution_mode: Literal["local", "cloud"]


class ProjectFileWriteBody(BaseModel):
    """Save edited text content back to a local project file."""

    path: str = Field(..., min_length=1, max_length=1024)
    content: str = Field(default="")


class ProjectFsStatBody(BaseModel):
    """Batch stat check for deliverable files inside a local project."""

    paths: list[str] = Field(default_factory=list, max_length=200)


def _serialize_project(
    project: ProjectRecord,
    *,
    online_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    online = online_map.get(project.project_id)
    return {
        "project_id": project.project_id,
        "name": project.name,
        "default_agent_id": project.default_agent_id,
        "allow_execute": project.allow_execute,
        "sort_order": project.sort_order,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "bindings": [
            {
                "device_id": b.device_id,
                "hostname": b.hostname,
                "platform": b.platform,
                "local_path": b.local_path,
                "last_seen_at": b.last_seen_at,
                "updated_at": b.updated_at,
            }
            for b in project.bindings
        ],
        "online": bool(online and online.get("online")),
        "active_device_id": online.get("device_id") if online else None,
        "active_local_path": online.get("local_path") if online else None,
        "active_source": online.get("source") if online else None,
    }


def _serialize_assignment(record: ThreadProjectRecord) -> dict[str, Any]:
    return {
        "thread_id": record.thread_id,
        "project_id": record.project_id,
        "agent_id": record.agent_id,
        "execution_mode": record.execution_mode,
        "assigned_at": record.assigned_at,
        "updated_at": record.updated_at,
    }


def _parse_grants(raw: Any) -> list[GrantedWorkspace]:
    if not isinstance(raw, list):
        return []
    out: list[GrantedWorkspace] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("project_id") or item.get("projectId") or "").strip()
        path = str(item.get("local_path") or item.get("localPath") or "").strip()
        if not pid or not path:
            continue
        allow_exec = item.get("allow_execute")
        if allow_exec is None:
            allow_exec = item.get("allowExecute", True)
        out.append(
            GrantedWorkspace(
                project_id=pid,
                local_path=path,
                allow_execute=bool(allow_exec),
            )
        )
    return out


def _extract_ws_token(websocket: WebSocket) -> str:
    q_token = (websocket.query_params.get("token") or "").strip()
    if q_token:
        return q_token
    auth = (websocket.headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def build_projects_router(
    *,
    migrator: ExtensionMigrator,
    registry: DesktopWorkspaceRegistry,
) -> APIRouter:
    """Create ``/projects`` and ``/desktop-workspace/ws`` routes mounted under ``/api/ext``."""
    router = APIRouter(tags=["zeron-xmc-projects"])

    @router.get("/projects", summary="List user project workspaces, bindings, and thread mappings")
    async def list_projects(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _load() -> tuple[list[ProjectRecord], list[ThreadProjectRecord]]:
            repo = ProjectWorkspaceRepo(db)
            return (
                repo.list_projects_for_user(int(user.id)),
                repo.list_thread_assignments_for_user(int(user.id)),
            )

        projects, assignments = await migrator.arun_with_self_heal(db, _load)
        online_map = registry.online_status_for_user(int(user.id), projects=projects)
        return {
            "projects": [_serialize_project(p, online_map=online_map) for p in projects],
            "thread_assignments": [_serialize_assignment(a) for a in assignments],
            "connected_devices": registry.connected_devices_for_user(int(user.id)),
        }

    @router.post("/projects", summary="Create (or reuse) a project workspace")
    async def create_project(
        body: ProjectCreateBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _create() -> tuple[ProjectRecord, bool]:
            repo = ProjectWorkspaceRepo(db)
            if body.reuse_existing and body.device_id and body.local_path:
                existing = repo.find_project_by_device_path(
                    user_id=int(user.id),
                    device_id=body.device_id,
                    local_path=body.local_path,
                    platform=body.platform,
                )
                if existing is not None:
                    return existing, True
            created = repo.create_project(
                user_id=int(user.id),
                name=body.name,
                default_agent_id=body.default_agent_id,
                allow_execute=body.allow_execute,
                device_id=body.device_id,
                local_path=body.local_path,
                hostname=body.hostname,
                platform=body.platform,
            )
            AuditEventRepo(db).record(
                actor_user_id=int(user.id),
                actor_username=user.username,
                event_type="ext.project.created",
                target=created.project_id,
                payload={
                    "name": created.name,
                    "device_id": body.device_id or "",
                    "has_local_path": bool(body.local_path),
                },
            )
            return created, False

        project, reused = await migrator.arun_with_self_heal(db, _create)
        online_map = registry.online_status_for_user(int(user.id), projects=[project])
        return {
            "project": _serialize_project(project, online_map=online_map),
            "reused": reused,
        }

    @router.patch("/projects/{project_id}", summary="Update project metadata or defaults")
    async def update_project(
        project_id: str,
        body: ProjectUpdateBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _update() -> ProjectRecord | None:
            repo = ProjectWorkspaceRepo(db)
            default_agent_arg: str | None | object = (
                None
                if body.clear_default_agent
                else (body.default_agent_id if body.default_agent_id is not None else ...)
            )
            updated = repo.update_project(
                project_id,
                user_id=int(user.id),
                name=body.name,
                default_agent_id=default_agent_arg,
                allow_execute=body.allow_execute,
            )
            if updated is not None:
                AuditEventRepo(db).record(
                    actor_user_id=int(user.id),
                    actor_username=user.username,
                    event_type="ext.project.updated",
                    target=updated.project_id,
                    payload={"name": updated.name, "allow_execute": updated.allow_execute},
                )
            return updated

        project = await migrator.arun_with_self_heal(db, _update)
        if project is None:
            raise project_not_found_error(project_id)
        online_map = registry.online_status_for_user(int(user.id), projects=[project])
        return {"project": _serialize_project(project, online_map=online_map)}

    @router.delete("/projects/{project_id}", summary="Delete a project workspace (keeps chats)")
    async def delete_project(
        project_id: str,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _delete() -> bool:
            deleted = ProjectWorkspaceRepo(db).delete_project(project_id, user_id=int(user.id))
            if deleted:
                AuditEventRepo(db).record(
                    actor_user_id=int(user.id),
                    actor_username=user.username,
                    event_type="ext.project.deleted",
                    target=project_id,
                    payload={},
                )
            return deleted

        deleted = await migrator.arun_with_self_heal(db, _delete)
        if not deleted:
            raise project_not_found_error(project_id)
        return {"ok": True, "project_id": project_id}

    @router.put(
        "/projects/{project_id}/binding",
        summary="Bind or rebind a project to a local folder on the current desktop device",
    )
    async def upsert_project_binding(
        project_id: str,
        body: ProjectBindingUpsertBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _bind() -> ProjectRecord | None:
            return ProjectWorkspaceRepo(db).upsert_binding(
                project_id=project_id,
                user_id=int(user.id),
                device_id=body.device_id,
                local_path=body.local_path,
                hostname=body.hostname,
                platform=body.platform,
            )

        project = await migrator.arun_with_self_heal(db, _bind)
        if project is None:
            raise project_not_found_error(project_id)
        online_map = registry.online_status_for_user(int(user.id), projects=[project])
        return {"project": _serialize_project(project, online_map=online_map)}

    @router.put(
        "/projects/{project_id}/threads/{thread_id}",
        summary="Assign a chat thread to a project workspace",
    )
    async def assign_thread_to_project(
        project_id: str,
        thread_id: str,
        body: AssignThreadBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        thread_row = server.services.repos.thread_repo.get(thread_id)
        if thread_row is not None and not thread_visible_to(thread_row, int(user.id)):
            raise OctopError(ErrorCode.FORBIDDEN, "thread not accessible")
        resolved_agent = (
            body.agent_id.strip()
            or (str(thread_row.agent_id) if thread_row is not None else "")
        )

        def _assign() -> ThreadProjectRecord | None:
            repo = ProjectWorkspaceRepo(db)
            proj = repo.get_project(project_id, user_id=int(user.id))
            if proj is None:
                return None
            resolved_mode: Literal["local", "cloud"] = (
                body.execution_mode
                if body.execution_mode is not None
                else ("local" if proj.bindings else "cloud")
            )
            return repo.assign_thread(
                thread_id=thread_id,
                project_id=project_id,
                user_id=int(user.id),
                agent_id=resolved_agent or (proj.default_agent_id or ""),
                execution_mode=resolved_mode,
            )

        assignment = await migrator.arun_with_self_heal(db, _assign)
        if assignment is None:
            raise project_not_found_error(project_id)
        return {"assignment": _serialize_assignment(assignment)}

    @router.delete(
        "/projects/threads/{thread_id}",
        summary="Remove a chat thread from its project (returns it to general Chats)",
    )
    async def unassign_thread(
        thread_id: str,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        removed = await migrator.arun_with_self_heal(
            db,
            lambda: ProjectWorkspaceRepo(db).unassign_thread(thread_id, user_id=int(user.id)),
        )
        return {"ok": True, "removed": removed, "thread_id": thread_id}

    @router.patch(
        "/projects/threads/{thread_id}/mode",
        summary="Switch a project thread between local folder execution and cloud fallback",
    )
    async def patch_thread_mode(
        thread_id: str,
        body: ThreadModeBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        updated = await migrator.arun_with_self_heal(
            db,
            lambda: ProjectWorkspaceRepo(db).set_thread_execution_mode(
                thread_id,
                user_id=int(user.id),
                execution_mode=body.execution_mode,
            ),
        )
        if updated is None:
            raise ZeronXmcError(
                code="THREAD_PROJECT_NOT_FOUND",
                message_zh="当前会话尚未绑定任何项目空间。",
                message_en="This conversation is not assigned to a project workspace.",
                status=404,
            )
        return {"assignment": _serialize_assignment(updated)}

    # ── Tunneled / LocalSidecar File System proxy for Right Studio Dock ────

    async def _run_project_fs_op(
        *,
        project_id: str,
        user: User,
        server: OctopServer,
        op: str,
        args: dict[str, Any],
        device_id: str | None = None,
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        project = await migrator.arun_with_self_heal(
            db,
            lambda: ProjectWorkspaceRepo(db).get_project(project_id, user_id=int(user.id)),
        )
        if project is None:
            raise project_not_found_error(project_id)
        try:
            return await registry.proxy_fs_op(
                user_id=int(user.id),
                project_id=project_id,
                op=op,
                args=args,
                preferred_device_id=device_id,
                fallback_bindings=project.bindings,
            )
        except RuntimeError as exc:
            if str(exc) == "DESKTOP_WORKSPACE_OFFLINE":
                raise desktop_workspace_offline_error(
                    project_id=project.project_id,
                    project_name=project.name,
                ) from exc
            raise ZeronXmcError(
                code="WORKSPACE_FS_ERROR",
                message_zh=f"读取本地工作区失败：{exc}",
                message_en=f"Local workspace operation failed: {exc}",
                status=400,
            ) from exc

    @router.get("/projects/{project_id}/fs/list", summary="List directory entries inside a local project")
    async def list_project_fs(
        project_id: str,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        path: str = Query("", description="Workspace-relative directory path."),
        device_id: str | None = Query(None, description="Preferred desktop device id."),
    ) -> dict[str, Any]:
        return await _run_project_fs_op(
            project_id=project_id,
            user=user,
            server=server,
            op="fs_list",
            args={"path": path},
            device_id=device_id,
        )

    @router.get("/projects/{project_id}/fs/file", summary="Read a text or image file inside a local project")
    async def read_project_fs_file(
        project_id: str,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        path: str = Query(..., description="Workspace-relative file path."),
        device_id: str | None = Query(None, description="Preferred desktop device id."),
    ) -> dict[str, Any]:
        return await _run_project_fs_op(
            project_id=project_id,
            user=user,
            server=server,
            op="fs_read",
            args={"path": path},
            device_id=device_id,
        )

    @router.put("/projects/{project_id}/fs/file", summary="Write text content to a local project file")
    async def write_project_fs_file(
        project_id: str,
        body: ProjectFileWriteBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        device_id: str | None = Query(None, description="Preferred desktop device id."),
    ) -> dict[str, Any]:
        return await _run_project_fs_op(
            project_id=project_id,
            user=user,
            server=server,
            op="fs_write",
            args={"path": body.path, "content": body.content},
            device_id=device_id,
        )

    @router.post("/projects/{project_id}/fs/stat", summary="Batch stat files inside a local project")
    async def stat_project_fs_files(
        project_id: str,
        body: ProjectFsStatBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        device_id: str | None = Query(None, description="Preferred desktop device id."),
    ) -> dict[str, Any]:
        return await _run_project_fs_op(
            project_id=project_id,
            user=user,
            server=server,
            op="fs_stat",
            args={"paths": body.paths},
            device_id=device_id,
        )

    # ── Electron Desktop Workspace Tunnel WebSocket ────────────────────────

    @router.websocket("/desktop-workspace/ws")
    async def desktop_workspace_ws(websocket: WebSocket) -> None:
        server: OctopServer | None = getattr(
            websocket.app.state, "octop_server", None
        ) or getattr(websocket.app.state, "server", None)
        if server is None or server.services is None:
            await websocket.close(code=1013, reason="server not ready")
            return
        token = _extract_ws_token(websocket)
        user: User | None = None
        if token:
            try:
                user = await asyncio.to_thread(resolve_user_from_token, server, token)
            except Exception:
                user = None
        if user is None:
            await websocket.close(code=4401, reason="unauthorized")
            return

        await websocket.accept()
        session = None
        try:
            hello = await asyncio.wait_for(websocket.receive_json(), timeout=15.0)
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                await websocket.send_json({"type": "error", "message": "expected hello frame"})
                await websocket.close(code=4400, reason="expected hello")
                return
            device_id = str(hello.get("device_id") or "").strip()
            if not device_id:
                await websocket.send_json({"type": "error", "message": "device_id required"})
                await websocket.close(code=4400, reason="device_id required")
                return
            hostname = str(hello.get("hostname") or "").strip()
            platform = str(hello.get("platform") or "").strip()
            grants = _parse_grants(hello.get("projects"))
            session = registry.register_session(
                user_id=int(user.id),
                device_id=device_id,
                hostname=hostname,
                platform=platform,
                ws=websocket,
                grants=grants,
            )
            await session.send_json(
                {
                    "type": "hello.ack",
                    "session_id": session.session_id,
                    "device_id": device_id,
                    "active_project_ids": sorted(session.granted_projects.keys()),
                }
            )

            while True:
                frame = await websocket.receive_json()
                if not isinstance(frame, dict):
                    continue
                kind = str(frame.get("type") or "")
                if kind == "ping":
                    session.last_seen_at = int(time.time())
                    await session.send_json({"type": "pong"})
                elif kind == "grants.sync":
                    next_grants = _parse_grants(frame.get("projects"))
                    registry.update_grants(session, next_grants)
                    await session.send_json(
                        {
                            "type": "grants.ack",
                            "active_project_ids": sorted(session.granted_projects.keys()),
                        }
                    )
                elif kind == "workspace.result":
                    req_id = str(frame.get("id") or "").strip()
                    if req_id:
                        session.resolve_workspace_result(req_id, frame)
        except (WebSocketDisconnect, TimeoutError):
            pass
        except Exception:
            logger.exception("zeron_xmc: desktop workspace tunnel error user=%s", user.id)
        finally:
            if session is not None:
                registry.unregister_session(session)
            if websocket.application_state == WebSocketState.CONNECTED:
                with contextlib.suppress(Exception):
                    await websocket.close()

    return router
