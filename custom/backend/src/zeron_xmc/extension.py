"""Entry point object for ``octop.extensions`` (``zeron_xmc``)."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from octop.infra.extensions import PublicPaths
from octop.infra.server import OctopServer
from octop.infra.utils.locale import resolve_request_locale

from zeron_xmc.api.middleware import install_platform_header_middleware
from zeron_xmc.api.overrides import (
    install_backup_restore_hook,
    install_extra_cors,
    install_self_update_guard,
)
from zeron_xmc.api.routes import build_ext_router
from zeron_xmc.config import ZeronXmcConfig, load_extension_config
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.errors import ZeronXmcError
from zeron_xmc.jobs.heartbeat import HeartbeatJob

logger = logging.getLogger(__name__)


class ZeronXmcExtension:
    """ZERON 薪莫愁 server extension wired via ``octop.extensions``."""

    def __init__(self) -> None:
        self.migrator = ExtensionMigrator()
        self.heartbeat = HeartbeatJob()

    def resolve_config(self, server: OctopServer | None = None) -> ZeronXmcConfig:
        paths = getattr(server, "paths", None) if server is not None else None
        config_path: Path | None = getattr(paths, "config", None) if paths is not None else None
        return load_extension_config(config_path)

    def public_paths(self) -> PublicPaths:
        return PublicPaths(
            exact=("/api/ext/branding", "/api/ext/health"),
            setup_exact=("/api/ext/branding", "/api/ext/health"),
        )

    async def on_startup(self, server: OctopServer) -> None:
        if server.services is not None:
            await self.migrator.aensure_migrated(server.services.db)
        self.heartbeat.register(server)
        logger.info("zeron_xmc extension started")

    async def on_shutdown(self, server: OctopServer) -> None:
        self.heartbeat.unregister(server)
        logger.info("zeron_xmc extension stopped")

    def configure_app(self, app: FastAPI, server: OctopServer) -> None:
        cfg = self.resolve_config(server)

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

        app.include_router(
            build_ext_router(
                migrator=self.migrator,
                config_provider=self.resolve_config,
            )
        )
        install_self_update_guard(app, config=cfg)
        install_backup_restore_hook(app, server=server, migrator=self.migrator)
        install_platform_header_middleware(app)
        install_extra_cors(app, config=cfg)


extension = ZeronXmcExtension()
