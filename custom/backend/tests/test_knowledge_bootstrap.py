"""Tests for built-in Knowledge Base bundling, seeding, pgvector check, and auto-enable."""

from __future__ import annotations

import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from octop.infra.agents.providers.onnx_service import (
    is_model_downloaded,
)
from octop.infra.agents.providers.onnx_service import (
    load_config as load_onnx_config,
)
from tests.support.app import octop_client

from zeron_xmc.bootstrap import bootstrap_platform_state
from zeron_xmc.config import (
    DEFAULT_KNOWLEDGE_EMBEDDING_MODEL,
    load_extension_config,
)
from zeron_xmc.db.repos import AuditEventRepo, PlatformStateRepo
from zeron_xmc.extension import extension
from zeron_xmc.knowledge_bootstrap import (
    _KNOWLEDGE_BOOTSTRAP_STATE_KEY,
    ensure_pgvector_extension,
    find_model_snapshot_in_dir,
    seed_bundled_embedding_model,
)


def _stage_fake_bundled_onnx(bundled_root: Path, *, hf_repo: str = "Qdrant/bge-small-zh-v1.5") -> Path:
    """Create a minimal valid HuggingFace-style ONNX cache tree under *bundled_root*."""
    repo_dir = bundled_root / ("models--" + hf_repo.replace("/", "--"))
    refs_dir = repo_dir / "refs"
    snap_dir = repo_dir / "snapshots" / "cos-mirror"
    refs_dir.mkdir(parents=True, exist_ok=True)
    snap_dir.mkdir(parents=True, exist_ok=True)
    (refs_dir / "main").write_text("cos-mirror\n", encoding="utf-8")
    (snap_dir / "config.json").write_text('{"model_type": "bert"}\n', encoding="utf-8")
    (snap_dir / "model.onnx").write_bytes(b"fake-onnx-weights-for-unit-test")
    return snap_dir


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


def test_knowledge_config_defaults_and_env_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Knowledge config follows defaults < config.json['zeron_xmc'] < ZERON_XMC_* env vars."""
    for key in (
        "ZERON_XMC_AUTO_ENABLE_KNOWLEDGE",
        "ZERON_XMC_KNOWLEDGE_EMBEDDING_MODEL",
        "ZERON_XMC_BUNDLED_EMBEDDING_DIR",
    ):
        monkeypatch.delenv(key, raising=False)

    cfg_path = tmp_path / "config.json"
    default_cfg = load_extension_config(cfg_path)
    assert default_cfg.auto_enable_knowledge is True
    assert default_cfg.knowledge_embedding_model == DEFAULT_KNOWLEDGE_EMBEDDING_MODEL
    assert default_cfg.bundled_embedding_dir == ""

    cfg_path.write_text(
        json.dumps(
            {
                "zeron_xmc": {
                    "auto_enable_knowledge": False,
                    "knowledge_embedding_model": "jinaai/jina-embeddings-v2-base-zh",
                    "bundled_embedding_dir": "/opt/custom-models",
                }
            }
        ),
        encoding="utf-8",
    )
    file_cfg = load_extension_config(cfg_path)
    assert file_cfg.auto_enable_knowledge is False
    assert file_cfg.knowledge_embedding_model == "jinaai/jina-embeddings-v2-base-zh"
    assert file_cfg.bundled_embedding_dir == "/opt/custom-models"

    monkeypatch.setenv("ZERON_XMC_AUTO_ENABLE_KNOWLEDGE", "true")
    monkeypatch.setenv("ZERON_XMC_KNOWLEDGE_EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
    monkeypatch.setenv("ZERON_XMC_BUNDLED_EMBEDDING_DIR", "/opt/zeron-xmc/bundled-embedding-models")
    env_cfg = load_extension_config(cfg_path)
    assert env_cfg.auto_enable_knowledge is True
    assert env_cfg.knowledge_embedding_model == "BAAI/bge-small-zh-v1.5"
    assert env_cfg.bundled_embedding_dir == "/opt/zeron-xmc/bundled-embedding-models"


def test_seed_bundled_embedding_model_is_idempotent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bundled weights copy cleanly once into $OCTOP_HOME/embedding_models and skip repeats."""
    octop_home = tmp_path / "home"
    bundled = tmp_path / "bundled"
    monkeypatch.setenv("OCTOP_HOME", str(octop_home))
    _stage_fake_bundled_onnx(bundled)

    assert not is_model_downloaded(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL)
    assert find_model_snapshot_in_dir(bundled, DEFAULT_KNOWLEDGE_EMBEDDING_MODEL) is not None

    # First call seeds weights into $OCTOP_HOME/embedding_models.
    assert seed_bundled_embedding_model(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL, bundled) is True
    assert is_model_downloaded(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL)

    # Second call is a fast no-op.
    assert seed_bundled_embedding_model(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL, bundled) is False


@pytest.mark.asyncio
async def test_bundled_knowledge_ready_out_of_box_and_preserves_admin_edits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With bundled ONNX weights, normal users immediately get usable Knowledge Bases on boot."""
    octop_home = tmp_path / "octop_home"
    bundled = tmp_path / "bundled_models"
    _stage_fake_bundled_onnx(bundled)

    monkeypatch.setenv("OCTOP_HOME", str(octop_home))
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")
    monkeypatch.setenv("ZERON_XMC_AUTO_ENABLE_KNOWLEDGE", "true")
    monkeypatch.setenv("ZERON_XMC_KNOWLEDGE_EMBEDDING_MODEL", DEFAULT_KNOWLEDGE_EMBEDDING_MODEL)
    monkeypatch.setenv("ZERON_XMC_BUNDLED_EMBEDDING_DIR", str(bundled))

    async with octop_client(octop_home) as (client, server):
        assert server.services is not None

        # Public health & policy report built-in knowledge base is immediately ready.
        ext_health = await client.get("/api/ext/health")
        assert ext_health.status_code == 200
        assert ext_health.json()["knowledge_ready"] is True
        assert ext_health.json()["knowledge_model"] == DEFAULT_KNOWLEDGE_EMBEDDING_MODEL

        policy = await client.get("/api/ext/platform/policy")
        assert policy.status_code == 200
        assert policy.json()["auto_enable_knowledge"] is True
        assert policy.json()["knowledge_embedding_model"] == DEFAULT_KNOWLEDGE_EMBEDDING_MODEL

        # Local ONNX service config was activated alongside knowledge_bases_enabled.
        onnx_cfg = load_onnx_config(server.services.settings_repo.get)
        assert onnx_cfg.enabled is True
        assert onnx_cfg.model == DEFAULT_KNOWLEDGE_EMBEDDING_MODEL

        # Audit event recorded.
        audit_types = {ev.event_type for ev in AuditEventRepo(server.services.db).list_recent(limit=20)}
        assert "ext.bootstrap.knowledge_enabled" in audit_types

        # Admin creates a standard business user (minimal permissions — no knowledge_settings).
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")
        create_user = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "alice", "password": "AliceUser2026!", "role": "user"},
        )
        assert create_user.status_code == 201
        alice_headers = await _login_header(client, "alice", "AliceUser2026!")

        # Normal user sees Knowledge Bases immediately usable without any manual install!
        cap_resp = await client.get("/api/knowledge-bases/capability", headers=alice_headers)
        assert cap_resp.status_code == 200
        cap = cap_resp.json()
        assert cap["feature_enabled"] is True
        assert cap["prerequisites_ok"] is True
        assert cap["usable"] is True
        assert cap["backend"] == "onnx"
        assert cap["selected_model"] == DEFAULT_KNOWLEDGE_EMBEDDING_MODEL
        assert cap["checks"]["deps_available"] is True
        assert cap["checks"]["model_downloaded"] is True

        # Normal user can immediately create a knowledge base.
        create_kb = await client.post(
            "/api/knowledge-bases",
            headers=alice_headers,
            json={"name": "薪酬制度库", "description": "企业薪酬与绩效制度"},
        )
        assert create_kb.status_code == 201, create_kb.text
        assert create_kb.json()["name"] == "薪酬制度库"

        # Simulate container recreate / K8s emptyDir pod: wipe local cache & rerun bootstrap.
        shutil.rmtree(octop_home / "embedding_models")
        assert not is_model_downloaded(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL)
        cfg = load_extension_config(server.paths.config)
        await bootstrap_platform_state(server, migrator=extension.migrator, config=cfg)
        assert is_model_downloaded(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL)
        cap_after_reseed = await client.get("/api/knowledge-bases/capability", headers=alice_headers)
        assert cap_after_reseed.json()["usable"] is True

        # If an administrator later disables Knowledge Bases explicitly, restarts preserve it!
        disable_resp = await client.put(
            "/api/knowledge-bases/feature",
            headers=admin_headers,
            json={"enabled": False},
        )
        assert disable_resp.status_code == 200
        assert disable_resp.json()["feature_enabled"] is False

        await bootstrap_platform_state(server, migrator=extension.migrator, config=cfg)
        cap_after_restart = await client.get("/api/knowledge-bases/capability", headers=alice_headers)
        assert cap_after_restart.json()["feature_enabled"] is False
        assert cap_after_restart.json()["usable"] is False


@pytest.mark.asyncio
async def test_auto_enable_skips_cleanly_when_disabled_or_weights_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing weights do not crash or lock out future auto-enable; opt-out stays disabled."""
    octop_home = tmp_path / "octop_home"
    bundled = tmp_path / "bundled_models"

    monkeypatch.setenv("OCTOP_HOME", str(octop_home))
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")
    monkeypatch.setenv("ZERON_XMC_AUTO_ENABLE_KNOWLEDGE", "true")
    monkeypatch.setenv("ZERON_XMC_BUNDLED_EMBEDDING_DIR", "")

    async with octop_client(octop_home) as (client, server):
        assert server.services is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # No weights yet: feature stays disabled and one-time state flag is NOT latched.
        cap1 = (await client.get("/api/knowledge-bases/capability", headers=admin_headers)).json()
        assert cap1["feature_enabled"] is False
        assert PlatformStateRepo(server.services.db).get(_KNOWLEDGE_BOOTSTRAP_STATE_KEY) is None

        # Once weights become available in bundled dir, next bootstrap auto-enables!
        _stage_fake_bundled_onnx(bundled)
        monkeypatch.setenv("ZERON_XMC_BUNDLED_EMBEDDING_DIR", str(bundled))
        cfg = load_extension_config(server.paths.config)
        await bootstrap_platform_state(server, migrator=extension.migrator, config=cfg)

        cap2 = (await client.get("/api/knowledge-bases/capability", headers=admin_headers)).json()
        assert cap2["feature_enabled"] is True
        assert cap2["usable"] is True
        assert PlatformStateRepo(server.services.db).get(_KNOWLEDGE_BOOTSTRAP_STATE_KEY) == "1"

    # Explicit opt-out keeps knowledge bases disabled even when bundled weights exist.
    opt_out_home = tmp_path / "opt_out_home"
    monkeypatch.setenv("OCTOP_HOME", str(opt_out_home))
    monkeypatch.setenv("ZERON_XMC_AUTO_ENABLE_KNOWLEDGE", "false")
    monkeypatch.setenv("ZERON_XMC_BUNDLED_EMBEDDING_DIR", str(bundled))

    async with octop_client(opt_out_home) as (client, _server):
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")
        cap = (await client.get("/api/knowledge-bases/capability", headers=admin_headers)).json()
        assert cap["feature_enabled"] is False
        assert cap["usable"] is False
        assert is_model_downloaded(DEFAULT_KNOWLEDGE_EMBEDDING_MODEL) is True


def test_ensure_pgvector_extension_behavior() -> None:
    """PostgreSQL vector extension helper creates when missing and fails softly on permission error."""

    class _FakeCursor:
        def __init__(self, row: Any) -> None:
            self._row = row

        def fetchone(self) -> Any:
            return self._row

    class _FakePgDb:
        dialect = "postgresql"

        def __init__(self, *, already_present: bool, raise_on_create: bool = False) -> None:
            self.already_present = already_present
            self.raise_on_create = raise_on_create
            self.executed: list[str] = []

        @contextmanager
        def connect(self) -> Any:
            db = self

            class _Conn:
                def execute(self, sql: str) -> _FakeCursor:
                    db.executed.append(sql)
                    return _FakeCursor((1,) if db.already_present else None)

            yield _Conn()

        @contextmanager
        def transaction(self) -> Any:
            db = self

            class _Conn:
                def execute(self, sql: str) -> None:
                    db.executed.append(sql)
                    if db.raise_on_create:
                        raise PermissionError("permission denied to create extension vector")

            yield _Conn()

    class _FakeServices:
        def __init__(self, db: Any) -> None:
            self.db = db

    class _FakeServer:
        def __init__(self, db: Any) -> None:
            self.services = _FakeServices(db)

    # Already present -> no CREATE EXTENSION needed.
    pg_present = _FakePgDb(already_present=True)
    assert ensure_pgvector_extension(_FakeServer(pg_present)) is True  # type: ignore[arg-type]
    assert len(pg_present.executed) == 1

    # Missing -> runs CREATE EXTENSION IF NOT EXISTS vector.
    pg_missing = _FakePgDb(already_present=False)
    assert ensure_pgvector_extension(_FakeServer(pg_missing)) is True  # type: ignore[arg-type]
    assert any("CREATE EXTENSION IF NOT EXISTS vector" in sql for sql in pg_missing.executed)

    # Permission error -> returns False without crashing startup.
    pg_denied = _FakePgDb(already_present=False, raise_on_create=True)
    assert ensure_pgvector_extension(_FakeServer(pg_denied)) is False  # type: ignore[arg-type]
