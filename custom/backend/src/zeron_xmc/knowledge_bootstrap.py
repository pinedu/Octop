"""Built-in knowledge base readiness: bundled ONNX weights, pgvector, and zero-config enable.

ZERON 薪莫愁 treats Knowledge Bases as a built-in core capability:
1. Local embedding runtime (``fastembed`` + ``onnxruntime`` + ``huggingface_hub``) is
   installed directly into the Python environment and Docker image (AGPL-free).
2. The default Chinese-optimized ONNX model (``BAAI/bge-small-zh-v1.5``) is pre-baked
   into the Docker image (``ZERON_XMC_BUNDLED_EMBEDDING_DIR``) or pre-cached locally.
3. On server startup, bundled weights are seeded into ``$OCTOP_HOME/embedding_models``,
   ``CREATE EXTENSION IF NOT EXISTS vector`` is ensured on PostgreSQL, and Knowledge
   Bases + local ONNX embedding service are enabled once automatically (preserving any
   subsequent administrator edits).
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from octop.infra.agents.providers.onnx_catalog import get_onnx_model_meta
from octop.infra.agents.providers.onnx_download import download_model_raced
from octop.infra.agents.providers.onnx_service import (
    OnnxServiceConfig,
    assert_catalog_model,
    embedding_models_dir,
    embedding_prerequisites_ok_for_model,
    local_embedding_deps_available,
    normalize_onnx_model_id,
    save_config,
)
from octop.infra.knowledge.gate import set_feature_enabled
from octop.infra.server import OctopServer

from zeron_xmc.config import (
    DEFAULT_KNOWLEDGE_EMBEDDING_MODEL,
    ZeronXmcConfig,
    load_extension_config,
)
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo, PlatformStateRepo

logger = logging.getLogger(__name__)

_KNOWLEDGE_BOOTSTRAP_STATE_KEY = "knowledge_base_v1_applied"
_PROBE_TEXT = "ZERON 薪莫愁 知识库向量自检"


def _alias_names(model_name: str) -> list[str]:
    names = [model_name]
    meta = get_onnx_model_meta(model_name)
    hf_source = meta.get("hf_source")
    if isinstance(hf_source, str) and hf_source.strip() and hf_source.strip() not in names:
        names.append(hf_source.strip())
    return names


def _has_onnx_weights(path: Path) -> bool:
    if not path.is_dir():
        return False
    try:
        for candidate in path.rglob("*.onnx"):
            if candidate.is_file():
                return True
    except OSError:
        return False
    return False


def _candidate_cache_names(model_name: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for alias in _alias_names(model_name):
        hf_dir = "models--" + alias.replace("/", "--")
        suffix = alias.split("/")[-1] if "/" in alias else alias
        for item in (hf_dir, suffix, f"fast-{suffix}"):
            if item not in seen:
                seen.add(item)
                names.append(item)
    return names


def find_model_snapshot_in_dir(cache_root: Path, model_name: str) -> Path | None:
    """Resolve a local ONNX snapshot directory under *cache_root* without network calls."""
    if not cache_root.is_dir():
        return None
    try:
        normalized = normalize_onnx_model_id(model_name)
    except ValueError:
        return None

    for alias in _alias_names(normalized):
        repo_dir = cache_root / ("models--" + alias.replace("/", "--"))
        ref = repo_dir / "refs" / "main"
        if ref.is_file():
            try:
                revision = ref.read_text(encoding="utf-8").strip()
            except OSError:
                revision = ""
            if revision:
                snapshot = repo_dir / "snapshots" / revision
                if _has_onnx_weights(snapshot):
                    return snapshot

        snapshots_dir = repo_dir / "snapshots"
        if snapshots_dir.is_dir():
            for child in sorted(snapshots_dir.iterdir()):
                if _has_onnx_weights(child):
                    return child

        suffix = alias.split("/")[-1] if "/" in alias else alias
        for direct in (cache_root / suffix, cache_root / f"fast-{suffix}"):
            if _has_onnx_weights(direct):
                return direct
    return None


def _write_downloaded_marker(cache_root: Path, model_name: str) -> None:
    marker = cache_root / ".downloaded" / model_name.replace("/", "--")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(model_name, encoding="utf-8")


def _copy_tree_atomic(src: Path, dst: Path) -> bool:
    """Copy *src* directory into *dst* atomically; skip if *dst* already has ONNX weights."""
    if _has_onnx_weights(dst):
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst.parent / f".seed-{dst.name}-{uuid.uuid4().hex[:8]}"
    try:
        try:
            shutil.copytree(src, tmp_dst, symlinks=(os.name != "nt"))
        except OSError:
            shutil.rmtree(tmp_dst, ignore_errors=True)
            shutil.copytree(src, tmp_dst, symlinks=False)

        if _has_onnx_weights(dst):
            return False
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        tmp_dst.replace(dst)
        return True
    finally:
        if tmp_dst.exists():
            shutil.rmtree(tmp_dst, ignore_errors=True)


def seed_bundled_embedding_model(
    model_name: str,
    bundled_dir: str | Path | None,
    *,
    target_dir: Path | None = None,
) -> bool:
    """Seed pre-baked ONNX weights from *bundled_dir* into the active model cache.

    Safe to call on every boot (including multi-replica Kubernetes pods with emptyDir
    and Docker container recreations with mounted ``/data/.octop`` volumes).
    Returns ``True`` when files were copied during this call.
    """
    raw_bundled = str(bundled_dir or "").strip()
    if not raw_bundled:
        return False
    bundled_path = Path(raw_bundled).expanduser()
    if not bundled_path.is_dir():
        return False

    try:
        normalized = normalize_onnx_model_id(model_name)
    except ValueError:
        logger.warning("zeron_xmc: invalid configured embedding model id %r", model_name)
        return False

    dest_root = target_dir if target_dir is not None else embedding_models_dir()
    dest_root.mkdir(parents=True, exist_ok=True)
    if find_model_snapshot_in_dir(dest_root, normalized) is not None:
        return False

    copied_any = False
    for dirname in _candidate_cache_names(normalized):
        src = bundled_path / dirname
        if _has_onnx_weights(src) and _copy_tree_atomic(src, dest_root / dirname):
            copied_any = True

    if copied_any and find_model_snapshot_in_dir(dest_root, normalized) is not None:
        _write_downloaded_marker(dest_root, normalized)
        logger.info(
            "zeron_xmc: seeded bundled ONNX embedding model %r from %s into %s",
            normalized,
            bundled_path,
            dest_root,
        )
        return True
    return False


def ensure_pgvector_extension(server: OctopServer) -> bool:
    """Ensure PostgreSQL ``vector`` extension is enabled when running on PostgreSQL.

    Never fails server startup if the database role lacks ``CREATE EXTENSION`` privileges
    (e.g. managed PostgreSQL where a DBA manages extensions) — logs a warning instead.
    """
    if server.services is None or server.services.db.dialect != "postgresql":
        return False

    db = server.services.db
    try:
        with db.connect() as conn:
            row = conn.execute("SELECT 1 FROM pg_type WHERE typname = 'vector'").fetchone()
            if row is not None:
                return True
        with db.transaction() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        logger.info("zeron_xmc: ensured PostgreSQL pgvector extension ('vector') is enabled")
        return True
    except Exception as exc:
        logger.warning(
            "zeron_xmc: could not automatically enable PostgreSQL pgvector extension (%s). "
            "Knowledge base vector search on PostgreSQL requires `CREATE EXTENSION vector`.",
            exc,
        )
        return False


def ensure_default_knowledge_base(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> bool:
    """Seed bundled ONNX weights, ensure pgvector, and auto-enable Knowledge Bases once.

    - Bundled model seeding and pgvector check run on every boot (idempotent fast no-ops
      when already present), so container recreations and multi-replica pods always work.
    - Enabling the DB feature flag runs at most once per database (tracked in
      ``ext_zeron_xmc_platform_state``) and never overwrites an existing administrator
      configuration (whether enabled with another model or explicitly disabled).
    """
    if server.services is None:
        return False

    model = config.knowledge_embedding_model.strip() or DEFAULT_KNOWLEDGE_EMBEDDING_MODEL
    settings_repo = server.services.settings_repo

    # 1. Always ensure baked weights are materialized into $OCTOP_HOME/embedding_models.
    if config.bundled_embedding_dir:
        seed_bundled_embedding_model(model, config.bundled_embedding_dir)
        # If an admin previously switched to another ONNX model that also happens to be baked,
        # ensure it is seeded too.
        current_model = (settings_repo.get("knowledge_embedding_model") or "").strip()
        if current_model and current_model != model:
            seed_bundled_embedding_model(current_model, config.bundled_embedding_dir)

    # 2. Always ensure pgvector extension exists on PostgreSQL deployments.
    ensure_pgvector_extension(server)

    if not config.auto_enable_knowledge:
        return False

    db = server.services.db

    def _apply() -> bool:
        state_repo = PlatformStateRepo(db)
        if state_repo.get(_KNOWLEDGE_BOOTSTRAP_STATE_KEY) == "1":
            return False

        # Respect any explicit admin setting already stored before this bootstrap ran.
        existing_flag = settings_repo.get("knowledge_bases_enabled")
        if existing_flag is not None:
            state_repo.set(_KNOWLEDGE_BOOTSTRAP_STATE_KEY, "1")
            return False

        if not embedding_prerequisites_ok_for_model(model):
            logger.info(
                "zeron_xmc: skipping auto-enable for knowledge bases because local ONNX "
                "prerequisites for %r are not yet present (deps=%s, cache_dir=%s). "
                "Run `python -m zeron_xmc.knowledge_bootstrap --ensure-local` or bake the "
                "model into the image.",
                model,
                local_embedding_deps_available(),
                embedding_models_dir(),
            )
            return False

        set_feature_enabled(
            settings_repo.get,
            settings_repo.set,
            enabled=True,
            backend="onnx",
            model=model,
            provider_repo=server.services.provider_repo,
        )
        save_config(
            settings_repo.set,
            OnnxServiceConfig(enabled=True, model=model),
        )
        state_repo.set(_KNOWLEDGE_BOOTSTRAP_STATE_KEY, "1")
        AuditEventRepo(db).record(
            actor_user_id=None,
            actor_username="system",
            event_type="ext.bootstrap.knowledge_enabled",
            target="knowledge_bases",
            payload={
                "backend": "onnx",
                "model": model,
                "source": "platform_bootstrap",
            },
        )
        logger.info(
            "zeron_xmc: auto-enabled built-in knowledge bases with local ONNX model %r",
            model,
        )
        return True

    return migrator.run_with_self_heal(db, _apply)


def verify_embedding_model_in_dir(cache_root: Path, model_name: str) -> int:
    """Load *model_name* strictly offline from *cache_root* and return embedding dimension."""
    if not local_embedding_deps_available():
        raise RuntimeError(
            "fastembed is not installed. Sync with `uv sync --inexact --extra local-embedding`."
        )
    verified_model = assert_catalog_model(model_name)
    snapshot = find_model_snapshot_in_dir(cache_root, verified_model)
    if snapshot is None:
        raise RuntimeError(f"ONNX weights for {verified_model!r} not found under {cache_root}")

    from fastembed import TextEmbedding

    embedder = TextEmbedding(
        model_name=verified_model,
        cache_dir=str(cache_root),
        threads=2,
        specific_model_path=str(snapshot),
        local_files_only=True,
    )
    vectors = [list(vec) for vec in embedder.embed([_PROBE_TEXT], batch_size=1)]
    if not vectors or not vectors[0]:
        raise RuntimeError(f"ONNX probe for {verified_model!r} returned an empty vector")
    return len(vectors[0])


def download_and_verify_embedding_model(
    model_name: str,
    target_dir: Path,
    *,
    verify: bool = True,
) -> dict[str, Any]:
    """Download *model_name* into *target_dir* if missing, then optionally verify offline."""
    if not local_embedding_deps_available():
        raise RuntimeError(
            "fastembed is not installed. Sync with `uv sync --inexact --extra local-embedding`."
        )
    verified_model = assert_catalog_model(model_name)
    target_dir.mkdir(parents=True, exist_ok=True)

    downloaded_now = False
    winner = "cached"
    if find_model_snapshot_in_dir(target_dir, verified_model) is None:
        winner = download_model_raced(verified_model, target_dir)
        downloaded_now = True

    if find_model_snapshot_in_dir(target_dir, verified_model) is None:
        raise RuntimeError(f"Downloaded {verified_model!r} but no ONNX snapshot found in {target_dir}")
    _write_downloaded_marker(target_dir, verified_model)

    dim = verify_embedding_model_in_dir(target_dir, verified_model) if verify else None
    return {
        "model": verified_model,
        "target_dir": str(target_dir),
        "source": winner,
        "downloaded_now": downloaded_now,
        "dim": dim,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m zeron_xmc.knowledge_bootstrap",
        description="Pre-download and verify the built-in ONNX embedding model for ZERON 薪莫愁.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--download-to",
        type=Path,
        help="Download (if missing) into this directory (used for Docker image baking).",
    )
    group.add_argument(
        "--ensure-local",
        action="store_true",
        help="Download (if missing) into the active $OCTOP_HOME/embedding_models cache.",
    )
    group.add_argument(
        "--verify-only",
        type=Path,
        help="Verify offline ONNX loading and inference from an existing cache directory.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Catalog ONNX embedding model id (default: {DEFAULT_KNOWLEDGE_EMBEDDING_MODEL}).",
    )
    parser.add_argument(
        "--verify",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run an offline embedding self-check after downloading (default: true).",
    )
    args = parser.parse_args(argv)

    cfg = load_extension_config()
    model_name = (args.model or cfg.knowledge_embedding_model or DEFAULT_KNOWLEDGE_EMBEDDING_MODEL).strip()

    try:
        if args.verify_only is not None:
            dim = verify_embedding_model_in_dir(args.verify_only.expanduser(), model_name)
            print(f"OK: verified offline ONNX model {model_name} (dim={dim}) at {args.verify_only}")
            return 0

        target = embedding_models_dir() if args.ensure_local else args.download_to.expanduser()
        result = download_and_verify_embedding_model(
            model_name,
            target,
            verify=bool(args.verify),
        )
        print(
            f"OK: ONNX model {result['model']} ready at {result['target_dir']} "
            f"(source={result['source']}, dim={result['dim']})"
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
