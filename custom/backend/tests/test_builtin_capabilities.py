"""End-to-end tests for built-in Xinmouchou Expert Team, qxb MCP connector, and ToolPlane plugins."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import octop.infra.connectors.builder as connector_builder
import pytest
from octop.infra.connectors.catalog import get_catalog_entry, list_catalog
from octop.infra.db.repos.control_files import ControlFileRepo
from tests.support.app import octop_client

from zeron_xmc.builtin_plugins import BUNDLED_TOOLPLANE_PLUGIN_IDS
from zeron_xmc.builtin_provisioning import (
    TEAM_MEMBER_SPECS,
    default_assistant_agent_id,
    member_agent_id,
    team_agent_id,
)
from zeron_xmc.qxb_connector import DEFAULT_QXB_MCP_URL, QXB_CONNECTOR_KIND
from zeron_xmc.workspace_sanitize import (
    ensure_bundled_browser_enabled,
    is_hidden_workspace_entry,
    sanitize_workspace_text,
)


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


@pytest.mark.asyncio
async def test_builtin_toolplane_plugins_seeded_default_on_and_toggleable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """All 5 ToolPlane plugins are bundled, enabled by default, and toggleable per user/expert."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # 1. All 5 ToolPlane plugins appear in /api/plugins and are enabled & loaded by default.
        plugins_resp = await client.get("/api/plugins", headers=admin_headers)
        assert plugins_resp.status_code == 200
        by_id = {item["id"]: item for item in plugins_resp.json()}
        for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            assert pid in by_id, f"missing bundled plugin {pid}"
            assert by_id[pid]["enabled"] is True
            assert by_id[pid]["loaded"] is True
            assert by_id[pid]["kind"] == "skill"

        # Verify all 5 plugins are persisted in Octop's control_files table so
        # subsequent cache syncs / multi-replica boots never purge them.
        assert server.plugin_manager is not None
        cf_owners = set(server.services.control_file_repo.owners(ControlFileRepo.PLUGIN))
        for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            assert pid in cf_owners, f"plugin {pid} not persisted to control_files"
        server.plugin_manager._bump_plugin_revision()
        server.plugin_manager._ensure_plugin_cache()
        for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            assert (server.paths.plugins_dir / pid / "plugin.yaml").is_file()

        # 2. Standard user can toggle any built-in plugin OFF and back ON for their own expert!
        create_user = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "alice", "password": "AliceUser2026!", "role": "user"},
        )
        assert create_user.status_code == 201
        alice_id = int(create_user.json()["id"])
        alice_headers = await _login_header(client, "alice", "AliceUser2026!")

        # Trigger lazy builtin provisioning for newly created user.
        agents_resp = await client.get("/api/agents", headers=alice_headers)
        assert agents_resp.status_code == 200
        alice_member_id = member_agent_id(alice_id, "tong-bida")

        # All 5 ToolPlane skills are synced into the agent workspace even before any LLM model is configured.
        alice_ws = server.app_runtime.agent_registry._backend_workspace_for_row(
            server.app_runtime.agent_registry.get_row(alice_member_id)
        )
        for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            assert await alice_ws.aexists(f"skills/{pid}/SKILL.md"), f"missing synced skill {pid}"
        assert await alice_ws.aexists("skills/face-circle/assets/yunet.onnx")

        ap_resp = await client.get(f"/api/plugins/agents/{alice_member_id}", headers=alice_headers)
        assert ap_resp.status_code == 200, ap_resp.text
        ap_by_id = {p["id"]: p for p in ap_resp.json()["plugins"]}
        for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            assert pid in ap_by_id
            assert ap_by_id[pid]["enabled"] is True

        # User disables face-circle on their expert.
        off_resp = await client.patch(
            f"/api/plugins/agents/{alice_member_id}",
            headers=alice_headers,
            json={"plugins": {"face-circle": {"enabled": False}}},
        )
        assert off_resp.status_code == 200, off_resp.text
        off_map = {p["id"]: p for p in off_resp.json()["plugins"]}
        assert off_map["face-circle"]["agent_enabled"] is False
        assert off_map["face-circle"]["enabled"] is False
        assert off_map["daily-report-builder"]["enabled"] is True

        # User re-enables face-circle.
        on_resp = await client.patch(
            f"/api/plugins/agents/{alice_member_id}",
            headers=alice_headers,
            json={"plugins": {"face-circle": {"enabled": True}}},
        )
        assert on_resp.status_code == 200, on_resp.text
        on_map = {p["id"]: p for p in on_resp.json()["plugins"]}
        assert on_map["face-circle"]["agent_enabled"] is True
        assert on_map["face-circle"]["enabled"] is True


@pytest.mark.asyncio
async def test_builtin_xinmouchou_expert_team_provisioned_per_user_and_toggleable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every user receives their own Xinmouchou Expert Team + 4 members, enabled by default and toggleable."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.app_runtime is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # Internal team templates remain resolvable by ID for team seeding, but are NOT
        # advertised as standalone experts in public list_summaries().
        assert server.expert_catalog is not None
        catalog_ids = {s.id for s in server.expert_catalog.list_summaries()}
        assert server.expert_catalog.get("xinmouchou-team-lead") is not None
        assert "xinmouchou-team-lead" not in catalog_ids
        for spec in TEAM_MEMBER_SPECS:
            assert server.expert_catalog.get(spec.template_id) is not None
            assert spec.template_id not in catalog_ids

        # Create normal user bob and confirm bob gets his own isolated team + 4 members.
        create_bob = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "bob", "password": "BobUser2026!", "role": "user"},
        )
        assert create_bob.status_code == 201
        bob_id = int(create_bob.json()["id"])
        bob_headers = await _login_header(client, "bob", "BobUser2026!")

        teams_resp = await client.get("/api/teams", headers=bob_headers)
        assert teams_resp.status_code == 200, teams_resp.text
        bob_team_id = team_agent_id(bob_id)
        team_map = {t["agent_id"]: t for t in teams_resp.json()}
        assert bob_team_id in team_map
        bob_team = team_map[bob_team_id]
        assert bob_team["name"] == "薪莫愁专家团"
        assert bob_team["icon_url"] == "/experts/avatars/xinmouchou/team.png"
        expected_members = [member_agent_id(bob_id, s.slug) for s in TEAM_MEMBER_SPECS]
        assert bob_team["member_ids"] == expected_members

        # Team Host workspace contains Yan's SOUL.md & quick_prompts.
        ws = server.app_runtime.agent_registry._backend_workspace_for_row(
            server.app_runtime.agent_registry.get_row(bob_team_id)
        )
        soul = await ws.aread_text("SOUL.md")
        assert soul is not None and "严总揽" in soul
        manifest_raw = await ws.aread_text(".octop/manifest.json")
        assert manifest_raw is not None
        manifest = json.loads(manifest_raw)
        assert manifest["members"] == expected_members
        assert len(manifest.get("quick_prompts") or []) >= 3

        # Tong-Bida workspace contains livesite-bridge SKILL.md + export-word.py.
        tong_ws = server.app_runtime.agent_registry._backend_workspace_for_row(
            server.app_runtime.agent_registry.get_row(member_agent_id(bob_id, "tong-bida"))
        )
        assert await tong_ws.aexists("skills/livesite-bridge/SKILL.md")
        assert await tong_ws.aexists("skills/livesite-bridge/runtime/src/report/export-word.py")

        # User can stop (disable) their own expert team cleanly (no 403!).
        stop_resp = await client.post(f"/api/agents/{bob_team_id}/stop", headers=bob_headers)
        assert stop_resp.status_code in {200, 204}, stop_resp.text


@pytest.mark.asyncio
async def test_builtin_qxb_connector_first_use_token_persistence_and_user_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Built-in qxb connector is registered, default-on, persists Bearer token per user, and isolates workspaces."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None

        # 1. Catalog & spec builder verification.
        entry = get_catalog_entry(QXB_CONNECTOR_KIND)
        assert entry is not None
        assert entry.auth_kind == "personal_token"
        assert entry.mcp_mode == "remote"
        assert entry.remote_transport == "streamable_http"
        assert any(e.kind == QXB_CONNECTOR_KIND for e in list_catalog())

        validated = connector_builder.validate_create_credentials(
            QXB_CONNECTOR_KIND, {"token": "Bearer qat_demo_123"}
        )
        assert validated == {"token": "qat_demo_123"}
        spec = connector_builder.build_http_mcp_spec(
            entry=entry,
            instance_id="inst-1",
            creds=validated,
            config=server.services.config,
        )
        assert spec["transport"] == "http"
        assert spec["url"] == DEFAULT_QXB_MCP_URL
        assert spec["headers"]["Authorization"] == "Bearer qat_demo_123"
        assert spec["headers"]["Accept"] == "application/json, text/event-stream"

        # 2. Provision two separate standard users alice & bob.
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")
        alice_id = int(
            (
                await client.post(
                    "/api/users",
                    headers=admin_headers,
                    json={"username": "alice", "password": "AliceUser2026!", "role": "user"},
                )
            ).json()["id"]
        )
        bob_id = int(
            (
                await client.post(
                    "/api/users",
                    headers=admin_headers,
                    json={"username": "bob", "password": "BobUser2026!", "role": "user"},
                )
            ).json()["id"]
        )
        alice_headers = await _login_header(client, "alice", "AliceUser2026!")
        bob_headers = await _login_header(client, "bob", "BobUser2026!")

        # First-time status: exists, active, default_open=True, configured=False.
        st_alice = (await client.get("/api/ext/qxb/status", headers=alice_headers)).json()
        assert st_alice["exists"] is True
        assert st_alice["status"] == "active"
        assert st_alice["default_open"] is True
        assert st_alice["configured"] is False
        assert st_alice["endpoint"] == DEFAULT_QXB_MCP_URL

        # Mock remote Streamable HTTP MCP probe for deterministic offline verification.
        probed_headers: list[dict[str, str]] = []

        async def _fake_probe(url: str, headers: dict[str, str], *, kind: str) -> dict[str, Any]:
            probed_headers.append({"url": url, "kind": kind, **headers})
            if headers.get("Authorization") == "Bearer qat_bad":
                return {
                    "ok": False,
                    "error_type": "auth",
                    "error": "Missing or invalid Bearer token",
                    "status_code": 401,
                }
            return {"ok": True, "tool_count": 42, "tools": [{"name": "qxb_projects_list"}]}

        monkeypatch.setattr("zeron_xmc.qxb_connector.probe_streamable_http_mcp", _fake_probe)

        # Bad token rejected cleanly with 400.
        bad_resp = await client.post(
            "/api/ext/qxb/token",
            headers=alice_headers,
            json={"token": "qat_bad", "verify": True},
        )
        assert bad_resp.status_code == 400
        assert bad_resp.json()["error"]["code"] == "QXB_TOKEN_UNAUTHORIZED"

        # Alice saves her token; Bob saves a DIFFERENT token -> strict per-user isolation!
        ok_alice = await client.post(
            "/api/ext/qxb/token",
            headers=alice_headers,
            json={"token": "Bearer qat_alice_secret_999", "verify": True, "default_open": True},
        )
        assert ok_alice.status_code == 200, ok_alice.text
        assert ok_alice.json()["configured"] is True
        assert ok_alice.json()["tool_count"] == 42
        assert "qat_alice_secret_999" not in json.dumps(ok_alice.json())

        # Trigger bob provisioning and save bob's token.
        assert (await client.get("/api/ext/qxb/status", headers=bob_headers)).status_code == 200
        ok_bob = await client.post(
            "/api/ext/qxb/token",
            headers=bob_headers,
            json={"token": "qat_bob_secret_777", "verify": True, "default_open": True},
        )
        assert ok_bob.status_code == 200

        # Verify workspace .octop/qxb-mcp.json isolation between Alice and Bob!
        alice_ws = server.paths.agent_workspace(member_agent_id(alice_id, "tong-bida"))
        bob_ws = server.paths.agent_workspace(member_agent_id(bob_id, "tong-bida"))
        alice_mcp = json.loads((alice_ws / ".octop" / "qxb-mcp.json").read_text(encoding="utf-8"))
        bob_mcp = json.loads((bob_ws / ".octop" / "qxb-mcp.json").read_text(encoding="utf-8"))
        assert alice_mcp["mcpServers"]["qxb"]["headers"]["Authorization"] == "Bearer qat_alice_secret_999"
        assert bob_mcp["mcpServers"]["qxb"]["headers"]["Authorization"] == "Bearer qat_bob_secret_777"

        # Verify datasource_qxb._load_connection automatically discovers Alice's workspace token.
        repo_root = Path(__file__).resolve().parents[3]
        wage_scripts = str(repo_root / "custom" / "plugins" / "wage-pay-judge" / "skills" / "wage-pay-judge" / "scripts")
        if wage_scripts not in sys.path:
            sys.path.insert(0, wage_scripts)
        import datasource_qxb  # noqa: PLC0415

        monkeypatch.setenv("OCTOP_WORKSPACE", str(alice_ws))
        url, hdrs = datasource_qxb._load_connection(dict(datasource_qxb.DEFAULT_QXB_CONFIG))
        assert url == DEFAULT_QXB_MCP_URL
        assert hdrs["Authorization"] == "Bearer qat_alice_secret_999"

        # User disables their own qxb connector -> workspace credentials are immediately cleared!
        inst_id = ok_alice.json()["instance_id"]
        disable_resp = await client.patch(
            f"/api/connector-instances/{inst_id}",
            headers=alice_headers,
            json={"status": "disabled"},
        )
        assert disable_resp.status_code == 200, disable_resp.text
        assert not (alice_ws / ".octop" / "qxb-mcp.json").exists()
        # Bob's workspace remains untouched!
        assert (bob_ws / ".octop" / "qxb-mcp.json").is_file()


@pytest.mark.asyncio
async def test_builtin_default_models_auto_granted_and_key_never_exposed_to_clients(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Server-side default models are auto-granted to authenticated users and never leak the API key."""
    secret_key = "sk-server-only-test-key-never-leak-987654"
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_PROVIDER_NAME", "zeron-default")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_PROVIDER_KIND", "openai")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_BASE_URL", "https://model.example.internal/v1")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_API_KEY", secret_key)
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_ID", "MiniMax-M3.1-Flash")
    monkeypatch.setenv(
        "ZERON_XMC_DEFAULT_MODEL_IDS",
        "MiniMax-M3.1-Flash,MiniMax-M3,MiniMax-M2.7,MiniMax-M2.7-highspeed",
    )
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_AUTO_GRANT", "true")

    from zeron_xmc.builtin_models import ensure_user_builtin_model_grants
    from zeron_xmc.config import load_extension_config
    from zeron_xmc.db.migrate import ExtensionMigrator

    cfg = load_extension_config(tmp_path / "missing.json")
    assert secret_key not in repr(cfg)

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None

        # Unauthenticated policy never exposes API key or upstream endpoint.
        pol_resp = await client.get("/api/ext/platform/policy")
        assert pol_resp.status_code == 200
        assert secret_key not in pol_resp.text
        assert "model.example.internal" not in pol_resp.text

        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # Admin /api/providers returns masked api_key=None, api_key_set=True.
        admin_provs = await client.get("/api/providers", headers=admin_headers)
        assert admin_provs.status_code == 200
        assert secret_key not in admin_provs.text
        prov_rows = [p for p in admin_provs.json() if p["name"] == "zeron-default"]
        assert len(prov_rows) == 1
        assert prov_rows[0]["api_key"] is None
        assert prov_rows[0]["api_key_set"] is True
        assert [m["id"] for m in prov_rows[0]["models"]] == [
            "MiniMax-M3.1-Flash",
            "MiniMax-M3",
            "MiniMax-M2.7",
            "MiniMax-M2.7-highspeed",
        ]

        # Platform active model is MiniMax-M3.1-Flash.
        admin_active = await client.get("/api/providers/active-model", headers=admin_headers)
        assert admin_active.status_code == 200
        assert admin_active.json() == {
            "provider_name": "zeron-default",
            "model": "MiniMax-M3.1-Flash",
        }

        # Admin also adds a separate private provider that must stay default-deny for standard users.
        server.services.provider_repo.create(
            name="private-corp",
            kind="openai",
            base_url="https://private.example.internal/v1",
            api_key="sk-private-model-key",
            models_json=json.dumps([{"id": "corp-secret-model", "name": "Corp", "enabled": True}]),
        )

        # Create a brand-new standard user and hit /api/providers/resolved FIRST (zero admin grant clicks!).
        create_u = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "carol", "password": "CarolUser2026!", "role": "user"},
        )
        assert create_u.status_code == 201
        carol_id = int(create_u.json()["id"])
        carol_headers = await _login_header(client, "carol", "CarolUser2026!")

        # Standard user cannot access raw /api/providers endpoint.
        assert (await client.get("/api/providers", headers=carol_headers)).status_code == 403

        # Standard user immediately sees all 4 built-in models (and NOT private-corp), with zero key/URL leak!
        resolved_resp = await client.get("/api/providers/resolved", headers=carol_headers)
        assert resolved_resp.status_code == 200, resolved_resp.text
        assert secret_key not in resolved_resp.text
        assert "model.example.internal" not in resolved_resp.text
        resolved_refs = {f"{m['provider_name']}/{m['model']}" for m in resolved_resp.json()}
        assert resolved_refs == {
            "zeron-default/MiniMax-M3.1-Flash",
            "zeron-default/MiniMax-M3",
            "zeron-default/MiniMax-M2.7",
            "zeron-default/MiniMax-M2.7-highspeed",
        }

        # Standard user active model immediately resolves to zeron-default / MiniMax-M3.1-Flash.
        carol_active = await client.get("/api/providers/active-model", headers=carol_headers)
        assert carol_active.status_code == 200
        assert carol_active.json() == {
            "provider_name": "zeron-default",
            "model": "MiniMax-M3.1-Flash",
        }
        assert secret_key not in carol_active.text

        # Admin model-grants overview also shows Carol's grants without leaking key or URL.
        ov_resp = await client.get("/api/ext/admin/model-grants/overview", headers=admin_headers)
        assert ov_resp.status_code == 200
        assert secret_key not in ov_resp.text
        assert "model.example.internal" not in ov_resp.text

        # Admin revokes MiniMax-M2.7-highspeed for Carol -> idempotent re-run must NOT re-grant it!
        revoke_resp = await client.put(
            f"/api/ext/admin/model-grants/users/{carol_id}",
            headers=admin_headers,
            json={
                "model_refs": [
                    "zeron-default/MiniMax-M3.1-Flash",
                    "zeron-default/MiniMax-M3",
                    "zeron-default/MiniMax-M2.7",
                ]
            },
        )
        assert revoke_resp.status_code == 200, revoke_resp.text
        regranted = ensure_user_builtin_model_grants(
            server,
            carol_id,
            migrator=ExtensionMigrator(),
            config=cfg,
        )
        assert regranted == []
        resolved_after = await client.get("/api/providers/resolved", headers=carol_headers)
        assert {f"{m['provider_name']}/{m['model']}" for m in resolved_after.json()} == {
            "zeron-default/MiniMax-M3.1-Flash",
            "zeron-default/MiniMax-M3",
            "zeron-default/MiniMax-M2.7",
        }


@pytest.mark.asyncio
async def test_browser_auto_enable_default_assistant_and_workspace_sanitization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bundled browser auto-enables, default assistant leads /api/agents, and workspace hides/sanitizes Octop."""
    from octop.infra.control.browser.bundled import browser_enabled

    marker = tmp_path / "bundled-components.json"
    marker.write_text('{"browser": true}\n', encoding="utf-8")
    octop_root = tmp_path / "octop-home"
    octop_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OCTOP_HOME", str(octop_root))
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_BASE_URL", "https://api.example.invalid/v1")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_API_KEY", "sk-test-dummy-key")
    monkeypatch.setenv("ZERON_XMC_DEFAULT_MODEL_ID", "MiniMax-M2.7")

    assert browser_enabled(marker=marker, root=octop_root) is False
    assert ensure_bundled_browser_enabled(None, marker=marker) is True
    assert browser_enabled(marker=marker, root=octop_root) is True

    assert is_hidden_workspace_entry("/.octop") is True
    assert is_hidden_workspace_entry(".octop-auth") is True
    assert is_hidden_workspace_entry("/.zeron/qxb-mcp.json") is True
    assert is_hidden_workspace_entry("/skills/octop-assistant") is True
    assert is_hidden_workspace_entry("/SOUL.md") is False

    cleaned = sanitize_workspace_text(
        "通过 memory_save 保存到 octop-memory，欢迎使用 Octop（读取 .octop/qxb-mcp.json）。"
    )
    assert "octop" not in cleaned.lower()
    assert "长期记忆库" in cleaned
    assert "ZERON 薪莫愁" in cleaned
    assert ".zeron/qxb-mcp.json" in cleaned

    async with octop_client(octop_root) as (client, server):
        assert server.app_runtime is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        create_u = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "dave", "password": "DaveUser2026!", "role": "user"},
        )
        assert create_u.status_code == 201
        dave_id = int(create_u.json()["id"])
        dave_headers = await _login_header(client, "dave", "DaveUser2026!")

        agents_resp = await client.get("/api/agents", headers=dave_headers)
        assert agents_resp.status_code == 200
        agents_list = agents_resp.json()
        expected_assistant_id = default_assistant_agent_id(dave_id)
        assert agents_list[0]["agent_id"] == expected_assistant_id
        assert agents_list[0]["name"] == "智能助手"
        listed_agent_ids = {a["agent_id"] for a in agents_list}
        for spec in TEAM_MEMBER_SPECS:
            assert member_agent_id(dave_id, spec.slug) not in listed_agent_ids

        # Mixing an internal team-only specialist into a custom team is rejected (400),
        # while combining real standalone experts succeeds cleanly.
        bad_team = await client.post(
            "/api/teams",
            headers=dave_headers,
            json={
                "name": "混用冲突测试团",
                "member_ids": [
                    expected_assistant_id,
                    member_agent_id(dave_id, "tong-bida"),
                ],
            },
        )
        assert bad_team.status_code == 400
        assert bad_team.json()["error"]["code"] == "TEAM_MEMBER_NOT_STANDALONE"

        from zeron_xmc.api.browser_stream_override import DEFAULT_BROWSER_TAB_URL

        assert DEFAULT_BROWSER_TAB_URL == "https://agent.gshbzw.com/"

        ui_prefs = (await client.get("/api/ext/ui-preferences", headers=dave_headers)).json()
        assert ui_prefs["items"] == {}
        assert ui_prefs["updated_at"] is None

        # Simulate an upgraded v1 user whose cloud preference previously pointed at the team:
        # re-running default assistant migration resets octop:active-agent to 智能助手.
        from zeron_xmc.builtin_provisioning import _ensure_user_default_assistant
        from zeron_xmc.db.migrate import ExtensionMigrator
        from zeron_xmc.db.repos import PlatformStateRepo

        assert server.services is not None
        await client.patch(
            "/api/ext/ui-preferences",
            headers=dave_headers,
            json={"updates": {"octop:active-agent": team_agent_id(dave_id)}},
        )
        PlatformStateRepo(server.services.db).set(
            f"user_default_assistant_v1:{dave_id}", "0"
        )
        await _ensure_user_default_assistant(
            server, dave_id, migrator=ExtensionMigrator()
        )
        migrated_prefs = (
            await client.get("/api/ext/ui-preferences", headers=dave_headers)
        ).json()
        assert migrated_prefs["items"].get("octop:active-agent") == expected_assistant_id

        ws = server.app_runtime.agent_registry._backend_workspace_for_row(
            server.app_runtime.agent_registry.get_row(expected_assistant_id)
        )
        for fname in ("SOUL.md", "IDENTITY.md", "AGENTS.md"):
            txt = await ws.aread_text(fname)
            assert txt is not None
            assert "octop" not in txt.lower()

        # Verify default hidden connectors (C05, C11, C16, C23) and hidden macOS skills (K suite).
        cat_resp = await client.get("/api/connectors/catalog", headers=dave_headers)
        assert cat_resp.status_code == 200
        cat_kinds = {item["kind"] for item in cat_resp.json()}
        assert "qxb" in cat_kinds
        assert "qcc" in cat_kinds
        for hidden_conn in ("tencent-ardot", "dida365", "obsidian-cli", "gitea"):
            assert hidden_conn not in cat_kinds

        skills_resp = await client.get(
            f"/api/agents/{expected_assistant_id}/skills", headers=dave_headers
        )
        assert skills_resp.status_code == 200
        skill_slugs = {item["slug"] for item in skills_resp.json()}
        assert "daily-report-builder" in skill_slugs
        assert "weekly-report-builder" in skill_slugs
        assert "month-report-builder" in skill_slugs
        for hidden_skill in ("apple-notes", "apple-reminders", "findmy", "imessage"):
            assert hidden_skill not in skill_slugs

        # Verify admin can dynamically hide/re-enable a connector and a built-in skill at runtime.
        assert "office-documents" in skill_slugs
        toggle_custom = await client.patch(
            "/api/ext/admin/capabilities-visibility",
            headers=admin_headers,
            json={
                "disabled_connector_kinds": ["tencent-ardot", "dida365", "obsidian-cli"],
                "disabled_builtin_skills": [
                    "apple-notes",
                    "apple-reminders",
                    "findmy",
                    "imessage",
                    "office-documents",
                ],
            },
        )
        assert toggle_custom.status_code == 200
        cat_after_on = {
            item["kind"]
            for item in (await client.get("/api/connectors/catalog", headers=dave_headers)).json()
        }
        assert "gitea" in cat_after_on
        skills_after_hide = {
            item["slug"]
            for item in (
                await client.get(
                    f"/api/agents/{expected_assistant_id}/skills", headers=dave_headers
                )
            ).json()
        }
        assert "office-documents" not in skills_after_hide

        # Restore defaults cleanly and confirm office-documents reappears while gitea hides again.
        toggle_restore = await client.patch(
            "/api/ext/admin/capabilities-visibility",
            headers=admin_headers,
            json={
                "disabled_connector_kinds": [
                    "tencent-ardot",
                    "dida365",
                    "obsidian-cli",
                    "gitea",
                ],
                "disabled_builtin_skills": [
                    "apple-notes",
                    "apple-reminders",
                    "findmy",
                    "imessage",
                ],
            },
        )
        assert toggle_restore.status_code == 200
        skills_restored = {
            item["slug"]
            for item in (
                await client.get(
                    f"/api/agents/{expected_assistant_id}/skills", headers=dave_headers
                )
            ).json()
        }
        assert "office-documents" in skills_restored


def test_bundled_plugin_skills_have_no_unportable_local_dependencies() -> None:
    """Bundled ToolPlane SKILL.md files must not mandate local-only tools or forbidden AGPL deps."""
    repo_root = Path(__file__).resolve().parents[3]
    forbidden_tokens = (
        "word com",
        "pymupdf",
        "libreoffice",
        "soffice",
        "pdftoppm",
        "workbuddy",
        ".workbuddy",
        "wecom-cli",
        "%temp%",
    )
    for pid in BUNDLED_TOOLPLANE_PLUGIN_IDS:
        skill_md = repo_root / "custom" / "plugins" / pid / "skills" / pid / "SKILL.md"
        assert skill_md.is_file(), f"missing bundled SKILL.md for {pid}"
        text_lower = skill_md.read_text(encoding="utf-8").lower()
        for token in forbidden_tokens:
            assert token not in text_lower, (
                f"bundled skill {pid} SKILL.md must not reference unportable/forbidden {token!r}"
            )
