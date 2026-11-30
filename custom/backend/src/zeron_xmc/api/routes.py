"""Extension HTTP routes under ``/api/ext``."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from octop.api.deps import current_user, get_server, require_admin
from octop.infra.server import OctopServer
from octop.infra.users.identity import User
from pydantic import BaseModel, Field

from zeron_xmc import __version__
from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo, BrandingSettingsRepo, UserProfileExtraRepo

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
) -> APIRouter:
    """Create the ``/api/ext`` router for ZERON 薪莫愁."""
    router = APIRouter(prefix="/api/ext", tags=["zeron-xmc"])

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
            }
        db = server.services.db
        current_ver = await asyncio.to_thread(migrator.current_version, db)
        return {
            "status": "ok",
            "extension": "zeron_xmc",
            "fork_version": __version__,
            "database_bound": True,
            "schema_version": current_ver,
            "expected_schema_version": migrator.expected_version(db.dialect),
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

    return router
