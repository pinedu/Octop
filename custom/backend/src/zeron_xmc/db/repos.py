"""Companion-table repositories for the ZERON 薪莫愁 extension."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from octop.infra.db.pool import DatabasePool


@dataclass(frozen=True)
class BrandingSettingsRecord:
    """Singleton runtime brand overrides persisted in the control-plane DB."""

    product_name: str | None
    short_name: str | None
    primary_color: str | None
    updated_by: str | None
    updated_at: int


@dataclass(frozen=True)
class UserProfileExtraRecord:
    """1:1 companion profile metadata linked to ``users(id)``."""

    user_id: int
    employee_no: str
    department: str
    job_title: str
    cost_center: str
    notes: str
    updated_at: int


@dataclass(frozen=True)
class AuditEventRecord:
    """Extension-scoped audit trail entry."""

    id: int
    actor_user_id: int | None
    actor_username: str
    event_type: str
    target: str
    payload: dict[str, Any]
    created_at: int


class BrandingSettingsRepo:
    """SQL repository for ``ext_zeron_xmc_branding_settings``."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self) -> BrandingSettingsRecord | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT product_name, short_name, primary_color, updated_by, updated_at "
                "FROM ext_zeron_xmc_branding_settings WHERE id = 1"
            ).fetchone()
        if row is None:
            return None
        return BrandingSettingsRecord(
            product_name=row["product_name"],
            short_name=row["short_name"],
            primary_color=row["primary_color"],
            updated_by=row["updated_by"],
            updated_at=int(row["updated_at"]),
        )

    def upsert(
        self,
        *,
        product_name: str | None,
        short_name: str | None,
        primary_color: str | None,
        updated_by: str | None,
    ) -> BrandingSettingsRecord:
        now = int(time.time())
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_branding_settings("
                "id, product_name, short_name, primary_color, updated_by, updated_at"
                ") VALUES (1, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "product_name = excluded.product_name, "
                "short_name = excluded.short_name, "
                "primary_color = excluded.primary_color, "
                "updated_by = excluded.updated_by, "
                "updated_at = excluded.updated_at",
                (product_name, short_name, primary_color, updated_by, now),
            )
        return BrandingSettingsRecord(
            product_name=product_name,
            short_name=short_name,
            primary_color=primary_color,
            updated_by=updated_by,
            updated_at=now,
        )


class UserProfileExtraRepo:
    """SQL repository for ``ext_zeron_xmc_user_profiles``."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, user_id: int) -> UserProfileExtraRecord | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT user_id, employee_no, department, job_title, cost_center, notes, updated_at "
                "FROM ext_zeron_xmc_user_profiles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return UserProfileExtraRecord(
            user_id=int(row["user_id"]),
            employee_no=str(row["employee_no"] or ""),
            department=str(row["department"] or ""),
            job_title=str(row["job_title"] or ""),
            cost_center=str(row["cost_center"] or ""),
            notes=str(row["notes"] or ""),
            updated_at=int(row["updated_at"]),
        )

    def upsert(
        self,
        *,
        user_id: int,
        employee_no: str,
        department: str,
        job_title: str,
        cost_center: str,
        notes: str,
    ) -> UserProfileExtraRecord:
        now = int(time.time())
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_user_profiles("
                "user_id, employee_no, department, job_title, cost_center, notes, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "employee_no = excluded.employee_no, "
                "department = excluded.department, "
                "job_title = excluded.job_title, "
                "cost_center = excluded.cost_center, "
                "notes = excluded.notes, "
                "updated_at = excluded.updated_at",
                (user_id, employee_no, department, job_title, cost_center, notes, now),
            )
        return UserProfileExtraRecord(
            user_id=user_id,
            employee_no=employee_no,
            department=department,
            job_title=job_title,
            cost_center=cost_center,
            notes=notes,
            updated_at=now,
        )


class AuditEventRepo:
    """SQL repository for ``ext_zeron_xmc_audit_events``."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def record(
        self,
        *,
        actor_user_id: int | None,
        actor_username: str,
        event_type: str,
        target: str = "",
        payload: dict[str, Any] | None = None,
    ) -> None:
        now = int(time.time())
        encoded = json.dumps(payload or {}, ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_audit_events("
                "actor_user_id, actor_username, event_type, target, payload_json, created_at"
                ") VALUES (?, ?, ?, ?, ?, ?)",
                (actor_user_id, actor_username, event_type, target, encoded, now),
            )

    def list_recent(self, *, limit: int = 50) -> list[AuditEventRecord]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT id, actor_user_id, actor_username, event_type, target, payload_json, created_at "
                "FROM ext_zeron_xmc_audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out: list[AuditEventRecord] = []
        for row in rows:
            raw_payload = row["payload_json"]
            try:
                parsed = json.loads(raw_payload) if isinstance(raw_payload, str) else {}
            except ValueError:
                parsed = {}
            out.append(
                AuditEventRecord(
                    id=int(row["id"]),
                    actor_user_id=(
                        int(row["actor_user_id"]) if row["actor_user_id"] is not None else None
                    ),
                    actor_username=str(row["actor_username"] or ""),
                    event_type=str(row["event_type"]),
                    target=str(row["target"] or ""),
                    payload=parsed if isinstance(parsed, dict) else {},
                    created_at=int(row["created_at"]),
                )
            )
        return out
