"""Private GitHub Releases proxy and verified disk cache for ZERON desktop auto-updates.

Design goals:
- The GitHub read-only token lives ONLY on the central server (``ZERON_XMC_DESKTOP_GITHUB_TOKEN``)
  and is never exposed to desktop clients or forwarded across 302 asset redirects.
- Releases are strictly filtered to the fork's isolated tag prefix (default ``fork-v``)
  so upstream ``v*`` tags can never be served.
- Every installer binary is verified byte-for-byte against ``SHA256SUMS.txt`` from the
  same GitHub Release before being atomically committed to the local disk cache.
- Concurrent client downloads for the same asset coalesce behind a per-asset asyncio lock.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import secrets
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlparse

from zeron_xmc.config import ZeronXmcConfig

logger = logging.getLogger(__name__)

DesktopEdition = Literal["remote", "local"]
VersionTuple = tuple[int, int, int, int, int]

_STAGE_RANK: dict[str, int] = {
    "a": 0,
    "alpha": 0,
    "b": 1,
    "beta": 1,
    "rc": 2,
}

_VERSION_RE = re.compile(
    r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:(?:-?(?P<stage>alpha|beta|rc|a|b))\.?(?P<num>\d+))?$",
    re.IGNORECASE,
)

_SHA256_LINE_RE = re.compile(r"^(?P<digest>[0-9a-fA-F]{64})\s+\*?(?P<name>.+?)\s*$")

_ASSET_NAME_RE = re.compile(
    r"^ZERON-XinMoChou-desktop(?:-(?P<standalone>standalone))?"
    r"-(?P<platform>windows|darwin|linux)"
    r"-(?P<arch>amd64|arm64)"
    r"-(?P<version>[^/\\]+?)\.(?P<ext>exe|dmg|zip|deb|rpm|AppImage)$"
)

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

_MIN_REFRESH_INTERVAL_SECONDS = 15.0
_MAX_CACHED_TAGS = 3
_DOWNLOAD_CHUNK_SIZE = 256 * 1024
_GITHUB_API_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "zeron-xmc-desktop-update-proxy",
}


class DesktopReleaseProxyError(RuntimeError):
    """Typed error raised by the desktop release proxy."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ReleaseAssetInfo:
    """One verified downloadable desktop installer inside a GitHub Release."""

    tag: str
    version: str
    prerelease: bool
    published_at: str
    notes: str
    edition: DesktopEdition
    platform: str
    arch: str
    asset_id: int
    asset_name: str
    size: int
    sha256: str
    api_url: str

    def to_public_dict(self) -> dict[str, Any]:
        encoded_tag = quote(self.tag, safe="")
        encoded_name = quote(self.asset_name, safe="")
        return {
            "tag": self.tag,
            "version": self.version,
            "prerelease": self.prerelease,
            "published_at": self.published_at,
            "notes": self.notes,
            "edition": self.edition,
            "platform": self.platform,
            "arch": self.arch,
            "asset_name": self.asset_name,
            "size": self.size,
            "sha256": self.sha256,
            "download_path": f"/api/ext/desktop/releases/download/{encoded_tag}/{encoded_name}",
        }


@dataclass(frozen=True)
class ParsedRelease:
    """Normalized GitHub Release matching the fork tag prefix."""

    tag: str
    version: str
    version_key: VersionTuple
    prerelease: bool
    published_at: str
    notes: str
    assets: tuple[ReleaseAssetInfo, ...]


def normalize_platform(raw: str) -> str:
    norm = (raw or "").strip().lower()
    if norm in {"win32", "win", "windows"}:
        return "windows"
    if norm in {"darwin", "mac", "macos", "osx"}:
        return "darwin"
    if norm == "linux":
        return "linux"
    return norm


def normalize_arch(raw: str) -> str:
    norm = (raw or "").strip().lower()
    if norm in {"x64", "x86_64", "amd64"}:
        return "amd64"
    if norm in {"arm64", "aarch64"}:
        return "arm64"
    return norm


def parse_release_version(raw: str) -> VersionTuple | None:
    """Parse SemVer/PEP 440 version string into a strictly sortable tuple."""
    cleaned = (raw or "").strip()
    if cleaned.startswith("fork-v"):
        cleaned = cleaned[len("fork-v") :]
    elif cleaned.startswith("v"):
        cleaned = cleaned[1:]
    match = _VERSION_RE.fullmatch(cleaned)
    if not match:
        return None
    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch"))
    stage = match.group("stage")
    if not stage:
        return (major, minor, patch, 3, 0)
    rank = _STAGE_RANK[stage.lower()]
    num = int(match.group("num"))
    return (major, minor, patch, rank, num)


def is_safe_path_segment(value: str) -> bool:
    if not value or value in {".", ".."} or ".." in value:
        return False
    return bool(_SAFE_SEGMENT_RE.fullmatch(value))


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse ``SHA256SUMS.txt`` content into ``{filename: lowercase_hex_sha256}``."""
    out: dict[str, str] = {}
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _SHA256_LINE_RE.match(stripped)
        if not match:
            continue
        digest = match.group("digest").lower()
        name = match.group("name").strip()
        if name.startswith("./"):
            name = name[2:]
        if "/" in name or "\\" in name or not is_safe_path_segment(name):
            continue
        out[name] = digest
    return out


def classify_release_asset(asset_name: str) -> tuple[DesktopEdition, str, str] | None:
    """Return ``(edition, platform, arch)`` for a recognized ZERON installer filename."""
    if not is_safe_path_segment(asset_name):
        return None
    match = _ASSET_NAME_RE.fullmatch(asset_name)
    if not match:
        return None
    edition: DesktopEdition = "local" if match.group("standalone") else "remote"
    return (edition, match.group("platform"), match.group("arch"))


def parse_github_release_entry(
    raw_release: dict[str, Any],
    *,
    tag_prefix: str,
    sha256_map: dict[str, str],
) -> ParsedRelease | None:
    """Extract normalized release metadata and verified installer assets."""
    if raw_release.get("draft") is True:
        return None
    tag = str(raw_release.get("tag_name") or "").strip()
    if not tag or not tag.startswith(tag_prefix) or not is_safe_path_segment(tag):
        return None
    version = tag[len(tag_prefix) :]
    version_key = parse_release_version(version)
    if version_key is None:
        return None

    is_pre = bool(raw_release.get("prerelease")) or version_key[3] < 3
    published_at = str(raw_release.get("published_at") or raw_release.get("created_at") or "")
    notes = str(raw_release.get("body") or "")

    parsed_assets: list[ReleaseAssetInfo] = []
    for raw_asset in raw_release.get("assets") or []:
        if not isinstance(raw_asset, dict):
            continue
        name = str(raw_asset.get("name") or "").strip()
        classified = classify_release_asset(name)
        if classified is None:
            continue
        digest = sha256_map.get(name, "")
        if not digest:
            # Fail-closed: never expose an installer without a SHA-256 entry in SHA256SUMS.txt.
            continue
        asset_id = int(raw_asset.get("id") or 0)
        api_url = str(raw_asset.get("url") or "").strip()
        size = int(raw_asset.get("size") or 0)
        if asset_id <= 0 or not api_url:
            continue
        edition, platform, arch = classified
        parsed_assets.append(
            ReleaseAssetInfo(
                tag=tag,
                version=version,
                prerelease=is_pre,
                published_at=published_at,
                notes=notes,
                edition=edition,
                platform=platform,
                arch=arch,
                asset_id=asset_id,
                asset_name=name,
                size=size,
                sha256=digest,
                api_url=api_url,
            )
        )

    if not parsed_assets:
        return None

    return ParsedRelease(
        tag=tag,
        version=version,
        version_key=version_key,
        prerelease=is_pre,
        published_at=published_at,
        notes=notes,
        assets=tuple(parsed_assets),
    )


def select_latest_asset(
    releases: tuple[ParsedRelease, ...],
    *,
    edition: DesktopEdition,
    platform: str,
    arch: str,
    include_prerelease: bool = False,
) -> tuple[ReleaseAssetInfo | None, ReleaseAssetInfo | None, ReleaseAssetInfo | None]:
    """Return ``(selected, latest_stable, latest_beta)`` for the given target tuple."""
    norm_plat = normalize_platform(platform)
    norm_arch = normalize_arch(arch)

    stable_candidates: list[tuple[VersionTuple, ReleaseAssetInfo]] = []
    beta_candidates: list[tuple[VersionTuple, ReleaseAssetInfo]] = []

    for rel in releases:
        matched = next(
            (
                a
                for a in rel.assets
                if a.edition == edition and a.platform == norm_plat and a.arch == norm_arch
            ),
            None,
        )
        if matched is None:
            continue
        if rel.prerelease:
            beta_candidates.append((rel.version_key, matched))
        else:
            stable_candidates.append((rel.version_key, matched))

    stable_candidates.sort(key=lambda item: item[0], reverse=True)
    beta_candidates.sort(key=lambda item: item[0], reverse=True)

    latest_stable = stable_candidates[0][1] if stable_candidates else None
    latest_beta = beta_candidates[0][1] if beta_candidates else None

    if not include_prerelease:
        return (latest_stable, latest_stable, latest_beta)

    combined = [*stable_candidates, *beta_candidates]
    combined.sort(key=lambda item: item[0], reverse=True)
    selected = combined[0][1] if combined else None
    return (selected, latest_stable, latest_beta)


def sha256_file_sync(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _resolve_default_cache_dir(config: ZeronXmcConfig) -> Path:
    if config.desktop_cache_dir:
        return Path(config.desktop_cache_dir).expanduser()
    octop_home = (os.environ.get("OCTOP_HOME") or "").strip()
    root = Path(octop_home).expanduser() if octop_home else Path.home() / ".octop"
    return root / "desktop-releases-cache"


def _prune_old_tag_dirs(cache_root: Path, *, keep_tags: set[str]) -> None:
    if not cache_root.is_dir():
        return
    try:
        subdirs = [p for p in cache_root.iterdir() if p.is_dir()]
        subdirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        retained = 0
        for subdir in subdirs:
            if subdir.name in keep_tags:
                retained += 1
                continue
            if retained < _MAX_CACHED_TAGS:
                retained += 1
                continue
            shutil.rmtree(subdir, ignore_errors=True)
    except OSError:
        logger.debug("zeron_xmc: failed to prune old desktop release cache dirs", exc_info=True)


def _validate_https_redirect(location: str) -> str:
    parsed = urlparse(location)
    if parsed.scheme != "https" or not parsed.netloc:
        raise DesktopReleaseProxyError(
            "GitHub asset redirect returned an invalid non-HTTPS location",
            status_code=502,
        )
    return location


FetchJsonFn = Callable[[str, dict[str, str]], Awaitable[Any]]
FetchTextFn = Callable[[str, dict[str, str]], Awaitable[str]]
DownloadAssetFn = Callable[[str, dict[str, str], Path], Awaitable[str]]


class DesktopReleaseProxy:
    """Cached proxy over private GitHub Releases with verified disk storage."""

    def __init__(
        self,
        *,
        fetch_json: FetchJsonFn | None = None,
        fetch_text: FetchTextFn | None = None,
        download_asset: DownloadAssetFn | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch_json_override = fetch_json
        self._fetch_text_override = fetch_text
        self._download_asset_override = download_asset
        self._clock = clock

        self._meta_lock = asyncio.Lock()
        self._cached_key: tuple[str, str, str] | None = None
        self._cached_releases: tuple[ParsedRelease, ...] = ()
        self._cached_at: float = 0.0
        self._asset_locks: dict[tuple[str, str], asyncio.Lock] = {}

    def _github_headers(self, config: ZeronXmcConfig, *, accept: str | None = None) -> dict[str, str]:
        headers = dict(_GITHUB_API_HEADERS)
        if accept:
            headers["Accept"] = accept
        if config.desktop_github_token:
            headers["Authorization"] = f"Bearer {config.desktop_github_token}"
        return headers

    async def _default_fetch_json(self, url: str, headers: dict[str, str]) -> Any:
        import httpx

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code in {401, 403, 404}:
                raise DesktopReleaseProxyError(
                    f"GitHub Releases API returned HTTP {resp.status_code} (check repo & token permissions)",
                    status_code=502,
                )
            if resp.status_code >= 400:
                raise DesktopReleaseProxyError(
                    f"GitHub Releases API failed with HTTP {resp.status_code}",
                    status_code=502,
                )
            return resp.json()

    async def _default_fetch_text(self, url: str, headers: dict[str, str]) -> str:
        import httpx

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = _validate_https_redirect(resp.headers.get("location", ""))
                # Strip Authorization header before following cross-host signed URL.
                resp = await client.get(location, headers={"User-Agent": _GITHUB_API_HEADERS["User-Agent"]})
            if resp.status_code >= 400:
                raise DesktopReleaseProxyError(
                    f"Failed to fetch SHA256SUMS.txt (HTTP {resp.status_code})",
                    status_code=502,
                )
            return resp.text

    async def _default_download_asset(
        self,
        api_url: str,
        headers: dict[str, str],
        dest_tmp: Path,
    ) -> str:
        import httpx

        hasher = hashlib.sha256()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=20.0, read=120.0, write=60.0, pool=20.0),
            follow_redirects=False,
        ) as client:
            # Step 1: Resolve GitHub API asset endpoint to its short-lived signed URL.
            first = await client.get(api_url, headers=headers)
            if first.status_code in {301, 302, 303, 307, 308}:
                signed_url = _validate_https_redirect(first.headers.get("location", ""))
                stream_headers = {"User-Agent": _GITHUB_API_HEADERS["User-Agent"]}
                async with client.stream("GET", signed_url, headers=stream_headers) as stream_resp:
                    if stream_resp.status_code >= 400:
                        raise DesktopReleaseProxyError(
                            f"GitHub asset download failed (HTTP {stream_resp.status_code})",
                            status_code=502,
                        )
                    with dest_tmp.open("wb") as fh:
                        async for chunk in stream_resp.aiter_bytes(_DOWNLOAD_CHUNK_SIZE):
                            hasher.update(chunk)
                            fh.write(chunk)
                return hasher.hexdigest().lower()

            if first.status_code >= 400:
                raise DesktopReleaseProxyError(
                    f"GitHub asset endpoint failed (HTTP {first.status_code})",
                    status_code=502,
                )
            # Some enterprise GitHub mirrors return the payload directly without 302.
            data = first.content
            hasher.update(data)
            dest_tmp.write_bytes(data)
            return hasher.hexdigest().lower()

    async def _fetch_releases_from_github(self, config: ZeronXmcConfig) -> tuple[ParsedRelease, ...]:
        repo = config.desktop_github_repo.strip()
        if not repo or not _REPO_SLUG_RE.fullmatch(repo):
            raise DesktopReleaseProxyError("Invalid desktop GitHub repository slug", status_code=500)

        api_url = f"{config.desktop_github_api_base.rstrip('/')}/repos/{repo}/releases?per_page=20"
        fetch_json = self._fetch_json_override or self._default_fetch_json
        fetch_text = self._fetch_text_override or self._default_fetch_text

        raw_list = await fetch_json(api_url, self._github_headers(config))
        if not isinstance(raw_list, list):
            raise DesktopReleaseProxyError("Unexpected GitHub Releases API payload", status_code=502)

        tag_prefix = config.desktop_tag_prefix
        parsed: list[ParsedRelease] = []
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            if entry.get("draft") is True:
                continue
            tag = str(entry.get("tag_name") or "").strip()
            if not tag.startswith(tag_prefix):
                continue

            sums_asset = next(
                (
                    a
                    for a in (entry.get("assets") or [])
                    if isinstance(a, dict) and str(a.get("name") or "").strip() == "SHA256SUMS.txt"
                ),
                None,
            )
            if not sums_asset or not sums_asset.get("url"):
                logger.warning("zeron_xmc: release %s missing SHA256SUMS.txt; skipping", tag)
                continue
            try:
                sums_text = await fetch_text(
                    str(sums_asset["url"]),
                    self._github_headers(config, accept="application/octet-stream"),
                )
            except Exception as exc:
                logger.warning("zeron_xmc: failed to load SHA256SUMS.txt for %s: %s", tag, exc)
                continue

            sha_map = parse_sha256sums(sums_text)
            release = parse_github_release_entry(entry, tag_prefix=tag_prefix, sha256_map=sha_map)
            if release is not None:
                parsed.append(release)

        parsed.sort(key=lambda rel: rel.version_key, reverse=True)
        return tuple(parsed)

    async def list_releases(
        self,
        config: ZeronXmcConfig,
        *,
        force_refresh: bool = False,
    ) -> tuple[ParsedRelease, ...]:
        """Return cached or freshly fetched fork desktop releases."""
        cache_key = (
            config.desktop_github_repo.strip(),
            config.desktop_tag_prefix,
            config.desktop_github_api_base.rstrip("/"),
        )
        now = self._clock()
        ttl = float(max(30, config.desktop_metadata_ttl))

        if (
            self._cached_key == cache_key
            and self._cached_at > 0
            and (
                (not force_refresh and (now - self._cached_at) < ttl)
                or (force_refresh and (now - self._cached_at) < _MIN_REFRESH_INTERVAL_SECONDS)
            )
        ):
            return self._cached_releases

        async with self._meta_lock:
            now = self._clock()
            if (
                self._cached_key == cache_key
                and self._cached_at > 0
                and (
                    (not force_refresh and (now - self._cached_at) < ttl)
                    or (force_refresh and (now - self._cached_at) < _MIN_REFRESH_INTERVAL_SECONDS)
                )
            ):
                return self._cached_releases

            try:
                fresh = await self._fetch_releases_from_github(config)
            except Exception:
                if self._cached_key == cache_key and self._cached_releases and not force_refresh:
                    logger.warning(
                        "zeron_xmc: GitHub Releases refresh failed; serving stale cached metadata",
                        exc_info=True,
                    )
                    return self._cached_releases
                raise

            self._cached_key = cache_key
            self._cached_releases = fresh
            self._cached_at = self._clock()
            return fresh

    async def get_latest_payload(
        self,
        config: ZeronXmcConfig,
        *,
        edition: DesktopEdition,
        platform: str,
        arch: str,
        include_prerelease: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        norm_plat = normalize_platform(platform)
        norm_arch = normalize_arch(arch)
        if not config.desktop_github_repo.strip():
            return {
                "configured": False,
                "edition": edition,
                "platform": norm_plat,
                "arch": norm_arch,
                "latest": None,
                "channels": {"stable": None, "beta": None},
                "error": "服务端未配置桌面端更新仓库（ZERON_XMC_DESKTOP_GITHUB_REPO）。",
            }

        try:
            releases = await self.list_releases(config, force_refresh=force_refresh)
        except DesktopReleaseProxyError as exc:
            configured = bool(config.desktop_github_token)
            hint = (
                "服务端尚未配置私有仓库访问令牌（ZERON_XMC_DESKTOP_GITHUB_TOKEN）。"
                if not configured
                else str(exc)
            )
            return {
                "configured": configured,
                "edition": edition,
                "platform": norm_plat,
                "arch": norm_arch,
                "latest": None,
                "channels": {"stable": None, "beta": None},
                "error": hint,
            }

        selected, stable, beta = select_latest_asset(
            releases,
            edition=edition,
            platform=norm_plat,
            arch=norm_arch,
            include_prerelease=include_prerelease,
        )
        return {
            "configured": True,
            "edition": edition,
            "platform": norm_plat,
            "arch": norm_arch,
            "latest": selected.to_public_dict() if selected else None,
            "channels": {
                "stable": stable.to_public_dict() if stable else None,
                "beta": beta.to_public_dict() if beta else None,
            },
            "error": None,
        }

    async def resolve_and_cache_asset(
        self,
        config: ZeronXmcConfig,
        *,
        tag: str,
        filename: str,
    ) -> tuple[Path, ReleaseAssetInfo]:
        """Resolve a verified release asset and ensure it is cached on local disk."""
        if not is_safe_path_segment(tag) or not is_safe_path_segment(filename):
            raise DesktopReleaseProxyError("Invalid release tag or filename", status_code=400)
        if not tag.startswith(config.desktop_tag_prefix):
            raise DesktopReleaseProxyError("Release tag is outside allowed prefix", status_code=404)

        releases = await self.list_releases(config, force_refresh=False)
        asset = self._find_asset(releases, tag=tag, filename=filename)
        if asset is None:
            # Refresh once in case a brand-new release was just published.
            releases = await self.list_releases(config, force_refresh=True)
            asset = self._find_asset(releases, tag=tag, filename=filename)
        if asset is None:
            raise DesktopReleaseProxyError(
                f"Desktop release asset not found: {tag}/{filename}",
                status_code=404,
            )

        cache_root = _resolve_default_cache_dir(config)
        tag_dir = cache_root / asset.tag
        dest = tag_dir / asset.asset_name

        lock_key = (asset.tag, asset.asset_name)
        lock = self._asset_locks.setdefault(lock_key, asyncio.Lock())

        async with lock:
            if dest.is_file():
                existing_digest = await asyncio.to_thread(sha256_file_sync, dest)
                if existing_digest == asset.sha256:
                    return (dest, asset)
                logger.warning(
                    "zeron_xmc: cached desktop installer %s failed SHA-256 check; re-downloading",
                    dest,
                )
                dest.unlink(missing_ok=True)

            tag_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = tag_dir / f".{asset.asset_name}.part.{os.getpid()}.{secrets.token_hex(4)}"
            download_fn = self._download_asset_override or self._default_download_asset
            try:
                actual_digest = await download_fn(
                    asset.api_url,
                    self._github_headers(config, accept="application/octet-stream"),
                    tmp_path,
                )
                if actual_digest.lower() != asset.sha256:
                    raise DesktopReleaseProxyError(
                        f"Downloaded installer SHA-256 mismatch for {asset.asset_name}",
                        status_code=502,
                    )
                os.replace(tmp_path, dest)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise

            keep_tags = {rel.tag for rel in releases[:_MAX_CACHED_TAGS]}
            keep_tags.add(asset.tag)
            await asyncio.to_thread(_prune_old_tag_dirs, cache_root, keep_tags=keep_tags)
            return (dest, asset)

    @staticmethod
    def _find_asset(
        releases: tuple[ParsedRelease, ...],
        *,
        tag: str,
        filename: str,
    ) -> ReleaseAssetInfo | None:
        for rel in releases:
            if rel.tag != tag:
                continue
            for asset in rel.assets:
                if asset.asset_name == filename:
                    return asset
        return None
