"""Repository for project workspaces, per-device bindings, and thread assignments."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Literal

from octop.infra.db.pool import DatabasePool

ExecutionMode = Literal["local", "cloud"]


def normalize_local_path(raw: str) -> str:
    """Normalize a local folder path for deduplication across separator styles."""
    text = (raw or "").strip()
    if not text:
        return ""
    # Preserve Windows drive roots like "C:\" and POSIX "/" while stripping trailing slashes.
    if text in ("/", "\\"):
        return "/"
    unified = text.replace("\\", "/")
    if len(unified) >= 2 and unified[0].isalpha() and unified[1] == ":":
        drive = unified[:2].upper()
        rest = unified[2:].rstrip("/")
        return f"{drive}/" if not rest else f"{drive}{rest}"
    return unified.rstrip("/") or "/"


def _path_compare_key(raw: str, platform: str = "") -> str:
    norm = normalize_local_path(raw)
    if platform.lower() in {"win32", "windows"} or (
        len(norm) >= 2 and norm[0].isalpha() and norm[1] == ":"
    ):
        return norm.lower()
    return norm


@dataclass(frozen=True)
class ProjectBindingRecord:
    """Device-scoped local path binding for a project workspace."""

    project_id: str
    device_id: str
    hostname: str
    platform: str
    local_path: str
    last_seen_at: int
    updated_at: int


@dataclass(frozen=True)
class ProjectRecord:
    """User-owned project workspace."""

    project_id: str
    user_id: int
    name: str
    default_agent_id: str | None
    allow_execute: bool
    sort_order: int
    created_at: int
    updated_at: int
    bindings: tuple[ProjectBindingRecord, ...] = ()


@dataclass(frozen=True)
class ThreadProjectRecord:
    """Assignment of a conversation thread to a project workspace."""

    thread_id: str
    project_id: str
    user_id: int
    agent_id: str
    execution_mode: ExecutionMode
    assigned_at: int
    updated_at: int


class ProjectWorkspaceRepo:
    """SQLite/PostgreSQL repository for ``ext_zeron_xmc_projects*`` tables."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def list_projects_for_user(self, user_id: int) -> list[ProjectRecord]:
        with self._db.connect() as conn:
            proj_rows = conn.execute(
                "SELECT project_id, user_id, name, default_agent_id, allow_execute, "
                "sort_order, created_at, updated_at "
                "FROM ext_zeron_xmc_projects "
                "WHERE user_id = ? "
                "ORDER BY sort_order ASC, updated_at DESC, project_id DESC",
                (int(user_id),),
            ).fetchall()
            if not proj_rows:
                return []
            binding_rows = conn.execute(
                "SELECT b.project_id, b.device_id, b.hostname, b.platform, b.local_path, "
                "b.last_seen_at, b.updated_at "
                "FROM ext_zeron_xmc_project_bindings b "
                "JOIN ext_zeron_xmc_projects p ON p.project_id = b.project_id "
                "WHERE p.user_id = ? "
                "ORDER BY b.updated_at DESC",
                (int(user_id),),
            ).fetchall()

        by_project: dict[str, list[ProjectBindingRecord]] = {}
        for row in binding_rows:
            pid = str(row["project_id"])
            by_project.setdefault(pid, []).append(
                ProjectBindingRecord(
                    project_id=pid,
                    device_id=str(row["device_id"]),
                    hostname=str(row["hostname"] or ""),
                    platform=str(row["platform"] or ""),
                    local_path=str(row["local_path"]),
                    last_seen_at=int(row["last_seen_at"]),
                    updated_at=int(row["updated_at"]),
                )
            )

        return [
            ProjectRecord(
                project_id=str(row["project_id"]),
                user_id=int(row["user_id"]),
                name=str(row["name"]),
                default_agent_id=(
                    str(row["default_agent_id"]).strip() or None
                    if row["default_agent_id"] is not None
                    else None
                ),
                allow_execute=bool(row["allow_execute"]),
                sort_order=int(row["sort_order"]),
                created_at=int(row["created_at"]),
                updated_at=int(row["updated_at"]),
                bindings=tuple(by_project.get(str(row["project_id"]), ())),
            )
            for row in proj_rows
        ]

    def get_project(self, project_id: str, *, user_id: int | None = None) -> ProjectRecord | None:
        with self._db.connect() as conn:
            if user_id is None:
                row = conn.execute(
                    "SELECT project_id, user_id, name, default_agent_id, allow_execute, "
                    "sort_order, created_at, updated_at "
                    "FROM ext_zeron_xmc_projects WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT project_id, user_id, name, default_agent_id, allow_execute, "
                    "sort_order, created_at, updated_at "
                    "FROM ext_zeron_xmc_projects WHERE project_id = ? AND user_id = ?",
                    (project_id, int(user_id)),
                ).fetchone()
            if row is None:
                return None
            binding_rows = conn.execute(
                "SELECT project_id, device_id, hostname, platform, local_path, "
                "last_seen_at, updated_at "
                "FROM ext_zeron_xmc_project_bindings "
                "WHERE project_id = ? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()

        bindings = tuple(
            ProjectBindingRecord(
                project_id=str(b["project_id"]),
                device_id=str(b["device_id"]),
                hostname=str(b["hostname"] or ""),
                platform=str(b["platform"] or ""),
                local_path=str(b["local_path"]),
                last_seen_at=int(b["last_seen_at"]),
                updated_at=int(b["updated_at"]),
            )
            for b in binding_rows
        )
        return ProjectRecord(
            project_id=str(row["project_id"]),
            user_id=int(row["user_id"]),
            name=str(row["name"]),
            default_agent_id=(
                str(row["default_agent_id"]).strip() or None
                if row["default_agent_id"] is not None
                else None
            ),
            allow_execute=bool(row["allow_execute"]),
            sort_order=int(row["sort_order"]),
            created_at=int(row["created_at"]),
            updated_at=int(row["updated_at"]),
            bindings=bindings,
        )

    def find_project_by_device_path(
        self,
        *,
        user_id: int,
        device_id: str,
        local_path: str,
        platform: str = "",
    ) -> ProjectRecord | None:
        target_key = _path_compare_key(local_path, platform)
        if not target_key or not device_id.strip():
            return None
        for project in self.list_projects_for_user(user_id):
            for binding in project.bindings:
                if binding.device_id != device_id:
                    continue
                if _path_compare_key(binding.local_path, binding.platform or platform) == target_key:
                    return project
        return None

    def create_project(
        self,
        *,
        user_id: int,
        name: str,
        default_agent_id: str | None = None,
        allow_execute: bool = True,
        device_id: str | None = None,
        local_path: str | None = None,
        hostname: str = "",
        platform: str = "",
    ) -> ProjectRecord:
        now = int(time.time())
        project_id = f"prj_{secrets.token_hex(8)}"
        clean_name = name.strip() or "未命名项目"
        clean_agent = (default_agent_id or "").strip() or None
        clean_device = (device_id or "").strip()
        clean_path = (local_path or "").strip()

        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_projects("
                "project_id, user_id, name, default_agent_id, allow_execute, "
                "sort_order, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    project_id,
                    int(user_id),
                    clean_name,
                    clean_agent,
                    1 if allow_execute else 0,
                    now,
                    now,
                ),
            )
            if clean_device and clean_path:
                conn.execute(
                    "INSERT INTO ext_zeron_xmc_project_bindings("
                    "project_id, device_id, hostname, platform, local_path, last_seen_at, updated_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        project_id,
                        clean_device,
                        hostname.strip(),
                        platform.strip(),
                        clean_path,
                        now,
                        now,
                    ),
                )

        created = self.get_project(project_id, user_id=user_id)
        assert created is not None
        return created

    def update_project(
        self,
        project_id: str,
        *,
        user_id: int,
        name: str | None = None,
        default_agent_id: str | None | object = ...,
        allow_execute: bool | None = None,
    ) -> ProjectRecord | None:
        existing = self.get_project(project_id, user_id=user_id)
        if existing is None:
            return None

        next_name = existing.name if name is None else (name.strip() or existing.name)
        next_agent = (
            existing.default_agent_id
            if default_agent_id is ...
            else (
                str(default_agent_id).strip() or None
                if isinstance(default_agent_id, str)
                else None
            )
        )
        next_exec = existing.allow_execute if allow_execute is None else bool(allow_execute)
        now = int(time.time())

        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE ext_zeron_xmc_projects "
                "SET name = ?, default_agent_id = ?, allow_execute = ?, updated_at = ? "
                "WHERE project_id = ? AND user_id = ?",
                (
                    next_name,
                    next_agent,
                    1 if next_exec else 0,
                    now,
                    project_id,
                    int(user_id),
                ),
            )
        return self.get_project(project_id, user_id=user_id)

    def delete_project(self, project_id: str, *, user_id: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ext_zeron_xmc_projects WHERE project_id = ? AND user_id = ?",
                (project_id, int(user_id)),
            )
            deleted = (cur.rowcount or 0) > 0
            if deleted:
                # Defensive cleanup in case SQLite foreign_keys pragma is off in a test pool.
                conn.execute(
                    "DELETE FROM ext_zeron_xmc_project_bindings WHERE project_id = ?",
                    (project_id,),
                )
                conn.execute(
                    "DELETE FROM ext_zeron_xmc_thread_projects WHERE project_id = ?",
                    (project_id,),
                )
        return deleted

    def upsert_binding(
        self,
        *,
        project_id: str,
        user_id: int,
        device_id: str,
        local_path: str,
        hostname: str = "",
        platform: str = "",
    ) -> ProjectRecord | None:
        existing = self.get_project(project_id, user_id=user_id)
        if existing is None:
            return None
        now = int(time.time())
        clean_device = device_id.strip()
        clean_path = local_path.strip()
        if not clean_device or not clean_path:
            raise ValueError("device_id and local_path are required")
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_project_bindings("
                "project_id, device_id, hostname, platform, local_path, last_seen_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id, device_id) DO UPDATE SET "
                "hostname = excluded.hostname, "
                "platform = excluded.platform, "
                "local_path = excluded.local_path, "
                "last_seen_at = excluded.last_seen_at, "
                "updated_at = excluded.updated_at",
                (
                    project_id,
                    clean_device,
                    hostname.strip(),
                    platform.strip(),
                    clean_path,
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE ext_zeron_xmc_projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id),
            )
        return self.get_project(project_id, user_id=user_id)

    def assign_thread(
        self,
        *,
        thread_id: str,
        project_id: str,
        user_id: int,
        agent_id: str,
        execution_mode: ExecutionMode = "local",
    ) -> ThreadProjectRecord:
        now = int(time.time())
        mode: ExecutionMode = "cloud" if execution_mode == "cloud" else "local"
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_thread_projects("
                "thread_id, project_id, user_id, agent_id, execution_mode, assigned_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(thread_id) DO UPDATE SET "
                "project_id = excluded.project_id, "
                "user_id = excluded.user_id, "
                "agent_id = excluded.agent_id, "
                "execution_mode = excluded.execution_mode, "
                "updated_at = excluded.updated_at",
                (
                    thread_id.strip(),
                    project_id.strip(),
                    int(user_id),
                    agent_id.strip(),
                    mode,
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE ext_zeron_xmc_projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id.strip()),
            )
        record = self.get_thread_assignment(thread_id.strip())
        assert record is not None
        return record

    def unassign_thread(self, thread_id: str, *, user_id: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ext_zeron_xmc_thread_projects WHERE thread_id = ? AND user_id = ?",
                (thread_id.strip(), int(user_id)),
            )
            return (cur.rowcount or 0) > 0

    def set_thread_execution_mode(
        self,
        thread_id: str,
        *,
        user_id: int,
        execution_mode: ExecutionMode,
    ) -> ThreadProjectRecord | None:
        now = int(time.time())
        mode: ExecutionMode = "cloud" if execution_mode == "cloud" else "local"
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE ext_zeron_xmc_thread_projects "
                "SET execution_mode = ?, updated_at = ? "
                "WHERE thread_id = ? AND user_id = ?",
                (mode, now, thread_id.strip(), int(user_id)),
            )
            if (cur.rowcount or 0) == 0:
                return None
        return self.get_thread_assignment(thread_id.strip())

    def get_thread_assignment(self, thread_id: str) -> ThreadProjectRecord | None:
        tid = (thread_id or "").strip()
        if not tid:
            return None
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT thread_id, project_id, user_id, agent_id, execution_mode, "
                "assigned_at, updated_at "
                "FROM ext_zeron_xmc_thread_projects WHERE thread_id = ?",
                (tid,),
            ).fetchone()
        if row is None:
            return None
        raw_mode = str(row["execution_mode"] or "local")
        mode: ExecutionMode = "cloud" if raw_mode == "cloud" else "local"
        return ThreadProjectRecord(
            thread_id=str(row["thread_id"]),
            project_id=str(row["project_id"]),
            user_id=int(row["user_id"]),
            agent_id=str(row["agent_id"]),
            execution_mode=mode,
            assigned_at=int(row["assigned_at"]),
            updated_at=int(row["updated_at"]),
        )

    def list_thread_assignments_for_user(self, user_id: int) -> list[ThreadProjectRecord]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT thread_id, project_id, user_id, agent_id, execution_mode, "
                "assigned_at, updated_at "
                "FROM ext_zeron_xmc_thread_projects WHERE user_id = ? "
                "ORDER BY updated_at DESC",
                (int(user_id),),
            ).fetchall()
        out: list[ThreadProjectRecord] = []
        for row in rows:
            raw_mode = str(row["execution_mode"] or "local")
            mode: ExecutionMode = "cloud" if raw_mode == "cloud" else "local"
            out.append(
                ThreadProjectRecord(
                    thread_id=str(row["thread_id"]),
                    project_id=str(row["project_id"]),
                    user_id=int(row["user_id"]),
                    agent_id=str(row["agent_id"]),
                    execution_mode=mode,
                    assigned_at=int(row["assigned_at"]),
                    updated_at=int(row["updated_at"]),
                )
            )
        return out
