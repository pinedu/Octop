"""Dual-engine (SQLite + PostgreSQL) schema migrator for ZERON 薪莫愁.

Uses an isolated version table (``_ext_zeron_xmc_schema_version``) so upstream
``_schema_version`` (v26) and upstream migrations are never touched.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from octop.infra.db.pool import DatabasePool, _split_sql_statements

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"
VERSION_TABLE = "_ext_zeron_xmc_schema_version"
REQUIRED_TABLES: tuple[str, ...] = (
    "ext_zeron_xmc_branding_settings",
    "ext_zeron_xmc_user_profiles",
    "ext_zeron_xmc_audit_events",
    "ext_zeron_xmc_user_model_grants",
    "ext_zeron_xmc_platform_state",
    "ext_zeron_xmc_user_ui_preferences",
    "ext_zeron_xmc_projects",
    "ext_zeron_xmc_project_bindings",
    "ext_zeron_xmc_thread_projects",
    "ext_zeron_xmc_ontology_entities",
    "ext_zeron_xmc_ontology_links",
    "ext_zeron_xmc_ontology_audits",
    "ext_zeron_xmc_ontology_certifications",
    "ext_zeron_xmc_project_lifecycle",
)

T = TypeVar("T")


def is_missing_table_error(exc: BaseException) -> bool:
    """True when ``exc`` indicates a missing SQLite or PostgreSQL table."""
    if isinstance(exc, sqlite3.OperationalError):
        return "no such table" in str(exc).lower()
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate == "42P01":
        return True
    return type(exc).__name__ == "UndefinedTable"


def discover_migration_files(
    dialect: str,
    migrations_dir: Path = _MIGRATIONS_DIR,
) -> list[tuple[int, Path]]:
    """Discover ordered ``(version, path)`` migration scripts for ``dialect``."""
    is_pg = dialect == "postgresql"
    pairs: list[tuple[int, Path]] = []
    for path in sorted(migrations_dir.iterdir()):
        if not path.is_file():
            continue
        if is_pg:
            if not path.name.endswith(".pg.sql"):
                continue
        else:
            if not path.name.endswith(".sql") or path.name.endswith(".pg.sql"):
                continue
        prefix = path.name.split("_", 1)[0]
        if not prefix.isdigit():
            continue
        pairs.append((int(prefix), path))
    pairs.sort(key=lambda item: item[0])
    return pairs


def _missing_required_tables(conn: Any, dialect: str) -> set[str]:
    if dialect == "postgresql":
        rows = conn.execute(
            "SELECT table_name AS name FROM information_schema.tables "
            "WHERE table_schema = current_schema()"
        ).fetchall()
    else:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    existing = {str(r["name"]) for r in rows}
    return set(REQUIRED_TABLES) - existing


class ExtensionMigrator:
    """Idempotent dual-engine migrator with O(1) hot path and restore self-heal."""

    def __init__(self, migrations_dir: Path = _MIGRATIONS_DIR) -> None:
        self._migrations_dir = migrations_dir
        self._lock = threading.Lock()
        self._ready_pool_ids: set[int] = set()

    def expected_version(self, dialect: str = "sqlite") -> int:
        files = discover_migration_files(dialect, self._migrations_dir)
        return files[-1][0] if files else 0

    def current_version(self, db: DatabasePool) -> int:
        try:
            with db.connect() as conn:
                row = conn.execute(
                    f"SELECT COALESCE(MAX(version), 0) AS v FROM {VERSION_TABLE}"
                ).fetchone()
            return int(row["v"]) if row is not None else 0
        except Exception as exc:
            if is_missing_table_error(exc):
                return 0
            raise

    def ensure_migrated(self, db: DatabasePool, *, force: bool = False) -> int:
        """Ensure extension tables exist on ``db``. O(1) hot path once ready."""
        pool_id = id(db)
        if not force and pool_id in self._ready_pool_ids:
            return self.expected_version(db.dialect)
        with self._lock:
            if not force and pool_id in self._ready_pool_ids:
                return self.expected_version(db.dialect)
            version = self._run_migrations(db, force=force)
            self._ready_pool_ids.add(pool_id)
            return version

    async def aensure_migrated(self, db: DatabasePool, *, force: bool = False) -> int:
        """Async entry point: O(1) return when ready, threadpool offload otherwise."""
        if not force and id(db) in self._ready_pool_ids:
            return self.expected_version(db.dialect)
        return await asyncio.to_thread(self.ensure_migrated, db, force=force)

    def invalidate(self, db: DatabasePool | None = None) -> None:
        """Drop readiness cache so the next call re-verifies and self-heals tables."""
        with self._lock:
            if db is None:
                self._ready_pool_ids.clear()
            else:
                self._ready_pool_ids.discard(id(db))

    def run_with_self_heal(self, db: DatabasePool, fn: Callable[[], T]) -> T:
        """Run a sync DB operation, auto-migrating once on missing-table errors."""
        self.ensure_migrated(db)
        try:
            return fn()
        except Exception as exc:
            if not is_missing_table_error(exc):
                raise
            logger.warning(
                "zeron_xmc: missing extension table detected (%s); triggering self-heal migration",
                exc,
            )
            self.invalidate(db)
            self.ensure_migrated(db, force=True)
            return fn()

    async def arun_with_self_heal(self, db: DatabasePool, fn: Callable[[], T]) -> T:
        """Async wrapper around :meth:`run_with_self_heal` using a worker thread."""
        await self.aensure_migrated(db)
        try:
            return await asyncio.to_thread(fn)
        except Exception as exc:
            if not is_missing_table_error(exc):
                raise
            logger.warning(
                "zeron_xmc: missing extension table detected (%s); triggering async self-heal",
                exc,
            )
            self.invalidate(db)
            await self.aensure_migrated(db, force=True)
            return await asyncio.to_thread(fn)

    def _run_migrations(self, db: DatabasePool, *, force: bool = False) -> int:
        files = discover_migration_files(db.dialect, self._migrations_dir)
        with db.transaction() as conn:
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {VERSION_TABLE} ("
                "version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL)"
            )
            row = conn.execute(
                f"SELECT COALESCE(MAX(version), 0) AS v FROM {VERSION_TABLE}"
            ).fetchone()
            current = int(row["v"]) if row is not None else 0
            if force and _missing_required_tables(conn, db.dialect):
                current = 0

        applied_version = current
        now = int(time.time())
        for version, path in files:
            if version <= current:
                applied_version = max(applied_version, version)
                continue
            sql = path.read_text(encoding="utf-8")
            statements = _split_sql_statements(sql)
            with db.transaction() as conn:
                for stmt in statements:
                    conn.execute(stmt)
                conn.execute(
                    f"INSERT INTO {VERSION_TABLE}(version, applied_at) VALUES (?, ?) "
                    "ON CONFLICT(version) DO NOTHING",
                    (version, now),
                )
            applied_version = version
            logger.info("zeron_xmc: applied extension migration %03d (%s)", version, db.dialect)

        return applied_version
