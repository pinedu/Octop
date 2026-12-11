"""Entry point object for ``octop.extensions`` (``zeron_xmc``)."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from octop.infra.extensions import PublicPaths
from octop.infra.server import OctopServer
from octop.infra.utils.locale import resolve_request_locale
from starlette.middleware import Middleware

from zeron_xmc.api.middleware import install_platform_header_middleware
from zeron_xmc.api.overrides import (
    install_backup_restore_hook,
    install_extra_cors,
    install_provider_access_overrides,
    install_self_update_guard,
    install_setup_wizard_lockdown,
    install_workspace_and_agents_overrides,
)
from zeron_xmc.api.routes import build_ext_router
from zeron_xmc.bootstrap import bootstrap_platform_state, ensure_database_bound
from zeron_xmc.builtin_provisioning import (
    UserBuiltinProvisioningMiddleware,
    register_builtin_expert_catalog,
)
from zeron_xmc.capability_visibility import install_capability_visibility_hooks
from zeron_xmc.config import ZeronXmcConfig, load_extension_config
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.desktop_releases import DesktopReleaseProxy
from zeron_xmc.desktop_tunnel import DesktopWorkspaceRegistry
from zeron_xmc.errors import ZeronXmcError
from zeron_xmc.jobs.heartbeat import HeartbeatJob
from zeron_xmc.jobs.site_proactive_audit import SiteProactiveAuditJob
from zeron_xmc.model_access import register_strict_server, unregister_strict_server
from zeron_xmc.ontology import (
    register_active_ontology_runtime,
    unregister_active_ontology_runtime,
)
from zeron_xmc.qxb_connector import QxbConnectorSyncMiddleware, install_qxb_connector_hooks
from zeron_xmc.workspace_hook import install_project_workspace_hooks
from zeron_xmc.workspace_sanitize import ensure_bundled_browser_enabled

logger = logging.getLogger(__name__)


class ZeronXmcExtension:
    """ZERON 薪莫愁 server extension wired via ``octop.extensions``."""

    def __init__(self) -> None:
        self.migrator = ExtensionMigrator()
        self.heartbeat = HeartbeatJob()
        self.proactive_audit = SiteProactiveAuditJob(migrator=self.migrator)
        self.workspace_registry = DesktopWorkspaceRegistry()
        self.release_proxy = DesktopReleaseProxy()

    def resolve_config(self, server: OctopServer | None = None) -> ZeronXmcConfig:
        paths = getattr(server, "paths", None) if server is not None else None
        config_path: Path | None = getattr(paths, "config", None) if paths is not None else None
        return load_extension_config(config_path)

    def public_paths(self) -> PublicPaths:
        return PublicPaths(
            exact=("/api/ext/branding", "/api/ext/health", "/api/ext/platform/policy"),
            prefixes=("/api/ext/desktop/releases/",),
            setup_exact=("/api/ext/branding", "/api/ext/health", "/api/ext/platform/policy"),
            setup_prefixes=("/api/ext/desktop/releases/",),
        )

    async def on_startup(self, server: OctopServer) -> None:
        cfg = self.resolve_config(server)
        install_qxb_connector_hooks()
        install_capability_visibility_hooks(cfg)
        register_builtin_expert_catalog(server, bundled_dir_override=cfg.bundled_experts_dir)
        ensure_bundled_browser_enabled(server)
        if server.services is not None:
            await bootstrap_platform_state(server, migrator=self.migrator, config=cfg)
            register_active_ontology_runtime(server, migrator=self.migrator)
        if cfg.strict_model_access:
            register_strict_server(server, migrator=self.migrator)
        install_project_workspace_hooks(
            server,
            migrator=self.migrator,
            registry=self.workspace_registry,
        )
        self.heartbeat.register(server)
        self.proactive_audit.register(server)
        logger.info("zeron_xmc extension started")

    async def on_shutdown(self, server: OctopServer) -> None:
        unregister_active_ontology_runtime(server)
        unregister_strict_server(server)
        await self.workspace_registry.shutdown_all()
        self.proactive_audit.unregister(server)
        self.heartbeat.unregister(server)
        logger.info("zeron_xmc extension stopped")

    def configure_app(self, app: FastAPI, server: OctopServer) -> None:
        cfg = self.resolve_config(server)
        install_qxb_connector_hooks()
        install_capability_visibility_hooks(cfg)
        register_builtin_expert_catalog(server, bundled_dir_override=cfg.bundled_experts_dir)

        @app.exception_handler(ZeronXmcError)
        async def _handle_zeron_xmc_error(
            request: Request,
            exc: ZeronXmcError,
        ) -> JSONResponse:
            locale = resolve_request_locale(request)
            return JSONResponse(
                status_code=exc.status,
                content=exc.to_envelope(locale=locale),
            )

        async def _ensure_managed_startup() -> None:
            # When greenfield SQLite boot deferred opening the DB, bind silently
            # on ASGI startup so users never see a database setup wizard.
            bound_now = await ensure_database_bound(server, config=cfg)
            if not bound_now and server.services is not None:
                await bootstrap_platform_state(server, migrator=self.migrator, config=cfg)
                if cfg.strict_model_access:
                    register_strict_server(server, migrator=self.migrator)
            if server.services is not None:
                register_active_ontology_runtime(server, migrator=self.migrator)
            install_project_workspace_hooks(
                server,
                migrator=self.migrator,
                registry=self.workspace_registry,
            )

        app.router.on_startup.append(_ensure_managed_startup)

        app.include_router(
            build_ext_router(
                migrator=self.migrator,
                config_provider=self.resolve_config,
                workspace_registry=self.workspace_registry,
                release_proxy=self.release_proxy,
            )
        )
        install_setup_wizard_lockdown(app, server=server, config=cfg)
        install_provider_access_overrides(
            app,
            server=server,
            migrator=self.migrator,
            config=cfg,
        )
        install_workspace_and_agents_overrides(app, server=server, config=cfg)
        install_self_update_guard(app, config=cfg)
        install_backup_restore_hook(app, server=server, migrator=self.migrator)
        app.user_middleware.append(
            Middleware(
                UserBuiltinProvisioningMiddleware,
                server=server,
                migrator=self.migrator,
                bundled_experts_dir=cfg.bundled_experts_dir,
                config=cfg,
            )
        )
        app.user_middleware.append(
            Middleware(QxbConnectorSyncMiddleware, server=server)
        )
        install_platform_header_middleware(app)
        install_extra_cors(app, config=cfg)


extension = ZeronXmcExtension()
