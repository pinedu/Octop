"""Comprehensive tests for Project Workspaces, Desktop Tunnel, 0-diff Hooks, and Tasks Permission."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from octop.infra.agents.teams.file_target import (
    current_turn_file_target,
)
from octop.infra.bridge.local_workspace import lookup_peer_target
from octop.infra.db.repos.user_roles import SEEDED_USER_ROLE_ID, UserRoleRepo
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tests.support.app import octop_client

from zeron_xmc.bootstrap import (
    _MINIMAL_ROLE_V3_STATE_KEY,
    bootstrap_platform_state,
)
from zeron_xmc.config import MINIMAL_USER_ROLE_PERMISSIONS, load_extension_config
from zeron_xmc.db.repos import PlatformStateRepo
from zeron_xmc.desktop_tunnel import (
    DesktopPeerFileTarget,
    DesktopWorkspaceRegistry,
    GrantedWorkspace,
    LocalHostPeerFileTarget,
)
from zeron_xmc.extension import extension
from zeron_xmc.projects_repo import ProjectWorkspaceRepo
from zeron_xmc.workspace_hook import (
    DesktopWorkspaceOfflineStreamError,
    install_project_workspace_hooks,
)


async def _login_token(
    client: httpx.AsyncClient,
    username: str,
    password: str,
) -> str:
    resp = await client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, f"login failed for {username}: {resp.text}"
    return str(resp.json()["access_token"])


async def _login_header(
    client: httpx.AsyncClient,
    username: str,
    password: str,
) -> dict[str, str]:
    token = await _login_token(client, username, password)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_existing_standard_users_gain_tasks_permission_via_v3_upgrade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Upgrading from pre-v3 minimal permissions grants 'tasks' to existing users & role template."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.user_manager is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # Create a standard user and simulate a legacy pre-v3 installation lacking 'tasks'.
        create_resp = await client.post(
            "/api/users",
            headers=admin_headers,
            json={
                "username": "legacy_user",
                "password": "LegacyUser2026!",
                "role": "user",
                "display_name": "Legacy User",
            },
        )
        assert create_resp.status_code == 201
        legacy_uid = int(create_resp.json()["id"])

        role_repo = UserRoleRepo(server.services.db)
        old_perms = [p for p in MINIMAL_USER_ROLE_PERMISSIONS if p != "tasks"]
        role_repo.update(SEEDED_USER_ROLE_ID, permissions=old_perms)
        # Simulate a legacy pre-v3 user whose permissions lack 'tasks'.
        server.services.user_repo.set_permissions(legacy_uid, old_perms)
        with server.services.db.transaction() as conn:
            conn.execute(
                "DELETE FROM ext_zeron_xmc_platform_state WHERE state_key = ?",
                (_MINIMAL_ROLE_V3_STATE_KEY,),
            )

        cfg = load_extension_config(server.paths.config)
        await bootstrap_platform_state(server, migrator=extension.migrator, config=cfg)

        upgraded_role = role_repo.get(SEEDED_USER_ROLE_ID)
        assert upgraded_role is not None
        assert "tasks" in upgraded_role.permissions
        assert set(MINIMAL_USER_ROLE_PERMISSIONS).issubset(set(upgraded_role.permissions))

        legacy_headers = await _login_header(client, "legacy_user", "LegacyUser2026!")
        me_resp = await client.get("/api/auth/me", headers=legacy_headers)
        assert me_resp.status_code == 200
        assert "tasks" in me_resp.json()["permissions"]

        # Standard user can access /api/cron/settings (automation tasks) without 403.
        cron_resp = await client.get("/api/cron/settings", headers=legacy_headers)
        assert cron_resp.status_code == 200
        assert "timezone" in cron_resp.json()

        # Watermark is persisted so admin revoking 'tasks' later is respected.
        state_repo = PlatformStateRepo(server.services.db)
        assert state_repo.get(_MINIMAL_ROLE_V3_STATE_KEY) == "1"


@pytest.mark.asyncio
async def test_project_crud_bindings_threads_and_user_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full /api/ext/projects CRUD, reuse_existing, thread assignment, and multi-user isolation."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        for uname in ("alice", "bob"):
            r = await client.post(
                "/api/users",
                headers=admin_headers,
                json={
                    "username": uname,
                    "password": f"{uname.title()}Pass2026!",
                    "role": "user",
                    "display_name": uname.title(),
                },
            )
            assert r.status_code == 201

        alice_headers = await _login_header(client, "alice", "AlicePass2026!")
        bob_headers = await _login_header(client, "bob", "BobPass2026!")

        # 1. Alice creates a project bound to a local folder.
        created = await client.post(
            "/api/ext/projects",
            headers=alice_headers,
            json={
                "name": "Q3 薪酬核算",
                "device_id": "desk_alice_1",
                "local_path": "D:\\Work\\PayrollQ3",
                "hostname": "ALICE-PC",
                "platform": "win32",
                "allow_execute": True,
            },
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["reused"] is False
        proj = body["project"]
        pid = proj["project_id"]
        assert proj["name"] == "Q3 薪酬核算"
        assert proj["allow_execute"] is True
        assert len(proj["bindings"]) == 1
        assert proj["bindings"][0]["local_path"] == "D:\\Work\\PayrollQ3"

        # 2. reuse_existing=True returns the same project for the same (device_id, local_path).
        reused = await client.post(
            "/api/ext/projects",
            headers=alice_headers,
            json={
                "name": "Duplicate Name Ignored",
                "device_id": "desk_alice_1",
                "local_path": "D:\\Work\\PayrollQ3",
                "reuse_existing": True,
            },
        )
        assert reused.status_code == 200
        assert reused.json()["reused"] is True
        assert reused.json()["project"]["project_id"] == pid

        # 3. Patch name, default_agent_id, and allow_execute.
        patched = await client.patch(
            f"/api/ext/projects/{pid}",
            headers=alice_headers,
            json={
                "name": "Q3 薪酬核算（正式）",
                "default_agent_id": "xmc-u2-xinmouchou-team",
                "allow_execute": False,
            },
        )
        assert patched.status_code == 200
        p_proj = patched.json()["project"]
        assert p_proj["name"] == "Q3 薪酬核算（正式）"
        assert p_proj["default_agent_id"] == "xmc-u2-xinmouchou-team"
        assert p_proj["allow_execute"] is False

        # 4. Bind a second device to the same project.
        rebound = await client.put(
            f"/api/ext/projects/{pid}/binding",
            headers=alice_headers,
            json={
                "device_id": "desk_alice_mac",
                "local_path": "/Users/alice/PayrollQ3",
                "hostname": "Alice-MBP",
                "platform": "darwin",
            },
        )
        assert rebound.status_code == 200
        assert len(rebound.json()["project"]["bindings"]) == 2

        # 5. Assign a thread to the project, switch to cloud mode, then unassign.
        assign_resp = await client.put(
            f"/api/ext/projects/{pid}/threads/thr_test_001",
            headers=alice_headers,
            json={"agent_id": "agent_x", "execution_mode": "local"},
        )
        assert assign_resp.status_code == 200
        assert assign_resp.json()["assignment"]["execution_mode"] == "local"

        mode_resp = await client.patch(
            "/api/ext/projects/threads/thr_test_001/mode",
            headers=alice_headers,
            json={"execution_mode": "cloud"},
        )
        assert mode_resp.status_code == 200
        assert mode_resp.json()["assignment"]["execution_mode"] == "cloud"

        overview = await client.get("/api/ext/projects", headers=alice_headers)
        assert overview.status_code == 200
        data = overview.json()
        assert len(data["projects"]) == 1
        assert len(data["thread_assignments"]) == 1
        assert data["thread_assignments"][0]["thread_id"] == "thr_test_001"

        # 6. Cross-user isolation: Bob cannot see, modify, assign, or read FS of Alice's project.
        bob_list = await client.get("/api/ext/projects", headers=bob_headers)
        assert bob_list.status_code == 200
        assert bob_list.json()["projects"] == []

        bob_patch = await client.patch(
            f"/api/ext/projects/{pid}",
            headers=bob_headers,
            json={"name": "Hijacked"},
        )
        assert bob_patch.status_code == 404

        bob_fs = await client.get(
            f"/api/ext/projects/{pid}/fs/list",
            headers=bob_headers,
        )
        assert bob_fs.status_code == 404

        # 7. Calling /fs/list when desktop is offline returns 409 DESKTOP_WORKSPACE_OFFLINE.
        offline_fs = await client.get(
            f"/api/ext/projects/{pid}/fs/list",
            headers=alice_headers,
        )
        assert offline_fs.status_code == 409
        assert offline_fs.json()["error"]["code"] == "DESKTOP_WORKSPACE_OFFLINE"

        # 8. Unassign and delete cleanly.
        unassign = await client.delete(
            "/api/ext/projects/threads/thr_test_001",
            headers=alice_headers,
        )
        assert unassign.status_code == 200

        deleted = await client.delete(
            f"/api/ext/projects/{pid}",
            headers=alice_headers,
        )
        assert deleted.status_code == 200
        after_del = await client.get("/api/ext/projects", headers=alice_headers)
        assert after_del.json()["projects"] == []


@pytest.mark.asyncio
async def test_desktop_tunnel_rpc_and_workspace_hooks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify WebSocket tunnel RPC, turn hook injection/offline error, and HITL bind_turn_file_target."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None

        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")
        admin_me = await client.get("/api/auth/me", headers=admin_headers)
        admin_uid = int(admin_me.json()["id"])

        # Create a project + bind a thread to it.
        created = await client.post(
            "/api/ext/projects",
            headers=admin_headers,
            json={
                "name": "Local Repo",
                "device_id": "desk_win_1",
                "local_path": "C:\\Users\\Demo\\Repo",
                "hostname": "DEMO-WIN",
                "platform": "win32",
                "allow_execute": True,
            },
        )
        assert created.status_code == 200
        pid = created.json()["project"]["project_id"]

        repo = ProjectWorkspaceRepo(server.services.db)
        repo.assign_thread(
            thread_id="thr_local_1",
            project_id=pid,
            user_id=admin_uid,
            agent_id="agent_1",
            execution_mode="local",
        )

        # Install hooks onto a lightweight dummy processor & agent registry to test exact behavior.
        class _DummyProcessor:
            async def _build_dashboard_request(
                self,
                msg: Any,
                *,
                agent_id: str,
                user_id: int,
                session_key: str,
                thread_id: str,
                meta: dict[str, Any],
            ) -> dict[str, Any]:
                return {
                    "msg": msg,
                    "agent_id": agent_id,
                    "user_id": user_id,
                    "session_key": session_key,
                    "thread_id": thread_id,
                    "meta": dict(meta),
                }

        class _DummyGateway:
            def __init__(self) -> None:
                self._processor = _DummyProcessor()

        observed_hitl_target: list[Any] = []

        class _DummyAgentRegistry:
            async def resume_hitl(
                self,
                agent_id: str,
                thread_id: str,
                decisions: Any,
            ) -> AsyncIterator[str]:
                observed_hitl_target.append(current_turn_file_target())
                yield "resumed"

        class _DummyRuntime:
            def __init__(self) -> None:
                self.gateway = _DummyGateway()
                self.agent_registry = _DummyAgentRegistry()

        class _DummyServer:
            def __init__(self, real_srv: Any) -> None:
                self.services = real_srv.services
                self.app_runtime = _DummyRuntime()

        registry = DesktopWorkspaceRegistry()
        dummy_srv = _DummyServer(server)
        install_project_workspace_hooks(
            dummy_srv,  # type: ignore[arg-type]
            migrator=extension.migrator,
            registry=registry,
        )

        # A. While desktop tunnel is OFFLINE, _build_dashboard_request raises localized offline error.
        with pytest.raises(DesktopWorkspaceOfflineStreamError) as exc_info:
            await dummy_srv.app_runtime.gateway._processor._build_dashboard_request(
                {"text": "hello"},
                agent_id="agent_1",
                user_id=admin_uid,
                session_key="sess_1",
                thread_id="thr_local_1",
                meta={},
            )
        assert "本地文件夹未连接" in exc_info.value.localized_message("zh")
        assert "offline" in exc_info.value.localized_message("en").lower()

        # B. Register a mock online tunnel session supporting workspace.call -> workspace.result.
        sent_frames: list[dict[str, Any]] = []

        class _FakeWs:
            async def send_json(self, frame: dict[str, Any]) -> None:
                sent_frames.append(frame)
                if frame.get("type") == "workspace.call":
                    req_id = frame["id"]
                    op = frame["op"]
                    if op == "ls":
                        session.resolve_workspace_result(
                            req_id,
                            {"ok": True, "text": "README.md\nsrc/"},
                        )
                    elif op == "read_file":
                        session.resolve_workspace_result(
                            req_id,
                            {"ok": True, "text": "hello local"},
                        )

            async def close(self, code: int = 1000, reason: str = "") -> None:
                return None

        session = registry.register_session(
            user_id=admin_uid,
            device_id="desk_win_1",
            hostname="DEMO-WIN",
            platform="win32",
            ws=_FakeWs(),
            grants=[
                GrantedWorkspace(
                    project_id=pid,
                    local_path="C:\\Users\\Demo\\Repo",
                    allow_execute=True,
                )
            ],
        )

        # C. Now _build_dashboard_request injects bridge_file_target pointing to DesktopPeerFileTarget!
        built = await dummy_srv.app_runtime.gateway._processor._build_dashboard_request(
            {"text": "list files"},
            agent_id="agent_1",
            user_id=admin_uid,
            session_key="sess_1",
            thread_id="thr_local_1",
            meta={},
        )
        bft = built["meta"]["bridge_file_target"]
        assert bft["directory"] == "C:\\Users\\Demo\\Repo"
        assert bft["execute"] is True
        target = lookup_peer_target(bft["token"])
        assert isinstance(target, DesktopPeerFileTarget)

        ls_res = await target.call_text("ls", {"path": "."})
        assert "README.md" in ls_res
        read_res = await target.call_text("read_file", {"file_path": "README.md"})
        assert "hello local" in read_res

        # D. HITL resume hook binds current_turn_file_target() inside the async generator!
        chunks = [
            chunk
            async for chunk in dummy_srv.app_runtime.agent_registry.resume_hitl(
                "agent_1",
                "thr_local_1",
                [{"type": "approve"}],
            )
        ]
        assert chunks == ["resumed"]
        assert len(observed_hitl_target) == 1
        assert observed_hitl_target[0] is not None
        assert observed_hitl_target[0].bridge_token == bft["token"]
        assert observed_hitl_target[0].directory == "C:\\Users\\Demo\\Repo"
        assert observed_hitl_target[0].execute is True
        # ContextVar is cleanly reset after generator finishes.
        assert current_turn_file_target() is None

        # E. Switching thread to cloud mode bypasses local target injection even when offline.
        registry.unregister_session(session)
        repo.set_thread_execution_mode("thr_local_1", user_id=admin_uid, execution_mode="cloud")
        built_cloud = await dummy_srv.app_runtime.gateway._processor._build_dashboard_request(
            {"text": "cloud turn"},
            agent_id="agent_1",
            user_id=admin_uid,
            session_key="sess_1",
            thread_id="thr_local_1",
            meta={},
        )
        assert "bridge_file_target" not in built_cloud["meta"]

        # F. Cloud-only project group (no local folder bindings) never fails with offline error,
        # even if a legacy thread row has execution_mode="local", and defaults new assigns to "cloud".
        cloud_only = await client.post(
            "/api/ext/projects",
            headers=admin_headers,
            json={"name": "薪莫愁"},
        )
        assert cloud_only.status_code == 200
        cloud_pid = cloud_only.json()["project"]["project_id"]
        assert cloud_only.json()["project"]["bindings"] == []

        default_assign = await client.put(
            f"/api/ext/projects/{cloud_pid}/threads/thr_cloud_default",
            headers=admin_headers,
            json={"agent_id": "agent_1"},
        )
        assert default_assign.status_code == 200
        assert default_assign.json()["assignment"]["execution_mode"] == "cloud"

        repo.assign_thread(
            thread_id="thr_cloud_legacy_local",
            project_id=cloud_pid,
            user_id=admin_uid,
            agent_id="agent_1",
            execution_mode="local",
        )
        built_folderless = await dummy_srv.app_runtime.gateway._processor._build_dashboard_request(
            {"text": "cloud group turn"},
            agent_id="agent_1",
            user_id=admin_uid,
            session_key="sess_2",
            thread_id="thr_cloud_legacy_local",
            meta={},
        )
        assert "bridge_file_target" not in built_folderless["meta"]
        resumed_folderless = [
            chunk
            async for chunk in dummy_srv.app_runtime.agent_registry.resume_hitl(
                "agent_1",
                "thr_cloud_legacy_local",
                [{"type": "approve"}],
            )
        ]
        assert resumed_folderless == ["resumed"]


@pytest.mark.asyncio
async def test_desktop_ws_endpoint_handshake_and_auth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """/api/ext/desktop-workspace/ws enforces JWT auth and completes hello/grants.sync/ping."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, _server):
        token = await _login_token(client, "admin", "ZeronAdmin2026!")
        app = client._octop_app  # type: ignore[attr-defined]

        # Test WebSocket via Starlette's sync TestClient on the same FastAPI app.
        with TestClient(app) as tc:
            # Missing token -> rejected with 4401 close code.
            with (
                pytest.raises(WebSocketDisconnect),
                tc.websocket_connect("/api/ext/desktop-workspace/ws") as ws,
            ):
                ws.receive_json()

            # Valid token -> hello.ack, grants.ack, pong.
            with tc.websocket_connect(
                f"/api/ext/desktop-workspace/ws?token={token}"
            ) as ws:
                ws.send_json(
                    {
                        "type": "hello",
                        "device_id": "desk_ws_test",
                        "hostname": "TEST-HOST",
                        "platform": "win32",
                    }
                )
                ack = ws.receive_json()
                assert ack["type"] == "hello.ack"
                assert ack["device_id"] == "desk_ws_test"

                ws.send_json(
                    {
                        "type": "grants.sync",
                        "projects": [
                            {
                                "project_id": "prj_ws_1",
                                "local_path": "D:\\Demo",
                                "allow_execute": True,
                            }
                        ],
                    }
                )
                g_ack = ws.receive_json()
                assert g_ack["type"] == "grants.ack"
                assert g_ack["active_project_ids"] == ["prj_ws_1"]

                ws.send_json({"type": "ping"})
                pong = ws.receive_json()
                assert pong["type"] == "pong"


@pytest.mark.asyncio
async def test_local_host_peer_file_target_sandbox(tmp_path: Path) -> None:
    """LocalHostPeerFileTarget supports Studio fs_* ops, materialize, and blocks path traversal."""
    root = tmp_path / "project_root"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("TOP SECRET", encoding="utf-8")

    target = LocalHostPeerFileTarget(
        token="local_test_tok",
        directory=str(root),
        execute=False,
    )

    # Studio fs_write -> fs_list -> fs_read -> fs_stat
    written = await target.call("fs_write", {"path": "notes/hello.txt", "content": "hello zeron"})
    assert written["ok"] is True
    assert written["path"] == "notes/hello.txt"

    listed = await target.call("fs_list", {"path": "notes"})
    assert listed["ok"] is True
    assert any(e["name"] == "hello.txt" for e in listed["entries"])

    read_res = await target.call("fs_read", {"path": "notes/hello.txt"})
    assert read_res["ok"] is True
    assert read_res["kind"] == "text"
    assert read_res["content"] == "hello zeron"

    stat_res = await target.call("fs_stat", {"paths": ["notes/hello.txt", "notes/missing.txt"]})
    assert stat_res["stats"]["notes/hello.txt"]["exists"] is True
    assert stat_res["stats"]["notes/missing.txt"]["exists"] is False

    mat = await target.materialize("notes/hello.txt")
    assert mat.read_text(encoding="utf-8") == "hello zeron"

    # Path escape blocked
    with pytest.raises(ValueError, match="escapes"):
        await target.call("fs_read", {"path": "../secret.txt"})

    # Agent call_text (execute blocked when execute=False)
    exec_text = await target.call_text("execute", {"command": "echo hi"})
    assert "no shell" in exec_text.lower() or "error" in exec_text.lower()
