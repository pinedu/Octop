"""Extension HTTP routes under ``/api/ext``."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from octop.api.deps import current_user, get_server, require_admin, require_permission
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.knowledge.gate import get_capability
from octop.infra.server import OctopServer
from octop.infra.users.identity import User
from pydantic import BaseModel, Field

from zeron_xmc import __version__
from zeron_xmc.api.desktop_releases_routes import build_desktop_releases_router
from zeron_xmc.api.ontology_routes import build_ontology_router
from zeron_xmc.api.projects_routes import build_projects_router
from zeron_xmc.builtin_provisioning import ensure_user_builtin_bundle
from zeron_xmc.capability_visibility import (
    get_all_catalog_connector_entries,
    get_disabled_builtin_skills,
    get_disabled_connector_kinds,
    update_capability_visibility,
)
from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import (
    AuditEventRepo,
    BrandingSettingsRepo,
    UserModelGrantRepo,
    UserProfileExtraRepo,
    UserUiPreferencesRepo,
)
from zeron_xmc.desktop_releases import DesktopReleaseProxy
from zeron_xmc.desktop_tunnel import DesktopWorkspaceRegistry
from zeron_xmc.model_access import (
    build_model_grants_overview,
    normalize_model_refs,
    replace_group_model_grants,
)
from zeron_xmc.qxb_connector import (
    get_user_qxb_status,
    probe_qxb_endpoint_health,
    save_user_qxb_token,
)

logger = logging.getLogger(__name__)


class BrandingUpdateBody(BaseModel):
    """Runtime branding overrides persisted in ``ext_zeron_xmc_branding_settings``."""

    product_name: str | None = Field(default=None, max_length=120)
    short_name: str | None = Field(default=None, max_length=60)
    primary_color: str | None = Field(default=None, max_length=32)


class ProfileExtraUpdateBody(BaseModel):
    """Editable companion profile attributes for the current user."""

    employee_no: str | None = Field(default=None, max_length=64)
    department: str | None = Field(default=None, max_length=128)
    job_title: str | None = Field(default=None, max_length=128)
    cost_center: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)


class CapabilityVisibilityPatchBody(BaseModel):
    """Runtime overrides for hidden/disabled built-in connectors and built-in skills."""

    disabled_connector_kinds: list[str] | None = None
    disabled_builtin_skills: list[str] | None = None


class ModelRefsBody(BaseModel):
    """Exact list of ``provider/model`` identifiers to assign."""

    model_refs: list[str] = Field(
        default_factory=list,
        description="List of ``provider/model`` references to assign.",
    )


class BatchUserModelGrantsBody(BaseModel):
    """Batch grant, revoke, or replace direct model assignments across multiple users."""

    user_ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["grant", "revoke", "replace"]
    model_refs: list[str] = Field(default_factory=list)


class UiPreferencesPatchBody(BaseModel):
    """Partial update map for cross-device UI preferences (``null`` deletes a key)."""

    updates: dict[str, str | None] = Field(
        default_factory=dict,
        description="Allowlisted UI preference keys mapped to string values or null to delete.",
    )


class QxbTokenSaveBody(BaseModel):
    """Per-user Bearer token submission for the built-in ``qxb`` MCP connector."""

    token: str = Field(..., min_length=1, max_length=2048)
    verify: bool = Field(
        default=True,
        description="Verify token via Streamable HTTP MCP initialize + tools/list before saving.",
    )
    default_open: bool = Field(
        default=True,
        description="Keep the built-in connector enabled by default for the caller.",
    )


def _merge_branding(
    static_cfg: ZeronXmcConfig,
    *,
    product_name: str | None = None,
    short_name: str | None = None,
    primary_color: str | None = None,
) -> dict[str, Any]:
    return {
        "product_name": (product_name or "").strip() or static_cfg.brand_name,
        "short_name": (short_name or "").strip() or static_cfg.brand_short_name,
        "primary_color": (primary_color or "").strip() or static_cfg.primary_color,
        "self_update_managed": static_cfg.disable_self_update,
        "fork_version": __version__,
    }


def _profile_payload(user: User, record: Any | None) -> dict[str, Any]:
    return {
        "user_id": int(user.id),
        "username": user.username,
        "employee_no": record.employee_no if record is not None else "",
        "department": record.department if record is not None else "",
        "job_title": record.job_title if record is not None else "",
        "cost_center": record.cost_center if record is not None else "",
        "notes": record.notes if record is not None else "",
        "updated_at": record.updated_at if record is not None else None,
    }


def build_ext_router(
    *,
    migrator: ExtensionMigrator,
    config_provider: Callable[[OctopServer], ZeronXmcConfig],
    workspace_registry: DesktopWorkspaceRegistry | None = None,
    release_proxy: DesktopReleaseProxy | None = None,
) -> APIRouter:
    """Create the ``/api/ext`` router for ZERON 薪莫愁."""
    router = APIRouter(prefix="/api/ext", tags=["zeron-xmc"])
    router.include_router(build_ontology_router(migrator=migrator))
    router.include_router(
        build_desktop_releases_router(
            config_provider=config_provider,
            proxy=release_proxy or DesktopReleaseProxy(),
        )
    )
    if workspace_registry is not None:
        router.include_router(
            build_projects_router(
                migrator=migrator,
                registry=workspace_registry,
            )
        )

    @router.get("/platform/policy", summary="Public ZERON 薪莫愁 platform delivery policy")
    async def get_platform_policy(
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Public non-sensitive platform policy flags (safe pre-login & pre-setup)."""
        cfg = config_provider(server)
        um = server.user_manager
        user_count = um.count() if um is not None else 0
        return {
            "brand_name": cfg.brand_name,
            "disable_setup_wizard": cfg.disable_setup_wizard,
            "strict_model_access": cfg.strict_model_access,
            "minimal_user_permissions": cfg.minimal_user_permissions,
            "auto_enable_knowledge": cfg.auto_enable_knowledge,
            "knowledge_embedding_model": cfg.knowledge_embedding_model,
            "bootstrap_pending": user_count == 0,
        }

    @router.get("/branding", summary="Get ZERON 薪莫愁 branding metadata")
    async def get_branding(
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Public branding endpoint (safe pre-setup and with deferred DB)."""
        static_cfg = config_provider(server)
        if server.services is None:
            return _merge_branding(static_cfg)

        db = server.services.db
        try:
            record = await migrator.arun_with_self_heal(
                db,
                lambda: BrandingSettingsRepo(db).get(),
            )
        except Exception as exc:
            logger.warning("zeron_xmc: DB branding lookup fell back to static config: %s", exc)
            return _merge_branding(static_cfg)

        if record is None:
            return _merge_branding(static_cfg)
        return _merge_branding(
            static_cfg,
            product_name=record.product_name,
            short_name=record.short_name,
            primary_color=record.primary_color,
        )

    @router.put("/branding", summary="Update runtime branding overrides (admin)")
    async def update_branding(
        body: BrandingUpdateBody,
        user: Annotated[User, Depends(require_admin())],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Persist optional runtime brand overrides in ``ext_zeron_xmc_branding_settings``."""
        assert server.services is not None
        static_cfg = config_provider(server)
        db = server.services.db

        def _write() -> Any:
            repo = BrandingSettingsRepo(db)
            existing = repo.get()
            product_name = (
                body.product_name.strip() or None
                if body.product_name is not None
                else (existing.product_name if existing is not None else None)
            )
            short_name = (
                body.short_name.strip() or None
                if body.short_name is not None
                else (existing.short_name if existing is not None else None)
            )
            primary_color = (
                body.primary_color.strip() or None
                if body.primary_color is not None
                else (existing.primary_color if existing is not None else None)
            )
            updated = repo.upsert(
                product_name=product_name,
                short_name=short_name,
                primary_color=primary_color,
                updated_by=user.username,
            )
            AuditEventRepo(db).record(
                actor_user_id=int(user.id),
                actor_username=user.username,
                event_type="ext.branding.updated",
                target="branding",
                payload={
                    "product_name": updated.product_name,
                    "short_name": updated.short_name,
                    "primary_color": updated.primary_color,
                },
            )
            return updated

        record = await migrator.arun_with_self_heal(db, _write)
        return _merge_branding(
            static_cfg,
            product_name=record.product_name,
            short_name=record.short_name,
            primary_color=record.primary_color,
        )

    @router.get("/health", summary="Extension health and schema version")
    async def get_ext_health(
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Public extension health and migration version check."""
        if server.services is None:
            return {
                "status": "ok",
                "extension": "zeron_xmc",
                "fork_version": __version__,
                "database_bound": False,
                "schema_version": 0,
                "expected_schema_version": migrator.expected_version("sqlite"),
                "knowledge_ready": False,
                "knowledge_model": "",
            }
        db = server.services.db
        current_ver = await asyncio.to_thread(migrator.current_version, db)
        kb_cap = await asyncio.to_thread(
            get_capability,
            server.services.settings_repo.get,
            server.services.provider_repo,
        )
        return {
            "status": "ok",
            "extension": "zeron_xmc",
            "fork_version": __version__,
            "database_bound": True,
            "schema_version": current_ver,
            "expected_schema_version": migrator.expected_version(db.dialect),
            "knowledge_ready": bool(kb_cap.get("usable")),
            "knowledge_model": str(kb_cap.get("selected_model") or ""),
        }

    @router.get("/profile-extra", summary="Get current user's ZERON companion profile")
    async def get_profile_extra(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        record = await migrator.arun_with_self_heal(
            db,
            lambda: UserProfileExtraRepo(db).get(int(user.id)),
        )
        return _profile_payload(user, record)

    @router.put("/profile-extra", summary="Update current user's ZERON companion profile")
    async def put_profile_extra(
        body: ProfileExtraUpdateBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _upsert() -> Any:
            repo = UserProfileExtraRepo(db)
            existing = repo.get(int(user.id))
            employee_no = (
                body.employee_no.strip()
                if body.employee_no is not None
                else (existing.employee_no if existing is not None else "")
            )
            department = (
                body.department.strip()
                if body.department is not None
                else (existing.department if existing is not None else "")
            )
            job_title = (
                body.job_title.strip()
                if body.job_title is not None
                else (existing.job_title if existing is not None else "")
            )
            cost_center = (
                body.cost_center.strip()
                if body.cost_center is not None
                else (existing.cost_center if existing is not None else "")
            )
            notes = (
                body.notes.strip()
                if body.notes is not None
                else (existing.notes if existing is not None else "")
            )
            saved = repo.upsert(
                user_id=int(user.id),
                employee_no=employee_no,
                department=department,
                job_title=job_title,
                cost_center=cost_center,
                notes=notes,
            )
            AuditEventRepo(db).record(
                actor_user_id=int(user.id),
                actor_username=user.username,
                event_type="ext.profile_extra.updated",
                target=f"user:{user.id}",
                payload={
                    "employee_no": saved.employee_no,
                    "department": saved.department,
                    "job_title": saved.job_title,
                    "cost_center": saved.cost_center,
                },
            )
            return saved

        record = await migrator.arun_with_self_heal(db, _upsert)
        return _profile_payload(user, record)

    # ── Cross-device UI preferences cloud roaming APIs ──────────────────────

    @router.get(
        "/ui-preferences",
        summary="Get current user's cloud-synced UI preferences",
    )
    async def get_ui_preferences(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        record = await migrator.arun_with_self_heal(
            db,
            lambda: UserUiPreferencesRepo(db).get(int(user.id)),
        )
        return {
            "user_id": int(user.id),
            "items": record.items if record is not None else {},
            "updated_at": record.updated_at if record is not None else None,
        }

    @router.patch(
        "/ui-preferences",
        summary="Merge updates into current user's cloud-synced UI preferences",
    )
    async def patch_ui_preferences(
        body: UiPreferencesPatchBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        try:
            record, ignored = await migrator.arun_with_self_heal(
                db,
                lambda: UserUiPreferencesRepo(db).patch(int(user.id), body.updates),
            )
        except ValueError as exc:
            raise OctopError(ErrorCode.SLASH_BAD_ARGS, str(exc)) from exc
        return {
            "user_id": int(user.id),
            "items": record.items,
            "updated_at": record.updated_at,
            "ignored_keys": ignored,
        }

    # ── Admin dynamic model allocation APIs ─────────────────────────────────

    @router.get(
        "/admin/model-grants/overview",
        summary="Overview of usable models, users, groups, and model assignments",
    )
    async def get_model_grants_overview(
        _: Annotated[User, Depends(require_permission("providers"))],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        cfg = config_provider(server)
        return await asyncio.to_thread(
            build_model_grants_overview,
            server,
            migrator=migrator,
            strict_mode=cfg.strict_model_access,
        )

    @router.put(
        "/admin/model-grants/users/{user_id}",
        summary="Replace direct model assignments for one user",
    )
    async def replace_user_model_grants(
        user_id: int,
        body: ModelRefsBody,
        actor: Annotated[User, Depends(require_permission("providers"))],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        target = server.services.user_repo.get(user_id)
        if target is None:
            raise OctopError(ErrorCode.NOT_FOUND, "user not found")

        cleaned = normalize_model_refs(body.model_refs)
        db = server.services.db

        def _write() -> list[str]:
            saved = UserModelGrantRepo(db).replace_for_user(
                user_id,
                cleaned,
                granted_by=int(actor.id),
            )
            AuditEventRepo(db).record(
                actor_user_id=int(actor.id),
                actor_username=actor.username,
                event_type="ext.model_grants.user_updated",
                target=f"user:{user_id}",
                payload={"username": target.username, "model_refs": saved},
            )
            return saved

        saved_refs = await migrator.arun_with_self_heal(db, _write)
        return {
            "user_id": int(user_id),
            "username": target.username,
            "direct_model_refs": saved_refs,
        }

    @router.post(
        "/admin/model-grants/users/batch",
        summary="Batch grant, revoke, or replace direct model assignments",
    )
    async def batch_update_user_model_grants(
        body: BatchUserModelGrantsBody,
        actor: Annotated[User, Depends(require_permission("providers"))],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        cleaned_refs = normalize_model_refs(body.model_refs)
        db = server.services.db
        existing_ids = {int(row.id) for row in server.services.user_repo.list(include_disabled=True)}
        valid_user_ids = sorted({int(uid) for uid in body.user_ids if int(uid) in existing_ids})
        if not valid_user_ids:
            raise OctopError(ErrorCode.NOT_FOUND, "no matching users found")

        def _apply() -> None:
            repo = UserModelGrantRepo(db)
            if body.action == "grant":
                repo.grant_for_users(valid_user_ids, cleaned_refs, granted_by=int(actor.id))
            elif body.action == "revoke":
                repo.revoke_for_users(valid_user_ids, cleaned_refs)
            else:
                for uid in valid_user_ids:
                    repo.replace_for_user(uid, cleaned_refs, granted_by=int(actor.id))
            AuditEventRepo(db).record(
                actor_user_id=int(actor.id),
                actor_username=actor.username,
                event_type=f"ext.model_grants.batch_{body.action}",
                target=f"users:{len(valid_user_ids)}",
                payload={"user_ids": valid_user_ids, "model_refs": cleaned_refs},
            )

        await migrator.arun_with_self_heal(db, _apply)
        return {
            "ok": True,
            "action": body.action,
            "affected_user_ids": valid_user_ids,
            "model_refs": cleaned_refs,
        }

    @router.put(
        "/admin/model-grants/groups/{group_id}",
        summary="Replace model assignments for one user group",
    )
    async def update_group_model_grants(
        group_id: str,
        body: ModelRefsBody,
        actor: Annotated[User, Depends(require_permission("providers"))],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        group = server.services.repos.user_group_repo.get(group_id)
        if group is None:
            raise OctopError(ErrorCode.NOT_FOUND, "user group not found")

        db = server.services.db

        def _write() -> list[str]:
            saved = replace_group_model_grants(db, group_id, body.model_refs)
            AuditEventRepo(db).record(
                actor_user_id=int(actor.id),
                actor_username=actor.username,
                event_type="ext.model_grants.group_updated",
                target=f"group:{group_id}",
                payload={"group_name": group.name, "model_refs": saved},
            )
            return saved

        saved_refs = await migrator.arun_with_self_heal(db, _write)
        return {
            "user_group_id": group_id,
            "name": group.name,
            "model_refs": saved_refs,
        }

    @router.get(
        "/qxb/status",
        summary="Get caller's built-in Xinmouchou Data Platform (qxb) connector status",
    )
    async def qxb_status(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Ensure per-user built-ins are provisioned and return non-sensitive ``qxb`` state."""
        cfg = config_provider(server)
        await ensure_user_builtin_bundle(
            server,
            int(user.id),
            migrator=migrator,
            bundled_experts_dir=cfg.bundled_experts_dir,
        )
        return get_user_qxb_status(server, int(user.id))

    @router.post(
        "/qxb/token",
        summary="Verify and persist caller's personal Bearer token for the built-in qxb connector",
    )
    async def qxb_save_token(
        body: QxbTokenSaveBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        """Persist per-user Bearer token encrypted in DB and mirrored to user workspaces."""
        result = await save_user_qxb_token(
            server,
            int(user.id),
            body.token,
            verify=body.verify,
            default_open=body.default_open,
            migrator=migrator,
        )
        if server.services is not None:
            db = server.services.db
            await migrator.arun_with_self_heal(
                db,
                lambda: AuditEventRepo(db).record(
                    actor_user_id=int(user.id),
                    actor_username=user.username,
                    event_type="ext.qxb.token_saved",
                    target=f"user:{user.id}",
                    payload={
                        "verified": bool(body.verify),
                        "default_open": bool(body.default_open),
                        "token_masked": result.get("token_masked", ""),
                    },
                ),
            )
        return result

    @router.get(
        "/qxb/health",
        summary="Probe built-in qxb MCP endpoint health (401 + Bearer challenge)",
    )
    async def qxb_health(
        _user: Annotated[User, Depends(current_user)],
    ) -> dict[str, Any]:
        return await probe_qxb_endpoint_health()

    @router.get(
        "/admin/capabilities-visibility",
        summary="Get hidden/disabled built-in connectors and built-in skills",
    )
    async def get_capabilities_visibility(
        _admin: Annotated[User, Depends(require_admin())],
    ) -> dict[str, Any]:
        disabled_conns = get_disabled_connector_kinds()
        return {
            "disabled_connector_kinds": sorted(disabled_conns),
            "disabled_builtin_skills": sorted(get_disabled_builtin_skills()),
            "connectors": [
                {
                    "kind": entry.kind,
                    "name": entry.name.zh,
                    "category": entry.category,
                    "enabled": entry.kind not in disabled_conns,
                }
                for entry in get_all_catalog_connector_entries()
            ],
        }

    @router.patch(
        "/admin/capabilities-visibility",
        summary="Update hidden/disabled built-in connectors and built-in skills at runtime",
    )
    async def patch_capabilities_visibility(
        body: CapabilityVisibilityPatchBody,
        actor: Annotated[User, Depends(require_admin())],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        updated = await asyncio.to_thread(
            update_capability_visibility,
            server,
            migrator=migrator,
            disabled_connector_kinds=body.disabled_connector_kinds,
            disabled_builtin_skills=body.disabled_builtin_skills,
        )
        db = server.services.db
        await migrator.arun_with_self_heal(
            db,
            lambda: AuditEventRepo(db).record(
                actor_user_id=int(actor.id),
                actor_username=actor.username,
                event_type="ext.capabilities.visibility_updated",
                target="platform",
                payload=updated,
            ),
        )
        return updated

    return router
