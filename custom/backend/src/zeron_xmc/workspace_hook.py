"""0-diff runtime hooks routing project-bound chat turns & HITL resumes to local folders.

Wraps two upstream runtime seams idempotently at extension startup:
1. ``Gateway._processor._build_dashboard_request`` — injects ``meta["bridge_file_target"]``
   when a thread is bound to a local project workspace (activating Octop's native
   ``TeamDispatchBriefingMiddleware``, ``TeamFileTargetMiddleware``, and
   ``ThreadArtifactsMiddleware``). Raises a localized offline error if the desktop
   tunnel is disconnected so files are never silently written to the cloud workspace.
2. ``AgentManager.resume_hitl`` — binds ``bind_turn_file_target(...)`` around HITL
   resumption so approved tool calls continue executing inside the local project folder.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import AsyncIterator
from typing import Any

from octop.infra.agents.teams.file_target import (
    BRIDGE_TARGET_KEY,
    DIR_KEY,
    EXECUTE_KEY,
    bind_turn_file_target,
    turn_capabilities,
)
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.server import OctopServer
from octop.infra.utils.locale import normalize_locale

from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.desktop_tunnel import DesktopWorkspaceRegistry, ResolvedWorkspaceTarget
from zeron_xmc.projects_repo import ProjectRecord, ProjectWorkspaceRepo

logger = logging.getLogger(__name__)

_PROCESSOR_HOOK_ATTR = "_zeron_project_workspace_hook_installed"
_HITL_HOOK_ATTR = "_zeron_project_hitl_hook_installed"


class DesktopWorkspaceOfflineStreamError(OctopError):
    """Stream-visible ``OctopError`` emitted cleanly over Chat WebSocket."""

    def __init__(self, *, project_id: str, project_name: str = "") -> None:
        self._project_name = project_name
        label_en = f" '{project_name}'" if project_name else ""
        super().__init__(
            ErrorCode.WORKSPACE_OP_UNSUPPORTED,
            (
                f"The local folder bound to project{label_en} is offline. "
                "Open the desktop client, rebind the folder, or switch this chat to cloud mode."
            ),
            details={
                "zeron_error_code": "DESKTOP_WORKSPACE_OFFLINE",
                "project_id": project_id,
                "project_name": project_name,
            },
        )

    def localized_message(self, locale: str = "en") -> str:
        if normalize_locale(str(locale)) == "zh":
            label = f"「{self._project_name}」" if self._project_name else ""
            return (
                f"当前项目{label}绑定的本地文件夹未连接。"
                "请打开桌面端并确保目录在线，或在输入框切换为云端继续对话。"
            )
        return self.message


def _resolve_thread_target(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    registry: DesktopWorkspaceRegistry,
    thread_id: str,
    user_id: int | None = None,
) -> tuple[ProjectRecord | None, ResolvedWorkspaceTarget | None, bool]:
    """Return ``(project, resolved_target, requires_local)`` for ``thread_id``."""
    services = getattr(server, "services", None)
    if services is None or not thread_id:
        return None, None, False
    db = services.db

    def _lookup() -> tuple[Any, ProjectRecord | None]:
        repo = ProjectWorkspaceRepo(db)
        assignment = repo.get_thread_assignment(thread_id)
        if assignment is None:
            return None, None
        owner_uid = int(user_id) if user_id is not None else int(assignment.user_id)
        project = repo.get_project(assignment.project_id, user_id=owner_uid)
        return assignment, project

    assignment, project = migrator.run_with_self_heal(db, _lookup)
    if assignment is None or project is None:
        return None, None, False
    if assignment.execution_mode == "cloud":
        return project, None, False

    resolved = registry.resolve_target_for_project(
        user_id=project.user_id,
        project_id=project.project_id,
        allow_execute=project.allow_execute,
        fallback_bindings=project.bindings,
    )
    if not project.bindings and resolved is None:
        return project, None, False
    return project, resolved, True


def _build_file_target_meta(resolved: ResolvedWorkspaceTarget) -> dict[str, Any]:
    return {
        "token": resolved.token,
        "directory": resolved.directory,
        "execute": resolved.execute,
        "capabilities": turn_capabilities(execute=resolved.execute),
    }


def install_project_workspace_hooks(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    registry: DesktopWorkspaceRegistry,
) -> bool:
    """Install 0-diff hooks on ``Gateway._processor`` and ``AgentManager.resume_hitl``."""
    runtime = getattr(server, "app_runtime", None)
    gateway = getattr(runtime, "gateway", None) if runtime is not None else None
    processor = getattr(gateway, "_processor", None) if gateway is not None else None
    agent_mgr = getattr(runtime, "agent_registry", None) if runtime is not None else None

    installed_any = False

    if processor is not None and not getattr(processor, _PROCESSOR_HOOK_ATTR, False):
        orig_build = processor._build_dashboard_request

        @functools.wraps(orig_build)
        async def _wrapped_build_dashboard_request(
            msg: Any,
            *,
            agent_id: str,
            user_id: int,
            session_key: str,
            thread_id: str,
            meta: dict[str, Any],
        ) -> dict[str, Any]:
            if not isinstance((meta or {}).get("bridge_file_target"), dict):
                project, resolved, requires_local = await asyncio.to_thread(
                    _resolve_thread_target,
                    server,
                    migrator=migrator,
                    registry=registry,
                    thread_id=thread_id,
                    user_id=user_id,
                )
                if requires_local:
                    if resolved is None:
                        raise DesktopWorkspaceOfflineStreamError(
                            project_id=project.project_id if project is not None else "",
                            project_name=project.name if project is not None else "",
                        )
                    meta = {
                        **(meta or {}),
                        "bridge_file_target": _build_file_target_meta(resolved),
                    }
            return await orig_build(
                msg,
                agent_id=agent_id,
                user_id=user_id,
                session_key=session_key,
                thread_id=thread_id,
                meta=meta,
            )

        processor._build_dashboard_request = _wrapped_build_dashboard_request
        setattr(processor, _PROCESSOR_HOOK_ATTR, True)
        installed_any = True
        logger.info("zeron_xmc: installed 0-diff project workspace hook on GlobalProcessor")

    if agent_mgr is not None and not getattr(agent_mgr, _HITL_HOOK_ATTR, False):
        orig_resume = agent_mgr.resume_hitl

        @functools.wraps(orig_resume)
        async def _wrapped_resume_hitl(
            agent_id: str,
            thread_id: str,
            decisions: list[dict[str, Any]],
        ) -> AsyncIterator[Any]:
            project, resolved, requires_local = await asyncio.to_thread(
                _resolve_thread_target,
                server,
                migrator=migrator,
                registry=registry,
                thread_id=thread_id,
                user_id=None,
            )
            if requires_local:
                if resolved is None:
                    raise DesktopWorkspaceOfflineStreamError(
                        project_id=project.project_id if project is not None else "",
                        project_name=project.name if project is not None else "",
                    )
                req = {
                    "configurable": {
                        DIR_KEY: resolved.directory,
                        BRIDGE_TARGET_KEY: resolved.token,
                        EXECUTE_KEY: "1" if resolved.execute else "0",
                    }
                }
                with bind_turn_file_target(req):
                    async for chunk in orig_resume(agent_id, thread_id, decisions):
                        yield chunk
                return

            async for chunk in orig_resume(agent_id, thread_id, decisions):
                yield chunk

        agent_mgr.resume_hitl = _wrapped_resume_hitl
        setattr(agent_mgr, _HITL_HOOK_ATTR, True)
        installed_any = True
        logger.info("zeron_xmc: installed 0-diff HITL resume hook on AgentManager")

    return installed_any
