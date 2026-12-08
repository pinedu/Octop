"""End-to-end and unit tests for the ZERON 薪莫愁 backend extension & starter plugin."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool, _split_sql_statements
from octop.infra.extensions import EXTENSION_GROUP, load_extensions
from tests.support.app import octop_client, write_octop_config
from tests.support.auth import auth_header, bootstrap_admin

from zeron_xmc import __version__
from zeron_xmc.api.middleware import PLATFORM_HEADER, PLATFORM_VALUE
from zeron_xmc.api.overrides import install_backup_restore_hook
from zeron_xmc.config import load_extension_config
from zeron_xmc.db.migrate import VERSION_TABLE, ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo
from zeron_xmc.extension import extension
from zeron_xmc.jobs.heartbeat import HEARTBEAT_JOB_ID
from zeron_xmc.jobs.site_proactive_audit import PROACTIVE_AUDIT_JOB_ID


def test_entry_point_discovery() -> None:
    """(a) Installed package exposes the ``zeron_xmc`` octop.extensions entry point."""
    eps = list(importlib.metadata.entry_points(group=EXTENSION_GROUP))
    names = [ep.name for ep in eps]
    assert "zeron_xmc" in names

    loaded = load_extensions()
    by_name = {ext.name: ext.obj for ext in loaded}
    assert "zeron_xmc" in by_name
    assert by_name["zeron_xmc"] is extension


def test_config_layering_and_env_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defaults < config.json['zeron_xmc'] < ZERON_XMC_* env vars."""
    for key in (
        "ZERON_XMC_BRAND_NAME",
        "ZERON_XMC_BRAND_SHORT_NAME",
        "ZERON_XMC_PRIMARY_COLOR",
        "ZERON_XMC_DISABLE_SELF_UPDATE",
        "ZERON_XMC_EXTRA_CORS_ORIGINS",
        "ZERON_XMC_DISABLE_SETUP_WIZARD",
        "ZERON_XMC_STRICT_MODEL_ACCESS",
        "ZERON_XMC_MINIMAL_USER_PERMISSIONS",
        "ZERON_XMC_BOOTSTRAP_ADMIN_USERNAME",
        "ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD",
    ):
        monkeypatch.delenv(key, raising=False)

    cfg_path = tmp_path / "config.json"
    default_cfg = load_extension_config(cfg_path)
    assert default_cfg.brand_name == "ZERON 薪莫愁"
    assert default_cfg.brand_short_name == "ZERON"
    assert default_cfg.primary_color == "#1677ff"
    assert default_cfg.disable_self_update is True
    assert default_cfg.disable_setup_wizard is True
    assert default_cfg.strict_model_access is True
    assert default_cfg.minimal_user_permissions is True
    assert default_cfg.bootstrap_admin_username == "admin"
    assert default_cfg.bootstrap_admin_password == ""
    assert default_cfg.extra_cors_origins == ()

    cfg_path.write_text(
        json.dumps(
            {
                "zeron_xmc": {
                    "brand_name": "Custom Brand",
                    "brand_short_name": "CB",
                    "primary_color": "#0055aa",
                    "disable_self_update": False,
                    "extra_cors_origins": ["https://a.example"],
                }
            }
        ),
        encoding="utf-8",
    )
    file_cfg = load_extension_config(cfg_path)
    assert file_cfg.brand_name == "Custom Brand"
    assert file_cfg.brand_short_name == "CB"
    assert file_cfg.primary_color == "#0055aa"
    assert file_cfg.disable_self_update is False
    assert file_cfg.extra_cors_origins == ("https://a.example",)

    monkeypatch.setenv("ZERON_XMC_BRAND_NAME", "Env Brand")
    monkeypatch.setenv("ZERON_XMC_DISABLE_SELF_UPDATE", "true")
    monkeypatch.setenv("ZERON_XMC_EXTRA_CORS_ORIGINS", "https://b.example, https://c.example")
    env_cfg = load_extension_config(cfg_path)
    assert env_cfg.brand_name == "Env Brand"
    assert env_cfg.brand_short_name == "CB"
    assert env_cfg.disable_self_update is True
    assert env_cfg.extra_cors_origins == ("https://b.example", "https://c.example")


def test_migration_sql_files_portable_and_clean() -> None:
    """Both SQLite & PostgreSQL migration scripts avoid '?' literals and DO/TRIGGER blocks."""
    migrations_dir = Path(extension.migrator._migrations_dir)
    for filename in (
        "001_init.sql",
        "001_init.pg.sql",
        "002_model_access.sql",
        "002_model_access.pg.sql",
        "003_ui_preferences.sql",
        "003_ui_preferences.pg.sql",
        "004_project_workspaces.sql",
        "004_project_workspaces.pg.sql",
        "005_site_ontology.sql",
        "005_site_ontology.pg.sql",
        "006_ontostudio_governance.sql",
        "006_ontostudio_governance.pg.sql",
    ):
        sql = (migrations_dir / filename).read_text(encoding="utf-8")
        assert "?" not in sql, f"{filename} must not contain '?' (PgProxy hazard)"
        assert "DO $$" not in sql, f"{filename} must not contain DO $$ blocks"
        assert "CREATE TRIGGER" not in sql.upper(), f"{filename} must not contain triggers"
        stmts = _split_sql_statements(sql)
        assert len(stmts) >= 1
        joined = "\n".join(stmts)
        if filename.startswith("001_"):
            assert len(stmts) >= 3
            assert "ext_zeron_xmc_branding_settings" in joined
            assert "ext_zeron_xmc_user_profiles" in joined
            assert "ext_zeron_xmc_audit_events" in joined
        elif filename.startswith("002_"):
            assert len(stmts) >= 3
            assert "ext_zeron_xmc_user_model_grants" in joined
            assert "ext_zeron_xmc_platform_state" in joined
        elif filename.startswith("003_"):
            assert "ext_zeron_xmc_user_ui_preferences" in joined
        elif filename.startswith("004_"):
            assert len(stmts) >= 3
            assert "ext_zeron_xmc_projects" in joined
            assert "ext_zeron_xmc_project_bindings" in joined
            assert "ext_zeron_xmc_thread_projects" in joined
        elif filename.startswith("005_"):
            assert len(stmts) >= 3
            assert "ext_zeron_xmc_ontology_entities" in joined
            assert "ext_zeron_xmc_ontology_links" in joined
            assert "ext_zeron_xmc_ontology_audits" in joined
        else:
            assert len(stmts) >= 2
            assert "ext_zeron_xmc_ontology_certifications" in joined
            assert "ext_zeron_xmc_project_lifecycle" in joined


@pytest.mark.asyncio
async def test_branding_and_health_deferred_db_pre_setup(tmp_path: Path) -> None:
    """(b) /api/ext/branding, /health & /platform/policy return 200 even before DB is bound."""
    async with octop_client(tmp_path, bind_database=False) as (client, server):
        assert server.services is None
        brand_resp = await client.get("/api/ext/branding")
        assert brand_resp.status_code == 200
        assert brand_resp.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE
        assert brand_resp.json() == {
            "product_name": "ZERON 薪莫愁",
            "short_name": "ZERON",
            "primary_color": "#1677ff",
            "self_update_managed": True,
            "fork_version": __version__,
        }

        policy_resp = await client.get("/api/ext/platform/policy")
        assert policy_resp.status_code == 200
        assert policy_resp.json()["disable_setup_wizard"] is True
        assert policy_resp.json()["strict_model_access"] is True
        assert policy_resp.json()["bootstrap_pending"] is True

        health_resp = await client.get("/api/ext/health")
        assert health_resp.status_code == 200
        assert health_resp.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE
        health_data = health_resp.json()
        assert health_data["status"] == "ok"
        assert health_data["database_bound"] is False
        assert health_data["schema_version"] == 0
        assert health_data["expected_schema_version"] == 6

        # Private extension route still locked down pre-setup.
        profile_resp = await client.get("/api/ext/profile-extra")
        assert profile_resp.status_code == 503
        assert profile_resp.json() == {"setup_required": True}


@pytest.mark.asyncio
async def test_extension_full_http_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(b)(c)(d)(e)(f)(g)(h) Full lifecycle: setup, auth, profile CRUD, docs, self-update guard, DB, self-heal."""
    write_octop_config(tmp_path, enable_api_docs=True)
    # Exercise legacy setup wizard opt-out path here so upstream bootstrap_admin works;
    # managed zero-wizard bootstrap is thoroughly tested in test_platform_delivery_and_model_grants.py.
    monkeypatch.setenv("ZERON_XMC_DISABLE_SETUP_WIZARD", "false")
    # Fail loudly if anything tries to contact upstream PyPI while guarded.
    monkeypatch.setattr(
        "octop.api.routers.update.fetch_pypi_info",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("PyPI must not be probed")),
    )

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None

        # Heartbeat & proactive site audit system jobs registered on startup.
        assert server.app_runtime.cron_manager.has_system_job(HEARTBEAT_JOB_ID)
        assert server.app_runtime.cron_manager.has_system_job(PROACTIVE_AUDIT_JOB_ID)

        # (f) Isolated _ext_zeron_xmc_schema_version == 2 & upstream _schema_version == 26.
        with server.services.db.connect() as conn:
            upstream_ver = conn.execute("SELECT version FROM _schema_version").fetchone()[0]
            ext_ver = conn.execute(f"SELECT MAX(version) FROM {VERSION_TABLE}").fetchone()[0]
            tables = {
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
        assert upstream_ver == 26
        assert ext_ver == 6
        assert {
            "ext_zeron_xmc_branding_settings",
            "ext_zeron_xmc_user_profiles",
            "ext_zeron_xmc_audit_events",
            "ext_zeron_xmc_user_model_grants",
            "ext_zeron_xmc_platform_state",
            "ext_zeron_xmc_user_ui_preferences",
            "ext_zeron_xmc_projects",
            "ext_zeron_xmc_project_bindings",
            "ext_zeron_xmc_thread_projects",
            VERSION_TABLE,
        }.issubset(tables)

        # (b) Pre-setup (DB bound, 0 users): branding & health open, profile-extra 503.
        pre_brand = await client.get("/api/ext/branding")
        assert pre_brand.status_code == 200
        assert pre_brand.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE
        assert pre_brand.json()["product_name"] == "ZERON 薪莫愁"

        pre_health = await client.get("/api/ext/health")
        assert pre_health.status_code == 200
        assert pre_health.json()["database_bound"] is True
        assert pre_health.json()["schema_version"] == 6

        pre_profile = await client.get("/api/ext/profile-extra")
        assert pre_profile.status_code == 503

        # (d) /api/docs is NOT shadowed!
        docs_resp = await client.get("/api/docs")
        assert docs_resp.status_code == 200
        assert "text/html" in docs_resp.headers.get("content-type", "")
        assert docs_resp.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE

        openapi_resp = await client.get("/api/openapi.json")
        assert openapi_resp.status_code == 200
        paths = openapi_resp.json()["paths"]
        assert "/api/ext/branding" in paths
        assert "/api/ext/profile-extra" in paths

        # Complete setup wizard & create admin.
        await bootstrap_admin(client, tmp_path)

        # (c) Post-setup unauthenticated: public branding 200, profile-extra 401.
        assert (await client.get("/api/ext/branding")).status_code == 200
        assert (await client.get("/api/ext/profile-extra")).status_code == 401

        headers = await auth_header(client)

        # (c) Authenticated GET/PUT /api/ext/profile-extra + partial update + audit log.
        empty_profile = await client.get("/api/ext/profile-extra", headers=headers)
        assert empty_profile.status_code == 200
        assert empty_profile.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE
        data = empty_profile.json()
        assert data["username"] == "admin"
        assert data["employee_no"] == ""
        assert data["updated_at"] is None

        updated = await client.put(
            "/api/ext/profile-extra",
            headers=headers,
            json={
                "employee_no": "ZR-2026-001",
                "department": "薪酬研发部",
                "job_title": "首席架构师",
                "cost_center": "CC-100",
                "notes": "核心平台维护",
            },
        )
        assert updated.status_code == 200
        assert updated.headers.get(PLATFORM_HEADER) == PLATFORM_VALUE
        u_data = updated.json()
        assert u_data["employee_no"] == "ZR-2026-001"
        assert u_data["department"] == "薪酬研发部"
        assert u_data["job_title"] == "首席架构师"
        assert u_data["cost_center"] == "CC-100"
        assert u_data["notes"] == "核心平台维护"
        assert isinstance(u_data["updated_at"], int)

        partial = await client.put(
            "/api/ext/profile-extra",
            headers=headers,
            json={"job_title": "平台负责人"},
        )
        assert partial.status_code == 200
        assert partial.json()["employee_no"] == "ZR-2026-001"
        assert partial.json()["job_title"] == "平台负责人"

        # Branding DB override via PUT /api/ext/branding.
        brand_put = await client.put(
            "/api/ext/branding",
            headers=headers,
            json={"primary_color": "#0958d9"},
        )
        assert brand_put.status_code == 200
        assert brand_put.json()["primary_color"] == "#0958d9"
        assert brand_put.json()["product_name"] == "ZERON 薪莫愁"
        assert (await client.get("/api/ext/branding")).json()["primary_color"] == "#0958d9"

        audit_events = AuditEventRepo(server.services.db).list_recent(limit=10)
        event_types = [ev.event_type for ev in audit_events]
        assert "ext.profile_extra.updated" in event_types
        assert "ext.branding.updated" in event_types

        # (e) Self-update guard blocks PyPI overwrite & returns localized messages.
        status_resp = await client.get("/api/update/status", headers=headers)
        assert status_resp.status_code == 200
        status_body = status_resp.json()
        assert status_body["has_update"] is False
        assert status_body["updates_managed_by_shell"] is True
        assert status_body["self_update_managed"] is True
        assert status_body["managed_by"] == "ZERON 薪莫愁"

        upgrade_zh = await client.post(
            "/api/update/upgrade",
            headers={**headers, "Accept-Language": "zh-CN"},
            json={},
        )
        assert upgrade_zh.status_code == 403
        err_zh = upgrade_zh.json()["error"]
        assert err_zh["code"] == "SELF_UPDATE_MANAGED"
        assert "ZERON 薪莫愁" in err_zh["message"]
        assert "受控发布" in err_zh["message"]

        upgrade_en = await client.post(
            "/api/update/upgrade",
            headers={**headers, "Accept-Language": "en-US"},
            json={},
        )
        assert upgrade_en.status_code == 403
        err_en = upgrade_en.json()["error"]
        assert err_en["code"] == "SELF_UPDATE_MANAGED"
        assert "ZERON 薪莫愁" in err_en["message"]
        assert "controlled release" in err_en["message"]

        check_resp = await client.post("/api/update/check", headers=headers)
        assert check_resp.status_code == 403
        assert check_resp.json()["error"]["code"] == "SELF_UPDATE_MANAGED"

        settings_resp = await client.patch(
            "/api/update/settings",
            headers=headers,
            json={"stable_only": False},
        )
        assert settings_resp.status_code == 403
        assert settings_resp.json()["error"]["code"] == "SELF_UPDATE_MANAGED"

        # Non-overridden route on upstream update.router remains intact (404 for unknown task).
        progress_resp = await client.get(
            "/api/update/progress",
            params={"task_id": "nonexistent"},
            headers=headers,
        )
        assert progress_resp.status_code == 404

        # (g) Simulate upstream backup restore wiping extension tables while pool stays cached!
        with server.services.db.transaction() as conn:
            conn.execute("DROP TABLE ext_zeron_xmc_user_profiles")
            conn.execute(f"DROP TABLE {VERSION_TABLE}")

        # Even without manual invalidate(), arun_with_self_heal catches missing table & recovers!
        healed = await client.get("/api/ext/profile-extra", headers=headers)
        assert healed.status_code == 200
        assert healed.json()["employee_no"] == ""

        with server.services.db.connect() as conn:
            healed_ver = conn.execute(f"SELECT MAX(version) FROM {VERSION_TABLE}").fetchone()[0]
            upstream_ver_after = conn.execute("SELECT version FROM _schema_version").fetchone()[0]
        assert healed_ver == 6
        assert upstream_ver_after == 26

    # After shutdown, heartbeat job must be cleanly unscheduled.
    assert server.app_runtime is None or not server.app_runtime.cron_manager.has_system_job(
        HEARTBEAT_JOB_ID
    )


@pytest.mark.asyncio
async def test_backup_restore_hook_recreates_extension_tables(tmp_path: Path) -> None:
    """(g) BackupRestoreHookMiddleware invalidates & self-heals on backup restore."""
    pool = SqlitePool(tmp_path / "restore-test.db")
    run_migrations(pool)
    migrator = ExtensionMigrator()
    migrator.ensure_migrated(pool)

    class _FakeServices:
        db = pool

    class _FakeServer:
        services = _FakeServices()

    app = FastAPI()

    @app.post("/api/admin/backup/files/{filename}/restore")
    async def _fake_restore(filename: str) -> dict[str, Any]:
        # Simulate restoring an upstream backup that lacks extension tables.
        with pool.transaction() as conn:
            conn.execute("DROP TABLE IF EXISTS ext_zeron_xmc_user_profiles")
            conn.execute("DROP TABLE IF EXISTS ext_zeron_xmc_branding_settings")
            conn.execute("DROP TABLE IF EXISTS ext_zeron_xmc_audit_events")
            conn.execute(f"DROP TABLE IF EXISTS {VERSION_TABLE}")
        return {"ok": True, "name": filename}

    install_backup_restore_hook(app, server=_FakeServer(), migrator=migrator)  # type: ignore[arg-type]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.post("/api/admin/backup/files/backup-2026.tar.gz/restore")
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    # Before the client even makes another request, extension tables are already restored!
    with pool.connect() as conn:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        ext_ver = conn.execute(f"SELECT MAX(version) FROM {VERSION_TABLE}").fetchone()[0]
        upstream_ver = conn.execute("SELECT version FROM _schema_version").fetchone()[0]
    pool.close()

    assert {
        "ext_zeron_xmc_branding_settings",
        "ext_zeron_xmc_user_profiles",
        "ext_zeron_xmc_audit_events",
        "ext_zeron_xmc_user_model_grants",
        "ext_zeron_xmc_platform_state",
        "ext_zeron_xmc_user_ui_preferences",
        "ext_zeron_xmc_projects",
        "ext_zeron_xmc_project_bindings",
        "ext_zeron_xmc_thread_projects",
        VERSION_TABLE,
    }.issubset(tables)
    assert ext_ver == 6
    assert upstream_ver == 26


@pytest.mark.asyncio
async def test_extra_cors_preflight_allowed_pre_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Outer CORSMiddleware allows cross-origin preflight even before setup completes."""
    monkeypatch.setenv("ZERON_XMC_EXTRA_CORS_ORIGINS", "https://portal.zeron.example")
    async with octop_client(tmp_path, bind_database=False) as (client, _server):
        resp = await client.options(
            "/api/ext/branding",
            headers={
                "Origin": "https://portal.zeron.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "https://portal.zeron.example"


@pytest.mark.asyncio
async def test_starter_plugin_manifest_and_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Harness starter plugin declares valid plugin.yaml and registers working async tools."""
    repo_root = Path(__file__).resolve().parents[3]
    plugin_dir = repo_root / "custom" / "plugins" / "zeron-starter-plugin"
    manifest = yaml.safe_load((plugin_dir / "plugin.yaml").read_text(encoding="utf-8"))
    assert manifest["id"] == "zeron-starter-plugin"
    assert manifest["kind"] == "tool"
    assert manifest["entry"] == "main.py"

    spec = importlib.util.spec_from_file_location(
        "zeron_starter_plugin_main", plugin_dir / "main.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    registered: dict[str, dict[str, Any]] = {}

    class _FakeCtx:
        def tool(
            self,
            name: str,
            fn: Any,
            *,
            description: str = "",
            config_fields: list[dict[str, Any]] | None = None,
        ) -> None:
            registered[name] = {
                "fn": fn,
                "description": description,
                "config_fields": config_fields or [],
            }

    module.setup(_FakeCtx())
    assert "zeron_workspace_info" in registered
    assert "zeron_payroll_checklist" in registered
    assert len(registered["zeron_workspace_info"]["config_fields"]) >= 3

    info_json = await registered["zeron_workspace_info"]["fn"](tz="Asia/Shanghai")
    parsed = json.loads(info_json)
    assert parsed["platform"] == "ZERON 薪莫愁"
    assert parsed["company_name"] == "ZERON 薪莫愁"

    # Also verify runtime tool config override path.
    monkeypatch.setattr(
        module,
        "get_tool_config",
        lambda _name: {"company_name": "人和企服", "payroll_cycle": "每月 15 日"},
    )
    checklist = await registered["zeron_payroll_checklist"]["fn"](
        period="2026-11",
        department="薪酬研发部",
    )
    assert "人和企服" in checklist
    assert "每月 15 日" in checklist
    assert "2026-11" in checklist
    assert "薪酬研发部" in checklist


def test_deploy_compose_preserves_default_portal_market_origin() -> None:
    """Deploy compose overlays and env template must not silently disable OCTOP_PORTAL_ORIGIN.

    Upstream ``portal_base()`` treats an empty ``OCTOP_PORTAL_ORIGIN=""`` in ``os.environ`` as
    explicitly disabling the remote expert/plugin market. Compose overlays must therefore use
    ``${OCTOP_PORTAL_ORIGIN-https://octop.cloud}`` (no colon) so unset keeps the public market
    enabled while an explicit empty value still allows air-gapped disablement.
    """
    repo_root = Path(__file__).resolve().parents[3]
    server_compose = (repo_root / "custom" / "deploy" / "docker-compose.server.yml").read_text(
        encoding="utf-8"
    )
    custom_compose = (repo_root / "custom" / "deploy" / "docker-compose.custom.yml").read_text(
        encoding="utf-8"
    )
    env_example = (repo_root / "custom" / "deploy" / "server.env.example").read_text(
        encoding="utf-8"
    )

    assert "OCTOP_PORTAL_ORIGIN: ${OCTOP_PORTAL_ORIGIN-https://octop.cloud}" in server_compose
    assert "OCTOP_PORTAL_ORIGIN=${OCTOP_PORTAL_ORIGIN-https://octop.cloud}" in custom_compose
    assert "${OCTOP_PORTAL_ORIGIN:-}" not in server_compose
    assert "${OCTOP_PORTAL_ORIGIN:-}" not in custom_compose
    active_portal_lines = [
        line.strip()
        for line in env_example.splitlines()
        if line.strip().startswith("OCTOP_PORTAL_ORIGIN=")
    ]
    assert active_portal_lines == []
