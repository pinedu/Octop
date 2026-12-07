"""Companion-table repositories for the ZERON 薪莫愁 extension."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from octop.infra.db.pool import DatabasePool

from zeron_xmc.ui_preferences import is_allowed_ui_pref_key, merge_ui_preferences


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


@dataclass(frozen=True)
class UserModelGrantRecord:
    """Direct per-user model assignment persisted in ``ext_zeron_xmc_user_model_grants``."""

    user_id: int
    model_ref: str
    granted_by: int | None
    created_at: int


@dataclass(frozen=True)
class UserUiPreferencesRecord:
    """Per-user cross-device UI preference roaming record."""

    user_id: int
    items: dict[str, str]
    updated_at: int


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


class UserModelGrantRepo:
    """SQL repository for ``ext_zeron_xmc_user_model_grants``."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def list_all(self) -> list[UserModelGrantRecord]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT user_id, model_ref, granted_by, created_at "
                "FROM ext_zeron_xmc_user_model_grants "
                "ORDER BY user_id ASC, model_ref ASC"
            ).fetchall()
        return [
            UserModelGrantRecord(
                user_id=int(row["user_id"]),
                model_ref=str(row["model_ref"]),
                granted_by=int(row["granted_by"]) if row["granted_by"] is not None else None,
                created_at=int(row["created_at"]),
            )
            for row in rows
        ]

    def list_model_refs_for_user(self, user_id: int) -> list[str]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT model_ref FROM ext_zeron_xmc_user_model_grants "
                "WHERE user_id = ? ORDER BY model_ref ASC",
                (int(user_id),),
            ).fetchall()
        return [str(row["model_ref"]) for row in rows]

    def has_grant(self, user_id: int, model_ref: str) -> bool:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM ext_zeron_xmc_user_model_grants "
                "WHERE user_id = ? AND model_ref = ? LIMIT 1",
                (int(user_id), model_ref),
            ).fetchone()
        return row is not None

    def grants_by_user(self) -> dict[int, set[str]]:
        grouped: dict[int, set[str]] = {}
        for rec in self.list_all():
            grouped.setdefault(rec.user_id, set()).add(rec.model_ref)
        return grouped

    def replace_for_user(
        self,
        user_id: int,
        model_refs: Sequence[str],
        *,
        granted_by: int | None,
    ) -> list[str]:
        cleaned = sorted({ref.strip() for ref in model_refs if ref and ref.strip()})
        now = int(time.time())
        uid = int(user_id)
        actor = int(granted_by) if granted_by is not None else None
        with self._db.transaction() as conn:
            conn.execute(
                "DELETE FROM ext_zeron_xmc_user_model_grants WHERE user_id = ?",
                (uid,),
            )
            for ref in cleaned:
                conn.execute(
                    "INSERT INTO ext_zeron_xmc_user_model_grants("
                    "user_id, model_ref, granted_by, created_at"
                    ") VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, model_ref) DO NOTHING",
                    (uid, ref, actor, now),
                )
        return cleaned

    def grant_for_users(
        self,
        user_ids: Sequence[int],
        model_refs: Sequence[str],
        *,
        granted_by: int | None,
    ) -> None:
        cleaned_users = sorted({int(uid) for uid in user_ids})
        cleaned_refs = sorted({ref.strip() for ref in model_refs if ref and ref.strip()})
        if not cleaned_users or not cleaned_refs:
            return
        now = int(time.time())
        actor = int(granted_by) if granted_by is not None else None
        with self._db.transaction() as conn:
            for uid in cleaned_users:
                for ref in cleaned_refs:
                    conn.execute(
                        "INSERT INTO ext_zeron_xmc_user_model_grants("
                        "user_id, model_ref, granted_by, created_at"
                        ") VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(user_id, model_ref) DO NOTHING",
                        (uid, ref, actor, now),
                    )

    def revoke_for_users(
        self,
        user_ids: Sequence[int],
        model_refs: Sequence[str],
    ) -> None:
        cleaned_users = sorted({int(uid) for uid in user_ids})
        cleaned_refs = sorted({ref.strip() for ref in model_refs if ref and ref.strip()})
        if not cleaned_users or not cleaned_refs:
            return
        with self._db.transaction() as conn:
            for uid in cleaned_users:
                for ref in cleaned_refs:
                    conn.execute(
                        "DELETE FROM ext_zeron_xmc_user_model_grants "
                        "WHERE user_id = ? AND model_ref = ?",
                        (uid, ref),
                    )

    def delete_for_provider_prefix(self, provider_name: str) -> int:
        prefix = f"{provider_name}/%"
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ext_zeron_xmc_user_model_grants WHERE model_ref LIKE ?",
                (prefix,),
            )
            return int(cur.rowcount or 0)


class PlatformStateRepo:
    """Simple key-value store for one-time extension bootstrap flags."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, key: str) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT state_value FROM ext_zeron_xmc_platform_state WHERE state_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return str(row["state_value"])

    def set(self, key: str, value: str) -> None:
        now = int(time.time())
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_platform_state(state_key, state_value, updated_at) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(state_key) DO UPDATE SET "
                "state_value = excluded.state_value, "
                "updated_at = excluded.updated_at",
                (key, value, now),
            )


def _decode_ui_prefs_json(raw: Any) -> dict[str, str]:
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in parsed.items()
        if is_allowed_ui_pref_key(str(k)) and isinstance(v, str)
    }


class UserUiPreferencesRepo:
    """SQL repository for ``ext_zeron_xmc_user_ui_preferences``."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, user_id: int) -> UserUiPreferencesRecord | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT user_id, prefs_json, updated_at "
                "FROM ext_zeron_xmc_user_ui_preferences WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
        if row is None:
            return None
        return UserUiPreferencesRecord(
            user_id=int(row["user_id"]),
            items=_decode_ui_prefs_json(row["prefs_json"]),
            updated_at=int(row["updated_at"]),
        )

    def patch(
        self,
        user_id: int,
        updates: Mapping[str, str | None],
    ) -> tuple[UserUiPreferencesRecord, list[str]]:
        uid = int(user_id)
        now = int(time.time())
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT prefs_json FROM ext_zeron_xmc_user_ui_preferences WHERE user_id = ?",
                (uid,),
            ).fetchone()
            existing = _decode_ui_prefs_json(row["prefs_json"]) if row is not None else {}
            merged, ignored = merge_ui_preferences(existing, updates)
            encoded = json.dumps(merged, ensure_ascii=False, separators=(",", ":"))
            conn.execute(
                "INSERT INTO ext_zeron_xmc_user_ui_preferences(user_id, prefs_json, updated_at) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "prefs_json = excluded.prefs_json, "
                "updated_at = excluded.updated_at",
                (uid, encoded, now),
            )
        return (
            UserUiPreferencesRecord(user_id=uid, items=merged, updated_at=now),
            ignored,
        )
