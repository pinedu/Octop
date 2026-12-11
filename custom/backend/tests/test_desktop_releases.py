"""Unit tests for the ZERON desktop private GitHub Releases proxy & verified disk cache."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import pytest

from zeron_xmc.config import ZeronXmcConfig, load_extension_config
from zeron_xmc.desktop_releases import (
    DesktopReleaseProxy,
    DesktopReleaseProxyError,
    classify_release_asset,
    parse_release_version,
    parse_sha256sums,
)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sample_releases(
    remote_bytes: bytes,
    local_bytes: bytes,
    beta_bytes: bytes,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, bytes]]:
    remote_name = "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe"
    local_name = "ZERON-XinMoChou-desktop-standalone-windows-amd64-0.2.0.exe"
    beta_name = "ZERON-XinMoChou-desktop-windows-amd64-0.3.0-beta.1.exe"

    releases = [
        # Upstream tag must be ignored unconditionally.
        {
            "tag_name": "v9.9.9",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-12-10T00:00:00Z",
            "body": "upstream",
            "assets": [
                {
                    "id": 999,
                    "name": "Octop-desktop-windows-amd64-9.9.9.exe",
                    "size": 100,
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/999",
                }
            ],
        },
        # Draft release must be ignored.
        {
            "tag_name": "fork-v0.9.0",
            "draft": True,
            "prerelease": False,
            "published_at": "2026-12-10T01:00:00Z",
            "body": "draft",
            "assets": [],
        },
        # Prerelease
        {
            "tag_name": "fork-v0.3.0-beta.1",
            "draft": False,
            "prerelease": True,
            "published_at": "2026-12-10T03:00:00Z",
            "body": "Beta notes",
            "assets": [
                {
                    "id": 301,
                    "name": beta_name,
                    "size": len(beta_bytes),
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/301",
                },
                {
                    "id": 302,
                    "name": "SHA256SUMS.txt",
                    "size": 100,
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/302",
                },
            ],
        },
        # Stable release with both remote and local installers
        {
            "tag_name": "fork-v0.2.0",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-12-10T02:00:00Z",
            "body": "Stable 0.2.0 notes",
            "assets": [
                {
                    "id": 201,
                    "name": remote_name,
                    "size": len(remote_bytes),
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/201",
                },
                {
                    "id": 202,
                    "name": local_name,
                    "size": len(local_bytes),
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/202",
                },
                {
                    "id": 203,
                    "name": "SHA256SUMS.txt",
                    "size": 200,
                    "url": "https://api.github.com/repos/pinedu/Octop/releases/assets/203",
                },
            ],
        },
    ]

    sums_by_url = {
        "https://api.github.com/repos/pinedu/Octop/releases/assets/203": (
            f"{_sha256_hex(remote_bytes)}  {remote_name}\n"
            f"{_sha256_hex(local_bytes)}  {local_name}\n"
        ),
        "https://api.github.com/repos/pinedu/Octop/releases/assets/302": (
            f"{_sha256_hex(beta_bytes)}  {beta_name}\n"
        ),
    }

    payloads_by_url = {
        "https://api.github.com/repos/pinedu/Octop/releases/assets/201": remote_bytes,
        "https://api.github.com/repos/pinedu/Octop/releases/assets/202": local_bytes,
        "https://api.github.com/repos/pinedu/Octop/releases/assets/301": beta_bytes,
    }
    return releases, sums_by_url, payloads_by_url


def test_parse_release_version_ordering() -> None:
    v_alpha = parse_release_version("0.2.0a1")
    v_beta = parse_release_version("0.2.0-beta.1")
    v_rc = parse_release_version("fork-v0.2.0rc1")
    v_final = parse_release_version("v0.2.0")
    v_next = parse_release_version("0.2.1")

    assert v_alpha is not None and v_beta is not None
    assert v_rc is not None and v_final is not None and v_next is not None
    assert v_alpha < v_beta < v_rc < v_final < v_next
    assert parse_release_version("not-a-version") is None


def test_parse_sha256sums_and_asset_classification() -> None:
    good_hash = "a" * 64
    sums = parse_sha256sums(
        f"# comment\n"
        f"{good_hash}  ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe\n"
        f"{good_hash} *./ZERON-XinMoChou-desktop-standalone-windows-arm64-0.2.0.exe\n"
        f"{good_hash}  ../evil.exe\n"
        f"short  bad.exe\n"
    )
    assert sums == {
        "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe": good_hash,
        "ZERON-XinMoChou-desktop-standalone-windows-arm64-0.2.0.exe": good_hash,
    }

    assert classify_release_asset("ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe") == (
        "remote",
        "windows",
        "amd64",
    )
    assert classify_release_asset(
        "ZERON-XinMoChou-desktop-standalone-windows-arm64-0.2.0.exe"
    ) == ("local", "windows", "arm64")
    assert classify_release_asset("Octop-desktop-windows-amd64-1.0.3.exe") is None
    assert classify_release_asset("../ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe") is None


def test_config_desktop_update_layering_and_token_redaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_key in (
        "ZERON_XMC_DESKTOP_GITHUB_REPO",
        "ZERON_XMC_DESKTOP_GITHUB_TOKEN",
        "ZERON_XMC_DESKTOP_TAG_PREFIX",
        "ZERON_XMC_DESKTOP_CACHE_DIR",
        "ZERON_XMC_DESKTOP_METADATA_TTL",
    ):
        monkeypatch.delenv(env_key, raising=False)

    cfg_path = tmp_path / "config.json"
    default_cfg = load_extension_config(cfg_path)
    assert default_cfg.desktop_github_repo == "pinedu/Octop"
    assert default_cfg.desktop_github_token == ""
    assert default_cfg.desktop_tag_prefix == "fork-v"
    assert default_cfg.desktop_metadata_ttl == 300

    monkeypatch.setenv("ZERON_XMC_DESKTOP_GITHUB_TOKEN", "ghp_super_secret_token_123")
    monkeypatch.setenv("ZERON_XMC_DESKTOP_METADATA_TTL", "600")
    env_cfg = load_extension_config(cfg_path)
    assert env_cfg.desktop_github_token == "ghp_super_secret_token_123"
    assert env_cfg.desktop_metadata_ttl == 600
    assert "ghp_super_secret_token_123" not in repr(env_cfg)


def test_proxy_selects_editions_caches_disk_and_verifies_sha256(tmp_path: Path) -> None:
    remote_bytes = b"REMOTE-NSIS-INSTALLER-PAYLOAD-0.2.0"
    local_bytes = b"LOCAL-SIDECAR-INSTALLER-PAYLOAD-0.2.0"
    beta_bytes = b"BETA-REMOTE-INSTALLER-PAYLOAD-0.3.0-beta.1"
    releases, sums_by_url, payloads_by_url = _sample_releases(
        remote_bytes, local_bytes, beta_bytes
    )

    api_calls = 0
    download_calls = 0
    seen_auth_headers: list[str | None] = []
    now = [100.0]

    async def fake_fetch_json(_url: str, headers: dict[str, str]) -> Any:
        nonlocal api_calls
        api_calls += 1
        seen_auth_headers.append(headers.get("Authorization"))
        return releases

    async def fake_fetch_text(url: str, _headers: dict[str, str]) -> str:
        return sums_by_url[url]

    async def fake_download(url: str, _headers: dict[str, str], dest_tmp: Path) -> str:
        nonlocal download_calls
        download_calls += 1
        await asyncio.sleep(0.02)
        payload = payloads_by_url[url]
        dest_tmp.write_bytes(payload)
        return _sha256_hex(payload)

    proxy = DesktopReleaseProxy(
        fetch_json=fake_fetch_json,
        fetch_text=fake_fetch_text,
        download_asset=fake_download,
        clock=lambda: now[0],
    )
    cfg = ZeronXmcConfig(
        desktop_github_repo="pinedu/Octop",
        desktop_github_token="ghp_test_token",
        desktop_tag_prefix="fork-v",
        desktop_cache_dir=str(tmp_path / "cache"),
        desktop_metadata_ttl=300,
    )

    async def run() -> None:
        # 1. Remote stable selection ignores upstream v9.9.9, drafts, and beta.
        remote_latest = await proxy.get_latest_payload(
            cfg, edition="remote", platform="win32", arch="x64"
        )
        assert remote_latest["configured"] is True
        assert remote_latest["error"] is None
        assert remote_latest["latest"]["tag"] == "fork-v0.2.0"
        assert remote_latest["latest"]["edition"] == "remote"
        assert remote_latest["latest"]["sha256"] == _sha256_hex(remote_bytes)
        assert "ghp_test_token" not in str(remote_latest)
        assert seen_auth_headers == ["Bearer ghp_test_token"]

        # 2. Local edition & prerelease channel reuse TTL metadata cache (api_calls stays 1).
        local_latest = await proxy.get_latest_payload(
            cfg, edition="local", platform="windows", arch="amd64"
        )
        assert local_latest["latest"]["asset_name"] == (
            "ZERON-XinMoChou-desktop-standalone-windows-amd64-0.2.0.exe"
        )
        beta_latest = await proxy.get_latest_payload(
            cfg, edition="remote", platform="windows", arch="amd64", include_prerelease=True
        )
        assert beta_latest["latest"]["tag"] == "fork-v0.3.0-beta.1"
        assert api_calls == 1

        # 3. Concurrent downloads for the same asset coalesce into ONE GitHub fetch.
        fname = "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe"
        results = await asyncio.gather(
            proxy.resolve_and_cache_asset(cfg, tag="fork-v0.2.0", filename=fname),
            proxy.resolve_and_cache_asset(cfg, tag="fork-v0.2.0", filename=fname),
            proxy.resolve_and_cache_asset(cfg, tag="fork-v0.2.0", filename=fname),
        )
        assert download_calls == 1
        cached_path, asset_info = results[0]
        assert cached_path.read_bytes() == remote_bytes
        assert asset_info.sha256 == _sha256_hex(remote_bytes)

        # 4. Subsequent request hits disk cache without re-downloading.
        cached_again, _ = await proxy.resolve_and_cache_asset(
            cfg, tag="fork-v0.2.0", filename=fname
        )
        assert cached_again == cached_path
        assert download_calls == 1

        # 5. Path traversal and upstream tags are rejected.
        with pytest.raises(DesktopReleaseProxyError) as exc_info:
            await proxy.resolve_and_cache_asset(cfg, tag="../etc", filename=fname)
        assert exc_info.value.status_code == 400

        with pytest.raises(DesktopReleaseProxyError) as exc_info2:
            await proxy.resolve_and_cache_asset(cfg, tag="v9.9.9", filename=fname)
        assert exc_info2.value.status_code == 404

    asyncio.run(run())


def test_proxy_rejects_corrupted_download_sha256(tmp_path: Path) -> None:
    remote_bytes = b"EXPECTED-INSTALLER-DATA"
    releases, sums_by_url, _ = _sample_releases(remote_bytes, b"local", b"beta")

    async def fake_fetch_json(_url: str, _headers: dict[str, str]) -> Any:
        return releases

    async def fake_fetch_text(url: str, _headers: dict[str, str]) -> str:
        return sums_by_url[url]

    async def corrupted_download(_url: str, _headers: dict[str, str], dest_tmp: Path) -> str:
        tampered = b"TAMPERED-INSTALLER-DATA"
        dest_tmp.write_bytes(tampered)
        return _sha256_hex(tampered)

    proxy = DesktopReleaseProxy(
        fetch_json=fake_fetch_json,
        fetch_text=fake_fetch_text,
        download_asset=corrupted_download,
    )
    cfg = ZeronXmcConfig(
        desktop_github_repo="pinedu/Octop",
        desktop_github_token="ghp_test_token",
        desktop_cache_dir=str(tmp_path / "cache"),
    )

    async def run() -> None:
        fname = "ZERON-XinMoChou-desktop-windows-amd64-0.2.0.exe"
        with pytest.raises(DesktopReleaseProxyError) as exc_info:
            await proxy.resolve_and_cache_asset(cfg, tag="fork-v0.2.0", filename=fname)
        assert exc_info.value.status_code == 502
        assert not (tmp_path / "cache" / "fork-v0.2.0" / fname).exists()
        # No partial files left behind.
        tag_dir = tmp_path / "cache" / "fork-v0.2.0"
        if tag_dir.exists():
            assert list(tag_dir.iterdir()) == []

    asyncio.run(run())
