"""HTTP routes, middleware, and upstream route guards for ZERON 薪莫愁."""

from __future__ import annotations

from zeron_xmc.api.middleware import (
    PLATFORM_HEADER,
    PLATFORM_VALUE,
    PlatformHeaderMiddleware,
    install_platform_header_middleware,
)
from zeron_xmc.api.overrides import (
    BackupRestoreHookMiddleware,
    install_backup_restore_hook,
    install_extra_cors,
    install_self_update_guard,
    replace_api_route,
)
from zeron_xmc.api.routes import build_ext_router

__all__ = [
    "BackupRestoreHookMiddleware",
    "PLATFORM_HEADER",
    "PLATFORM_VALUE",
    "PlatformHeaderMiddleware",
    "build_ext_router",
    "install_backup_restore_hook",
    "install_extra_cors",
    "install_platform_header_middleware",
    "install_self_update_guard",
    "replace_api_route",
]
