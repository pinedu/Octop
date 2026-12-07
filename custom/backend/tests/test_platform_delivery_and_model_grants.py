"""End-to-end tests for zero-wizard delivery, minimal user role, and strict model grants."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from octop.infra.db.repos.user_roles import SEEDED_USER_ROLE_ID, UserRoleRepo
from octop.infra.errors import ErrorCode, OctopError
from tests.support.app import octop_client

from zeron_xmc.bootstrap import bootstrap_platform_state
from zeron_xmc.config import MINIMAL_USER_ROLE_PERMISSIONS, load_extension_config
from zeron_xmc.db.repos import AuditEventRepo
from zeron_xmc.extension import extension
from zeron_xmc.model_access import _enforce_and_pin_turn_request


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
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_setup_wizard_disabled_and_silent_ops_bootstrap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deferred DB silently binds on ASGI startup, provisions admin, and locks all /setup routes."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_USERNAME", "opsadmin")
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronOps2026!")
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_DISPLAY_NAME", "运维超管")

    async with octop_client(tmp_path, bind_database=False) as (client, server):
        assert server.database_bound is False

        # Trigger ASGI startup handlers just as uvicorn does on real boot.
        app = client._octop_app  # type: ignore[attr-defined]
        for handler in app.router.on_startup:
            await handler()

        assert server.database_bound is True
        assert server.user_manager is not None
        assert server.user_manager.count() == 1
        assert server.user_manager.get("opsadmin") is not None

        # /api/setup/status reports setup_required=False and hides DB driver.
        status_resp = await client.get("/api/setup/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["setup_required"] is False
        assert status_data["setup_disabled"] is True
        assert status_data["bootstrap_pending"] is False
        assert status_data["database_driver"] is None
        assert status_data["database_bound"] is True

        # Public platform policy agrees.
        policy_resp = await client.get("/api/ext/platform/policy")
        assert policy_resp.status_code == 200
        assert policy_resp.json()["disable_setup_wizard"] is True
        assert policy_resp.json()["strict_model_access"] is True
        assert policy_resp.json()["bootstrap_pending"] is False

        # Every DB / model / wizard setup endpoint is locked down with 403.
        blocked_calls: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", "/api/setup/presets", None),
            ("GET", "/api/setup/validate-token", None),
            ("POST", "/api/setup/test-database", {"driver": "sqlite"}),
            ("POST", "/api/setup/database", {"driver": "sqlite"}),
            ("POST", "/api/setup/begin", {}),
            ("POST", "/api/setup/verify-password", {"password": "any"}),
            ("POST", "/api/setup/initial-admin", {"username": "x", "password": "StrongPass1"}),
            ("POST", "/api/setup/test-provider", {"name": "a", "type": "openai", "model_id": "m"}),
            ("POST", "/api/setup/finish", {}),
        ]
        for method, path, payload in blocked_calls:
            resp = await client.request(
                method,
                path,
                json=payload,
                headers={"Accept-Language": "zh-CN"},
            )
            assert resp.status_code == 403, f"{method} {path} expected 403, got {resp.status_code}"
            err = resp.json()["error"]
            assert err["code"] == "SETUP_WIZARD_DISABLED"
            assert "数据库" in err["message"]

        # Ops-bootstrapped admin can sign in directly at /api/auth/login.
        admin_headers = await _login_header(client, "opsadmin", "ZeronOps2026!")
        me_resp = await client.get("/api/auth/me", headers=admin_headers)
        assert me_resp.status_code == 200
        assert me_resp.json()["username"] == "opsadmin"
        assert me_resp.json()["role"] == "admin"


@pytest.mark.asyncio
async def test_bootstrap_pending_when_ops_password_unset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When 0 users exist and no bootstrap password is set, setup stays blocked and pending=True."""
    monkeypatch.delenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", raising=False)

    async with octop_client(tmp_path) as (client, server):
        assert server.user_manager is not None
        assert server.user_manager.count() == 0

        status_resp = await client.get("/api/setup/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["setup_required"] is False
        assert status_resp.json()["setup_disabled"] is True
        assert status_resp.json()["bootstrap_pending"] is True

        policy_resp = await client.get("/api/ext/platform/policy")
        assert policy_resp.status_code == 200
        assert policy_resp.json()["bootstrap_pending"] is True

        db_resp = await client.post("/api/setup/database", json={"driver": "sqlite"})
        assert db_resp.status_code == 403


@pytest.mark.asyncio
async def test_minimal_user_role_permissions_and_admin_edit_preservation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default 'user' role is tightened once to Experts + Knowledge Bases + Connectors + Tasks."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        role_repo = UserRoleRepo(server.services.db)
        seeded = role_repo.get(SEEDED_USER_ROLE_ID)
        assert seeded is not None
        assert set(seeded.permissions) == set(MINIMAL_USER_ROLE_PERMISSIONS)
        assert "tasks" in seeded.permissions
        assert "providers" not in seeded.permissions
        assert "terminal" not in seeded.permissions

        # Creating a standard user via admin API inherits ONLY those minimal permissions.
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")
        create_resp = await client.post(
            "/api/users",
            headers=admin_headers,
            json={
                "username": "alice",
                "password": "AliceUser2026!",
                "role": "user",
                "display_name": "Alice",
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        alice_headers = await _login_header(client, "alice", "AliceUser2026!")
        alice_me = await client.get("/api/auth/me", headers=alice_headers)
        assert alice_me.status_code == 200
        assert set(alice_me.json()["permissions"]) == set(MINIMAL_USER_ROLE_PERMISSIONS)

        # If admin later customizes the 'user' role template, subsequent restarts preserve it.
        custom_perms = [*MINIMAL_USER_ROLE_PERMISSIONS, "terminal"]
        patch_role = await client.patch(
            f"/api/users/roles/{SEEDED_USER_ROLE_ID}",
            headers=admin_headers,
            json={"permissions": custom_perms},
        )
        assert patch_role.status_code == 200

        cfg = load_extension_config(server.paths.config)
        await bootstrap_platform_state(server, migrator=extension.migrator, config=cfg)
        after_restart = role_repo.get(SEEDED_USER_ROLE_ID)
        assert after_restart is not None
        assert "terminal" in after_restart.permissions


@pytest.mark.asyncio
async def test_strict_default_deny_and_dynamic_model_grants(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Normal users start with 0 models, cannot read /providers, and dynamically gain/lose access."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # Admin seeds two providers + global active model.
        server.services.provider_repo.create(
            name="alpha",
            kind="openai",
            base_url="https://secret-alpha.internal/v1",
            api_key="sk-alpha-secret",
            models_json=json.dumps(
                [
                    {"id": "model-a1", "name": "Alpha A1", "enabled": True, "input": ["text"]},
                    {"id": "model-a2", "name": "Alpha A2", "enabled": True, "input": ["text"]},
                ]
            ),
        )
        server.services.provider_repo.create(
            name="beta",
            kind="openai",
            base_url="https://secret-beta.internal/v1",
            api_key="sk-beta-secret",
            models_json=json.dumps(
                [{"id": "model-b1", "name": "Beta B1", "enabled": True, "input": ["text"]}]
            ),
        )
        server.services.settings_repo.set_active_model("alpha", "model-a1")

        # Create normal users alice and bob.
        alice_resp = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "alice", "password": "AliceUser2026!", "role": "user"},
        )
        assert alice_resp.status_code == 201
        alice_id = int(alice_resp.json()["id"])

        bob_resp = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "bob", "password": "BobUser2026!", "role": "user"},
        )
        assert bob_resp.status_code == 201
        bob_id = int(bob_resp.json()["id"])

        alice_headers = await _login_header(client, "alice", "AliceUser2026!")
        bob_headers = await _login_header(client, "bob", "BobUser2026!")

        # 1) Admin retains full access to providers & all 3 models.
        admin_providers = await client.get("/api/providers", headers=admin_headers)
        assert admin_providers.status_code == 200
        assert len(admin_providers.json()) == 2
        admin_resolved = await client.get("/api/providers/resolved", headers=admin_headers)
        assert admin_resolved.status_code == 200
        assert {f"{m['provider_name']}/{m['model']}" for m in admin_resolved.json()} == {
            "alpha/model-a1",
            "alpha/model-a2",
            "beta/model-b1",
        }

        # 2) Normal user (default-deny): cannot read /providers, sees 0 models, active-model empty.
        assert (await client.get("/api/providers", headers=alice_headers)).status_code == 403
        assert (await client.get("/api/providers/presets", headers=alice_headers)).status_code == 403
        assert (
            await client.get("/api/ext/admin/model-grants/overview", headers=alice_headers)
        ).status_code == 403

        alice_resolved = await client.get("/api/providers/resolved", headers=alice_headers)
        assert alice_resolved.status_code == 200
        assert alice_resolved.json() == []

        alice_active = await client.get("/api/providers/active-model", headers=alice_headers)
        assert alice_active.status_code == 200
        assert alice_active.json() == {"provider_name": "", "model": ""}

        # Runtime guard blocks both explicit and AUTO turns for unassigned user.
        registry = server.app_runtime.agent_registry
        assert registry.model_ref_allowed_for_user(alice_id, "alpha/model-a1") is False
        with pytest.raises(OctopError) as exc_auto:
            _enforce_and_pin_turn_request(
                registry, server, extension.migrator, {"user": alice_id, "model": None}
            )
        assert exc_auto.value.code == ErrorCode.RESOURCE_NOT_ALLOWED

        with pytest.raises(OctopError) as exc_explicit:
            _enforce_and_pin_turn_request(
                registry,
                server,
                extension.migrator,
                {"user": alice_id, "model": "alpha/model-a1"},
            )
        assert exc_explicit.value.code == ErrorCode.RESOURCE_NOT_ALLOWED

        # 3) Admin dynamically assigns beta/model-b1 directly to alice -> immediate effect!
        grant_alice = await client.put(
            f"/api/ext/admin/model-grants/users/{alice_id}",
            headers=admin_headers,
            json={"model_refs": ["beta/model-b1"]},
        )
        assert grant_alice.status_code == 200
        assert grant_alice.json()["direct_model_refs"] == ["beta/model-b1"]

        alice_resolved_2 = await client.get("/api/providers/resolved", headers=alice_headers)
        assert [f"{m['provider_name']}/{m['model']}" for m in alice_resolved_2.json()] == [
            "beta/model-b1"
        ]
        # Active model returns alice's allowed model (does not leak global alpha/model-a1).
        alice_active_2 = await client.get("/api/providers/active-model", headers=alice_headers)
        assert alice_active_2.json() == {"provider_name": "beta", "model": "model-b1"}

        # AUTO turn pins cleanly to beta/model-b1; ungranted alpha/model-a1 stays blocked.
        pinned = _enforce_and_pin_turn_request(
            registry, server, extension.migrator, {"user": alice_id, "model": None}
        )
        assert pinned["model"] == "beta/model-b1"
        assert registry.model_ref_allowed_for_user(alice_id, "beta/model-b1") is True
        assert registry.model_ref_allowed_for_user(alice_id, "alpha/model-a1") is False

        # 4) Admin creates user group + assigns alpha/model-a2 to group -> bob inherits immediately!
        grp_resp = await client.post(
            "/api/user-groups",
            headers=admin_headers,
            json={"name": "薪酬业务组", "description": "Payroll team", "enabled": True},
        )
        assert grp_resp.status_code == 201, grp_resp.text
        group_id = grp_resp.json()["user_group_id"]

        mem_resp = await client.put(
            f"/api/user-groups/{group_id}/members",
            headers=admin_headers,
            json={"user_ids": [bob_id]},
        )
        assert mem_resp.status_code == 200

        grp_grant = await client.put(
            f"/api/ext/admin/model-grants/groups/{group_id}",
            headers=admin_headers,
            json={"model_refs": ["alpha/model-a2"]},
        )
        assert grp_grant.status_code == 200
        assert grp_grant.json()["model_refs"] == ["alpha/model-a2"]

        bob_resolved = await client.get("/api/providers/resolved", headers=bob_headers)
        assert [f"{m['provider_name']}/{m['model']}" for m in bob_resolved.json()] == [
            "alpha/model-a2"
        ]

        # Disabling the group immediately revokes inherited model access.
        disable_grp = await client.patch(
            f"/api/user-groups/{group_id}",
            headers=admin_headers,
            json={"enabled": False},
        )
        assert disable_grp.status_code == 200
        bob_after_disable = await client.get("/api/providers/resolved", headers=bob_headers)
        assert bob_after_disable.json() == []

        # 5) Batch grant & batch revoke across multiple users.
        batch_grant = await client.post(
            "/api/ext/admin/model-grants/users/batch",
            headers=admin_headers,
            json={
                "user_ids": [alice_id, bob_id],
                "action": "grant",
                "model_refs": ["alpha/model-a1"],
            },
        )
        assert batch_grant.status_code == 200
        assert {
            f"{m['provider_name']}/{m['model']}"
            for m in (await client.get("/api/providers/resolved", headers=alice_headers)).json()
        } == {"alpha/model-a1", "beta/model-b1"}
        assert [
            f"{m['provider_name']}/{m['model']}"
            for m in (await client.get("/api/providers/resolved", headers=bob_headers)).json()
        ] == ["alpha/model-a1"]

        batch_revoke = await client.post(
            "/api/ext/admin/model-grants/users/batch",
            headers=admin_headers,
            json={
                "user_ids": [alice_id],
                "action": "revoke",
                "model_refs": ["alpha/model-a1"],
            },
        )
        assert batch_revoke.status_code == 200
        assert [
            f"{m['provider_name']}/{m['model']}"
            for m in (await client.get("/api/providers/resolved", headers=alice_headers)).json()
        ] == ["beta/model-b1"]

        # 6) Overview payload & audit log verification.
        overview_resp = await client.get(
            "/api/ext/admin/model-grants/overview",
            headers=admin_headers,
        )
        assert overview_resp.status_code == 200
        overview = overview_resp.json()
        assert overview["strict_mode"] is True
        assert len(overview["models"]) == 3
        users_by_name = {u["username"]: u for u in overview["users"]}
        assert users_by_name["alice"]["direct_model_refs"] == ["beta/model-b1"]
        assert users_by_name["alice"]["effective_model_refs"] == ["beta/model-b1"]
        assert users_by_name["bob"]["direct_model_refs"] == ["alpha/model-a1"]

        audit_types = {ev.event_type for ev in AuditEventRepo(server.services.db).list_recent(limit=20)}
        assert {
            "ext.bootstrap.admin_created",
            "ext.model_grants.user_updated",
            "ext.model_grants.group_updated",
            "ext.model_grants.batch_grant",
            "ext.model_grants.batch_revoke",
        }.issubset(audit_types)
