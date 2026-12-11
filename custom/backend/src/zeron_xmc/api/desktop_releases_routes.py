"""Public read-only HTTP routes for proxying & caching private GitHub desktop releases."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from octop.api.deps import get_server
from octop.infra.server import OctopServer

from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.desktop_releases import (
    DesktopEdition,
    DesktopReleaseProxy,
    DesktopReleaseProxyError,
)


def build_desktop_releases_router(
    *,
    config_provider: Callable[[OctopServer], ZeronXmcConfig],
    proxy: DesktopReleaseProxy,
) -> APIRouter:
    """Build ``/desktop/releases/*`` routes (mounted under ``/api/ext``)."""
    router = APIRouter(prefix="/desktop/releases", tags=["zeron-xmc-desktop-updates"])

    @router.get(
        "/latest",
        summary="Get latest ZERON desktop installer release",
        description=(
            "Proxies private GitHub Releases metadata using the server-side read-only token "
            "and returns the verified latest installer metadata for the requested desktop edition."
        ),
    )
    async def get_latest_desktop_release(
        server: Annotated[OctopServer, Depends(get_server)],
        edition: Annotated[
            DesktopEdition,
            Query(
                description="Desktop client edition: 'remote' (enterprise) or 'local' (standalone).",
            ),
        ] = "remote",
        platform: Annotated[str, Query(max_length=32)] = "windows",
        arch: Annotated[str, Query(max_length=32)] = "amd64",
        include_prerelease: Annotated[bool, Query()] = False,
        refresh: Annotated[bool, Query()] = False,
    ) -> dict[str, Any]:
        cfg = config_provider(server)
        return await proxy.get_latest_payload(
            cfg,
            edition=edition,
            platform=platform,
            arch=arch,
            include_prerelease=include_prerelease,
            force_refresh=refresh,
        )

    @router.get(
        "/download/{tag}/{filename}",
        summary="Download cached & SHA-256 verified desktop installer",
        description=(
            "Downloads the installer from the private GitHub Release once into the central "
            "server's disk cache, verifies SHA-256 against SHA256SUMS.txt, and streams it."
        ),
    )
    async def download_desktop_release_asset(
        tag: str,
        filename: str,
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> FileResponse:
        cfg = config_provider(server)
        try:
            cached_path, asset = await proxy.resolve_and_cache_asset(
                cfg,
                tag=tag,
                filename=filename,
            )
        except DesktopReleaseProxyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        return FileResponse(
            path=cached_path,
            filename=asset.asset_name,
            media_type="application/octet-stream",
            headers={
                "X-Content-Sha256": asset.sha256,
                "Cache-Control": "public, max-age=86400, immutable",
            },
        )

    return router
