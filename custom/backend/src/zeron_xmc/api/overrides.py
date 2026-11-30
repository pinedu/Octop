"""Upstream route overrides, self-update guard, backup restore hook, and CORS."""

from __future__ import annotations

import copy
import logging
import os
import re
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from octop.api.deps import ACCESS_TOKEN_RESPONSE_HEADER, current_user, require_permission
from octop.infra.server import OctopServer
from octop.infra.setup.self_update import (
    get_editable_path,
    get_local_version,
    green_packages_dir,
)
from octop.infra.setup.service import detect_service_mode
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from zeron_xmc.api.middleware import PLATFORM_HEADER
from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.errors import ZeronXmcError

logger = logging.getLogger(__name__)

_BACKUP_RESTORE_PATH_RE = re.compile(r"^/api/admin/backup/files/[^/]+/restore$")


def _route_override_keys(entry: Any) -> set[tuple[str, str]]:
    """Extract ``(full_path, method)`` pairs from an ``APIRoute`` or FastAPI ``_IncludedRouter``."""
    if isinstance(entry, APIRoute):
        return {(entry.path, method) for method in (entry.methods or set())}
    effective_contexts = getattr(entry, "effective_route_contexts", None)
    if callable(effective_contexts):
        keys: set[tuple[str, str]] = set()
        for ctx in effective_contexts():
            orig = getattr(ctx, "original_route", None)
            if isinstance(orig, APIRoute):
                path = getattr(ctx, "path", None) or orig.path
                for method in orig.methods or set():
                    keys.add((path, method))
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
    """Replace matching upstream ``APIRoute`` entries and prepend ``router`` routes.

    Compatible with both flat ``APIRoute`` lists (FastAPI < 0.138) and nested
    ``_IncludedRouter`` wrappers (FastAPI >= 0.138) without mutating shared
    upstream ``APIRouter`` singletons. Clears ``app.openapi_schema`` so Scalar /
    OpenAPI reflects the overrides, and never touches non-matching routes
    (such as ``/api/docs``).
    """
    existing_routes = list(app.router.routes)
    prev_len = len(existing_routes)
    app.include_router(router, prefix=prefix)
    new_entries = list(app.router.routes[prev_len:])

    override_keys: set[tuple[str, str]] = set()
    for entry in new_entries:
        override_keys.update(_route_override_keys(entry))

    kept: list[Any] = []
    for existing in existing_routes:
        if isinstance(existing, APIRoute):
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
