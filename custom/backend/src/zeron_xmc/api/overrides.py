"""Upstream route overrides, self-update guard, backup restore hook, and CORS."""

from __future__ import annotations

import copy
import logging
import os
import re
import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute, APIWebSocketRoute
from octop.api.deps import (
    ACCESS_TOKEN_RESPONSE_HEADER,
    current_user,
    get_server,
    require_permission,
)
from octop.api.routers import agents as _upstream_agents_router
from octop.api.routers import connectors as _upstream_connectors_router
from octop.api.routers import teams as _upstream_teams_router
from octop.api.routers import workspace as _upstream_workspace_router
from octop.api.routers.providers import _public_row as _upstream_public_provider_row
from octop.infra.agents.providers.presets import load_provider_presets
from octop.infra.server import OctopServer
from octop.infra.setup.self_update import (
    get_editable_path,
    get_local_version,
    green_packages_dir,
)
from octop.infra.setup.service import detect_service_mode
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from zeron_xmc.api.browser_stream_override import build_browser_stream_router
from zeron_xmc.api.experts_override import build_aec_experts_override_router
from zeron_xmc.api.middleware import PLATFORM_HEADER
from zeron_xmc.builtin_provisioning import (
    default_assistant_agent_id,
    is_builtin_team_member_agent_id,
    team_agent_id,
)
from zeron_xmc.capability_visibility import get_disabled_connector_kinds
from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.errors import ZeronXmcError
from zeron_xmc.model_access import (
    allowed_resolved_models_for_user,
    resolve_active_model_for_user,
)
from zeron_xmc.workspace_sanitize import (
    is_hidden_workspace_entry,
    sanitize_workspace_text,
)

logger = logging.getLogger(__name__)

_BACKUP_RESTORE_PATH_RE = re.compile(r"^/api/admin/backup/files/[^/]+/restore$")


def _route_override_keys(entry: Any) -> set[tuple[str, str]]:
    """Extract ``(full_path, method)`` pairs from an ``APIRoute``, ``APIWebSocketRoute``, or ``_IncludedRouter``."""
    if isinstance(entry, APIRoute):
        return {(entry.path, method) for method in (entry.methods or set())}
    if isinstance(entry, APIWebSocketRoute):
        return {(entry.path, "WEBSOCKET")}
    effective_contexts = getattr(entry, "effective_route_contexts", None)
    if callable(effective_contexts):
        keys: set[tuple[str, str]] = set()
        for ctx in effective_contexts():
            orig = getattr(ctx, "original_route", None)
            path = getattr(ctx, "path", None) or getattr(orig, "path", None)
            if isinstance(orig, APIRoute) and path:
                for method in orig.methods or set():
                    keys.add((path, method))
            elif isinstance(orig, APIWebSocketRoute) and path:
                keys.add((path, "WEBSOCKET"))
        return keys
    return set()


def _filter_included_router(
    entry: Any,
    override_keys: set[tuple[str, str]],
    *,
    prefix: str = "",
) -> Any | None:
    """Return a non-mutating copy of a FastAPI ``_IncludedRouter`` minus overridden routes."""
    if not (_route_override_keys(entry) & override_keys):
        return entry

    include_ctx = getattr(entry, "include_context", None)
    orig_router = getattr(entry, "original_router", None)
    if include_ctx is None or orig_router is None:
        return None

    combined_prefix = f"{prefix}{getattr(include_ctx, 'prefix', '')}"
    kept_children: list[Any] = []
    for child in orig_router.routes:
        if isinstance(child, APIRoute):
            full_path = f"{combined_prefix}{child.path}"
            child_keys = {(full_path, method) for method in (child.methods or set())}
            if child_keys & override_keys:
                continue
            kept_children.append(child)
        elif isinstance(child, APIWebSocketRoute):
            full_path = f"{combined_prefix}{child.path}"
            if (full_path, "WEBSOCKET") in override_keys:
                continue
            kept_children.append(child)
        elif hasattr(child, "original_router") and hasattr(child, "include_context"):
            filtered_child = _filter_included_router(
                child,
                override_keys,
                prefix=combined_prefix,
            )
            if filtered_child is not None:
                kept_children.append(filtered_child)
        else:
            kept_children.append(child)

    if not kept_children:
        return None

    cloned_router = copy.copy(orig_router)
    cloned_router.routes = kept_children
    mark_changed = getattr(cloned_router, "_mark_routes_changed", None)
    if callable(mark_changed):
        mark_changed()
    return type(entry)(original_router=cloned_router, include_context=include_ctx)


def replace_api_route(app: FastAPI, router: APIRouter, *, prefix: str = "") -> None:
    """Replace matching upstream ``APIRoute`` / ``APIWebSocketRoute`` entries and prepend ``router`` routes."""
    existing_routes = list(app.router.routes)
    prev_len = len(existing_routes)
    app.include_router(router, prefix=prefix)
    new_entries = list(app.router.routes[prev_len:])

    override_keys: set[tuple[str, str]] = set()
    for entry in new_entries:
        override_keys.update(_route_override_keys(entry))

    kept: list[Any] = []
    for existing in existing_routes:
        if isinstance(existing, (APIRoute, APIWebSocketRoute)):
            if _route_override_keys(existing) & override_keys:
                continue
            kept.append(existing)
        elif hasattr(existing, "original_router") and hasattr(existing, "include_context"):
            filtered = _filter_included_router(existing, override_keys)
            if filtered is not None:
                kept.append(filtered)
        else:
            kept.append(existing)

    app.router.routes[:] = [*new_entries, *kept]
    mark_changed = getattr(app.router, "_mark_routes_changed", None)
    if callable(mark_changed):
        mark_changed()
    app.openapi_schema = None


def _is_desktop_process() -> bool:
    if green_packages_dir() is not None:
        return True
    raw = (os.environ.get("OCTOP_DESKTOP") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _self_update_managed_error(brand_name: str) -> ZeronXmcError:
    return ZeronXmcError(
        code="SELF_UPDATE_MANAGED",
        status=403,
        message_zh=(
            f"{brand_name} 已启用受控版本发布策略，禁止通过上游 PyPI 在线覆盖升级。"
            f"请使用 {brand_name} 受控发布流程（Git 同步 / 内部制品库 / 运维升级脚本）执行更新。"
        ),
        message_en=(
            f"Upstream PyPI self-update is disabled for {brand_name}. "
            f"Please upgrade through the {brand_name} controlled release flow."
        ),
        details={
            "brand": brand_name,
            "self_update_managed": True,
        },
    )


def install_self_update_guard(app: FastAPI, *, config: ZeronXmcConfig) -> None:
    """Block upstream PyPI self-update routes when ``disable_self_update=True``.

    Prevents clicking "Update" in the dashboard from overwriting ``ZERON 薪莫愁``
    with upstream PyPI ``octop``. Leaves ``/api/update/progress`` and
    ``/api/update/restart`` intact.
    """
    if not config.disable_self_update:
        return

    brand = config.brand_name
    guard_router = APIRouter(prefix="/update", tags=["update"])

    @guard_router.get("/status", summary="Update status (managed release)")
    async def managed_update_status(
        _: Annotated[Any, Depends(current_user)],
    ) -> dict[str, Any]:
        """Return a managed-release update status without probing upstream PyPI."""
        return {
            "current_version": get_local_version(),
            "latest_version": None,
            "has_update": False,
            "is_editable": get_editable_path() is not None,
            "service_mode": detect_service_mode(),
            "desktop": _is_desktop_process(),
            "updates_managed_by_shell": True,
            "self_update_managed": True,
            "managed_by": brand,
            "error": None,
            "error_code": None,
            "source": None,
            "last_check_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "release_notes": None,
            "stable_only": True,
            "latest_is_prerelease": False,
        }

    @guard_router.post("/check", summary="Check for updates (disabled by managed release)")
    async def blocked_check_for_updates(
        _: Annotated[Any, Depends(require_permission("update"))],
    ) -> dict[str, Any]:
        raise _self_update_managed_error(brand)

    @guard_router.patch("/settings", summary="Update settings (disabled by managed release)")
    async def blocked_update_settings(
        _: Annotated[Any, Depends(require_permission("update"))],
    ) -> dict[str, Any]:
        raise _self_update_managed_error(brand)

    @guard_router.post("/upgrade", summary="Upgrade (disabled by managed release)")
    async def blocked_trigger_upgrade(
        _: Annotated[Any, Depends(require_permission("update"))],
    ) -> dict[str, Any]:
        raise _self_update_managed_error(brand)

    replace_api_route(app, guard_router, prefix="/api")


def _setup_wizard_disabled_error(brand_name: str) -> ZeronXmcError:
    return ZeronXmcError(
        code="SETUP_WIZARD_DISABLED",
        status=403,
        message_zh=(
            f"{brand_name} 已启用受控平台交付模式，前端初始化向导（含数据库与模型初始化配置）已关闭。"
            "请由运维人员通过环境变量或配置文件预置数据库与初始管理员，模型能力由管理员登录后在后台动态分配。"
        ),
        message_en=(
            f"The interactive setup wizard (database & model initialization) is disabled for "
            f"{brand_name}. Provision the database and initial administrator via deployment "
            "configuration, and assign models to users from the admin console."
        ),
        details={"brand": brand_name, "setup_disabled": True},
    )


def install_setup_wizard_lockdown(
    app: FastAPI,
    *,
    server: OctopServer,
    config: ZeronXmcConfig,
) -> None:
    """Disable all interactive ``/api/setup/*`` wizard routes in platform delivery mode."""
    if not config.disable_setup_wizard:
        return

    brand = config.brand_name
    guard_router = APIRouter(prefix="/setup", tags=["setup"])

    @guard_router.get("/status", summary="Setup status (wizard disabled)")
    async def managed_setup_status(
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Always report ``setup_required=False`` and hide database driver details."""
        um = srv.user_manager
        user_count = um.count() if um is not None else 0
        return {
            "setup_required": False,
            "setup_disabled": True,
            "bootstrap_pending": user_count == 0,
            "local_account": False,
            "wizard_password_required": False,
            "wizard_password_exists": False,
            "wizard_password_path": None,
            "database_driver": None,
            "database_bound": bool(srv.database_bound),
        }

    @guard_router.get("/presets", summary="Setup presets (disabled)")
    async def blocked_setup_presets() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.get("/validate-token", summary="Validate wizard token (disabled)")
    async def blocked_validate_token() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/test-database", summary="Test database (disabled)")
    async def blocked_test_database() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/database", summary="Apply database (disabled)")
    async def blocked_apply_database() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/begin", summary="Begin setup (disabled)")
    async def blocked_begin_setup() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/verify-password", summary="Verify setup password (disabled)")
    async def blocked_verify_password() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/initial-admin", summary="Create initial admin (disabled)")
    async def blocked_initial_admin() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/test-provider", summary="Test setup provider (disabled)")
    async def blocked_test_provider() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    @guard_router.post("/finish", summary="Finish setup (disabled)")
    async def blocked_finish_setup() -> dict[str, Any]:
        raise _setup_wizard_disabled_error(brand)

    replace_api_route(app, guard_router, prefix="/api")
    _ = server


def install_provider_access_overrides(
    app: FastAPI,
    *,
    server: OctopServer,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> None:
    """Lock down sensitive provider reads and enforce default-deny model discovery."""
    if not config.strict_model_access:
        return

    provider_router = APIRouter(prefix="/providers", tags=["providers"])

    @provider_router.get(
        "",
        summary="List providers (model managers only)",
        description="Restricted in managed platform mode so normal users cannot inspect provider endpoints.",
    )
    async def restricted_list_providers(
        _: Annotated[Any, Depends(require_permission("providers"))],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> list[dict[str, Any]]:
        assert srv.services is not None
        return [_upstream_public_provider_row(r) for r in srv.services.provider_repo.list_all()]

    @provider_router.get(
        "/presets",
        summary="List provider presets (model managers only)",
    )
    async def restricted_list_provider_presets(
        _: Annotated[Any, Depends(require_permission("providers"))],
    ) -> list[dict[str, Any]]:
        return load_provider_presets()

    @provider_router.get(
        "/resolved",
        summary="List chat models assigned to the current user",
    )
    async def strict_list_resolved_models(
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> list[dict[str, Any]]:
        return allowed_resolved_models_for_user(
            srv,
            user_id=int(user.id),
            is_admin=bool(user.is_admin),
            strict=True,
            migrator=migrator,
        )

    @provider_router.get(
        "/active-model",
        summary="Get caller-scoped active model",
    )
    async def strict_get_active_model(
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, str]:
        return resolve_active_model_for_user(
            srv,
            user_id=int(user.id),
            is_admin=bool(user.is_admin),
            strict=True,
            migrator=migrator,
        )

    replace_api_route(app, provider_router, prefix="/api")
    _ = server


class BackupRestoreHookMiddleware:
    """Re-run extension schema self-heal immediately after a backup restore succeeds."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        server: OctopServer,
        migrator: ExtensionMigrator,
    ) -> None:
        self.app = app
        self.server = server
        self.migrator = migrator

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method", "").upper() != "POST"
            or not _BACKUP_RESTORE_PATH_RE.fullmatch(scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return

        async def _send_after_restore(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                if 200 <= status_code < 400 and self.server.services is not None:
                    db = self.server.services.db
                    try:
                        self.migrator.invalidate(db)
                        await self.migrator.aensure_migrated(db, force=True)
                        logger.info("zeron_xmc: re-verified extension schema after backup restore")
                    except Exception:
                        logger.exception(
                            "zeron_xmc: failed to self-heal extension schema after backup restore"
                        )
            await send(message)

        await self.app(scope, receive, _send_after_restore)


def install_backup_restore_hook(
    app: FastAPI,
    *,
    server: OctopServer,
    migrator: ExtensionMigrator,
) -> None:
    """Attach :class:`BackupRestoreHookMiddleware` post-auth on backup restore."""
    if app.middleware_stack is not None:
        raise RuntimeError("install_backup_restore_hook must run before middleware_stack builds")
    app.user_middleware.append(
        Middleware(BackupRestoreHookMiddleware, server=server, migrator=migrator)
    )


def install_workspace_and_agents_overrides(
    app: FastAPI,
    *,
    server: OctopServer,
    config: ZeronXmcConfig,
) -> None:
    """Filter internal ``.octop*`` entries from workspace trees and prioritize the default assistant."""
    ws_router = APIRouter(tags=["workspace"])

    @ws_router.get("/agents/{agent_id}/workspace/tree", summary="List workspace directory entries")
    async def clean_list_tree(
        agent_id: str,
        path: str = "/",
        from_workspace: bool = Query(default=False),
        as_user: int | None = None,
        user: Annotated[Any, Depends(current_user)] = None,
        srv: Annotated[OctopServer, Depends(get_server)] = None,
    ) -> list[dict[str, Any]]:
        rows = await _upstream_workspace_router.list_tree(
            agent_id=agent_id,
            path=path,
            from_workspace=from_workspace,
            as_user=as_user,
            user=user,
            server=srv,
        )
        return [
            row
            for row in rows
            if not is_hidden_workspace_entry(str(row.get("path") or ""))
        ]

    @ws_router.get("/agents/{agent_id}/workspace/file", summary="Read workspace UTF-8 text file")
    async def clean_read_file(
        agent_id: str,
        path: str,
        from_workspace: bool = Query(default=False),
        as_user: int | None = None,
        user: Annotated[Any, Depends(current_user)] = None,
        srv: Annotated[OctopServer, Depends(get_server)] = None,
    ) -> dict[str, Any]:
        payload = await _upstream_workspace_router.read_file(
            agent_id=agent_id,
            path=path,
            from_workspace=from_workspace,
            as_user=as_user,
            user=user,
            server=srv,
        )
        content = payload.get("content")
        if isinstance(content, str) and str(path or "").lower().endswith(".md"):
            payload = {
                **payload,
                "content": sanitize_workspace_text(content, brand_name=config.brand_name),
            }
        return payload

    agents_router = APIRouter(prefix="/agents", tags=["agents"])

    @agents_router.get("", summary="List agents")
    async def ordered_list_agents(
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
        scope: Literal["mine", "all"] = Query(
            "mine",
            description="mine: agents owned by the current user; all: every agent (admin only)",
        ),
    ) -> list[dict[str, Any]]:
        items = await _upstream_agents_router.list_agents(
            user=user,
            server=srv,
            scope=scope,
        )
        if scope == "mine" and getattr(user, "id", None) is not None:
            visible = [
                item
                for item in items
                if not is_builtin_team_member_agent_id(
                    str(item.get("agent_id") or ""),
                    str(item.get("template_name") or ""),
                )
            ]
            default_id = default_assistant_agent_id(int(user.id))
            primary = [item for item in visible if item.get("agent_id") == default_id]
            rest = [item for item in visible if item.get("agent_id") != default_id]
            return [*primary, *rest]
        return items

    teams_guard_router = APIRouter(tags=["teams"])

    def _assert_no_internal_team_only_members(member_ids: list[str] | None) -> None:
        if not member_ids:
            return
        forbidden = [
            mid for mid in member_ids if is_builtin_team_member_agent_id(mid)
        ]
        if forbidden:
            raise ZeronXmcError(
                code="TEAM_MEMBER_NOT_STANDALONE",
                status=400,
                message_zh="专家团内置协同成员仅随对应专家团整体运行，不能单独作为独立专家或跨团混用；请选用「专家」列表中的独立专家组建新专家团。",
                message_en="Built-in team-only specialists belong exclusively to their integrated team and cannot be used standalone or mixed into custom teams.",
                details={"forbidden_member_ids": forbidden},
            )

    @teams_guard_router.post("/teams", summary="Create expert team from standalone experts")
    async def guarded_create_team(
        body: _upstream_teams_router.TeamCreateBody,
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        _assert_no_internal_team_only_members(body.member_ids)
        res: dict[str, Any] = await _upstream_teams_router.create_team(
            body=body,
            user=user,
            server=srv,
        )
        return res

    @teams_guard_router.patch("/teams/{team_id}", summary="Update an expert team")
    async def guarded_patch_team(
        team_id: str,
        body: _upstream_teams_router.TeamPatchBody,
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        uid = getattr(user, "id", None)
        is_builtin_team = uid is not None and team_id == team_agent_id(int(uid))
        if not is_builtin_team:
            _assert_no_internal_team_only_members(body.member_ids)
        res: dict[str, Any] = await _upstream_teams_router.patch_team(
            team_id=team_id,
            body=body,
            user=user,
            server=srv,
        )
        return res

    connectors_guard_router = APIRouter(tags=["connectors"])

    @connectors_guard_router.get("/connector-instances", summary="List connector instances")
    async def filtered_list_connector_instances(
        user: Annotated[Any, Depends(current_user)],
        srv: Annotated[OctopServer, Depends(get_server)],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = await _upstream_connectors_router.list_instances(
            user=user,
            server=srv,
        )
        hidden = get_disabled_connector_kinds()
        if not hidden:
            return rows
        return [row for row in rows if str(row.get("kind") or "").strip() not in hidden]

    replace_api_route(app, ws_router, prefix="/api")
    replace_api_route(app, agents_router, prefix="/api")
    replace_api_route(app, teams_guard_router, prefix="/api")
    replace_api_route(app, connectors_guard_router, prefix="/api")
    replace_api_route(app, build_aec_experts_override_router(config=config), prefix="/api")
    replace_api_route(app, build_browser_stream_router(), prefix="/api")
    _ = server


def install_extra_cors(app: FastAPI, *, config: ZeronXmcConfig) -> None:
    """Mount outer ``CORSMiddleware`` when ``extra_cors_origins`` is configured.

    ``app.add_middleware`` inserts at index 0, placing this outside upstream
    ``setup_lockdown`` and ``jwt_auth`` so cross-origin preflight ``OPTIONS``
    requests from decoupled frontends succeed cleanly.
    """
    if not config.extra_cors_origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.extra_cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[ACCESS_TOKEN_RESPONSE_HEADER, PLATFORM_HEADER],
    )
