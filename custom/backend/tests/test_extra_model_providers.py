"""Tests for additional server-managed built-in model providers (``extra_model_providers``)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from tests.support.app import octop_client

from zeron_xmc.builtin_models import ensure_user_builtin_model_grants
from zeron_xmc.config import BuiltinModelSpec, load_extension_config
from zeron_xmc.db.migrate import ExtensionMigrator

_EXTRA_KEY = "sk-extra-provider-key-never-leak-123456"


def _extra_providers_json(*providers: dict[str, object]) -> str:
    return json.dumps(list(providers))


_RHDATA = {
    "name": "rhdata",
    "base_url": "https://model.example-extra.internal/v1/",
    "api_key": _EXTRA_KEY,
    "models": [{"id": "qwen4", "context_window": 1_000_000}],
}


async def _login_header(
    client: httpx.AsyncClient,
    username: str,
    password: str,
) -> dict[str, str]:
    resp = await client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, f"login failed for {username}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_extra_model_providers_parsed_from_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "ZERON_XMC_EXTRA_MODEL_PROVIDERS",
        _extra_providers_json(
            _RHDATA,
            # Collides with the default provider name -> skipped.
            {"name": "zeron-default", "base_url": "https://x/v1", "api_key": "k", "models": ["m"]},
            # Missing api_key -> skipped.
            {"name": "no-key", "base_url": "https://x/v1", "models": ["m"]},
            # Plain string model ids get default limits; duplicates collapse.
            {"name": "other", "base_url": "https://y/v1", "api_key": "k2", "models": ["a", "a"]},
        ),
    )

    cfg = load_extension_config(tmp_path / "missing.json")

    assert [p.name for p in cfg.extra_model_providers] == ["rhdata", "other"]
    rhdata = cfg.extra_model_providers[0]
    assert rhdata.kind == "openai"
    assert rhdata.base_url == "https://model.example-extra.internal/v1"
    assert rhdata.models == (BuiltinModelSpec(id="qwen4", context_window=1_000_000),)
    assert [m.id for m in cfg.extra_model_providers[1].models] == ["a"]
    assert _EXTRA_KEY not in repr(cfg)


def test_extra_model_providers_invalid_json_is_ignored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ZERON_XMC_EXTRA_MODEL_PROVIDERS", "[{not json")
    assert load_extension_config(tmp_path / "missing.json").extra_model_providers == ()


@pytest.mark.asyncio
async def test_extra_provider_seeded_and_auto_granted_without_leaking_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_BASE_URL", "https://model.example.internal/v1")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_API_KEY", "sk-default-key")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_IDS", "MiniMax-M3,MiniMax-M2.7")
    monkeypatch.setenv("ZERON_XMC_EXTRA_MODEL_PROVIDERS", _extra_providers_json(_RHDATA))

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None

        row = server.services.provider_repo.get_by_name("rhdata")
        assert row is not None
        assert row.base_url == "https://model.example-extra.internal/v1"
        assert row.api_key == _EXTRA_KEY
        models = row.get_models()
        assert [m["id"] for m in models] == ["qwen4"]
        assert models[0]["context_window"] == 1_000_000

        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # The extra provider never changes the platform active model when a default exists.
        active = await client.get("/api/providers/active-model", headers=admin_headers)
        assert active.json() == {"provider_name": "zeron-default", "model": "MiniMax-M3"}

        create_u = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "erin", "password": "ErinUser2026!", "role": "user"},
        )
        assert create_u.status_code == 201
        erin_id = int(create_u.json()["id"])
        erin_headers = await _login_header(client, "erin", "ErinUser2026!")

        resolved = await client.get("/api/providers/resolved", headers=erin_headers)
        assert resolved.status_code == 200, resolved.text
        assert _EXTRA_KEY not in resolved.text
        assert "example-extra.internal" not in resolved.text
        assert {f"{m['provider_name']}/{m['model']}" for m in resolved.json()} == {
            "zeron-default/MiniMax-M3",
            "zeron-default/MiniMax-M2.7",
            "rhdata/qwen4",
        }

        # Admin revokes a default model; adding another extra provider later must
        # grant only the new provider's models, not re-grant the revoked one.
        revoke = await client.put(
            f"/api/ext/admin/model-grants/users/{erin_id}",
            headers=admin_headers,
            json={"model_refs": ["zeron-default/MiniMax-M3", "rhdata/qwen4"]},
        )
        assert revoke.status_code == 200, revoke.text

        monkeypatch.setenv(
            "ZERON_XMC_EXTRA_MODEL_PROVIDERS",
            _extra_providers_json(
                _RHDATA,
                {"name": "second", "base_url": "https://z/v1", "api_key": "k3", "models": ["m2"]},
            ),
        )
        granted = ensure_user_builtin_model_grants(
            server,
            erin_id,
            migrator=ExtensionMigrator(),
            config=load_extension_config(tmp_path / "missing.json"),
        )
        assert granted == ["second/m2"]
