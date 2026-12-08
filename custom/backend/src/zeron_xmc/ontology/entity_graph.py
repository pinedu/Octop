"""Dual-engine (SQLite + PostgreSQL) Operational Site Entity Graph repository."""

from __future__ import annotations

import json
import secrets
import time
from typing import Any

from octop.infra.db.pool import DatabasePool


class SiteEntityGraphRepo:
    """Bi-temporal entity, semantic link, and SHACL/visa audit repository."""

    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def upsert_entity(
        self,
        *,
        user_id: int,
        project_id: str,
        ontology_cls: str,
        canonical_key: str,
        display_name: str,
        payload: dict[str, Any] | None = None,
        source_uri: str = "",
        fetch_status: str = "success",
        confidence: float = 1.0,
        valid_from: str = "",
        valid_to: str = "",
    ) -> dict[str, Any]:
        now = int(time.time())
        clean_proj = project_id.strip() or "default"
        clean_cls = ontology_cls.strip()
        clean_key = canonical_key.strip()
        if not clean_cls or not clean_key:
            raise ValueError("ontology_cls and canonical_key are required")

        uid = f"ent_{secrets.token_hex(8)}"
        payload_str = json.dumps(payload or {}, ensure_ascii=False)

        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_ontology_entities("
                "entity_uid, user_id, project_id, ontology_cls, canonical_key, display_name, "
                "payload_json, source_uri, fetch_status, confidence, valid_from, valid_to, "
                "observed_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id, project_id, ontology_cls, canonical_key) DO UPDATE SET "
                "display_name = excluded.display_name, "
                "payload_json = excluded.payload_json, "
                "source_uri = excluded.source_uri, "
                "fetch_status = excluded.fetch_status, "
                "confidence = excluded.confidence, "
                "valid_from = excluded.valid_from, "
                "valid_to = excluded.valid_to, "
                "updated_at = excluded.updated_at",
                (
                    uid,
                    int(user_id),
                    clean_proj,
                    clean_cls,
                    clean_key,
                    display_name.strip() or clean_key,
                    payload_str,
                    source_uri.strip(),
                    fetch_status.strip() or "success",
                    float(confidence),
                    valid_from.strip(),
                    valid_to.strip(),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT entity_uid, user_id, project_id, ontology_cls, canonical_key, "
                "display_name, payload_json, source_uri, fetch_status, confidence, "
                "valid_from, valid_to, observed_at, updated_at "
                "FROM ext_zeron_xmc_ontology_entities "
                "WHERE user_id = ? AND project_id = ? AND ontology_cls = ? AND canonical_key = ?",
                (int(user_id), clean_proj, clean_cls, clean_key),
            ).fetchone()
        assert row is not None
        return self._row_to_entity(row)

    def upsert_link(
        self,
        *,
        user_id: int,
        project_id: str,
        predicate: str,
        source_uid: str,
        target_uid: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = int(time.time())
        clean_proj = project_id.strip() or "default"
        link_uid = f"lnk_{secrets.token_hex(8)}"
        meta_str = json.dumps(meta or {}, ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_ontology_links("
                "link_uid, user_id, project_id, predicate, source_uid, target_uid, meta_json, observed_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id, project_id, predicate, source_uid, target_uid) DO UPDATE SET "
                "meta_json = excluded.meta_json, "
                "observed_at = excluded.observed_at",
                (
                    link_uid,
                    int(user_id),
                    clean_proj,
                    predicate.strip(),
                    source_uid.strip(),
                    target_uid.strip(),
                    meta_str,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT link_uid, project_id, predicate, source_uid, target_uid, meta_json, observed_at "
                "FROM ext_zeron_xmc_ontology_links "
                "WHERE user_id = ? AND project_id = ? AND predicate = ? AND source_uid = ? AND target_uid = ?",
                (int(user_id), clean_proj, predicate.strip(), source_uid.strip(), target_uid.strip()),
            ).fetchone()
        assert row is not None
        return {
            "link_uid": str(row["link_uid"]),
            "project_id": str(row["project_id"]),
            "predicate": str(row["predicate"]),
            "source_uid": str(row["source_uid"]),
            "target_uid": str(row["target_uid"]),
            "meta": json.loads(str(row["meta_json"] or "{}")),
            "observed_at": int(row["observed_at"]),
        }

    def query_subgraph(
        self,
        *,
        user_id: int,
        project_id: str,
        ontology_cls: str = "",
        limit: int = 100,
    ) -> dict[str, Any]:
        clean_proj = project_id.strip() or "default"
        clean_cls = ontology_cls.strip()
        cap = max(1, min(500, int(limit)))
        with self._db.connect() as conn:
            if clean_cls:
                ent_rows = conn.execute(
                    "SELECT entity_uid, user_id, project_id, ontology_cls, canonical_key, "
                    "display_name, payload_json, source_uri, fetch_status, confidence, "
                    "valid_from, valid_to, observed_at, updated_at "
                    "FROM ext_zeron_xmc_ontology_entities "
                    "WHERE user_id = ? AND project_id = ? AND ontology_cls = ? "
                    "ORDER BY updated_at DESC LIMIT ?",
                    (int(user_id), clean_proj, clean_cls, cap),
                ).fetchall()
            else:
                ent_rows = conn.execute(
                    "SELECT entity_uid, user_id, project_id, ontology_cls, canonical_key, "
                    "display_name, payload_json, source_uri, fetch_status, confidence, "
                    "valid_from, valid_to, observed_at, updated_at "
                    "FROM ext_zeron_xmc_ontology_entities "
                    "WHERE user_id = ? AND project_id = ? "
                    "ORDER BY updated_at DESC LIMIT ?",
                    (int(user_id), clean_proj, cap),
                ).fetchall()

            link_rows = conn.execute(
                "SELECT link_uid, project_id, predicate, source_uid, target_uid, meta_json, observed_at "
                "FROM ext_zeron_xmc_ontology_links "
                "WHERE user_id = ? AND project_id = ? "
                "ORDER BY observed_at DESC LIMIT ?",
                (int(user_id), clean_proj, cap * 2),
            ).fetchall()

        entities = [self._row_to_entity(r) for r in ent_rows]
        uid_set = {e["entity_uid"] for e in entities}
        links = [
            {
                "link_uid": str(r["link_uid"]),
                "predicate": str(r["predicate"]),
                "source_uid": str(r["source_uid"]),
                "target_uid": str(r["target_uid"]),
                "meta": json.loads(str(r["meta_json"] or "{}")),
                "observed_at": int(r["observed_at"]),
            }
            for r in link_rows
            if not clean_cls or str(r["source_uid"]) in uid_set or str(r["target_uid"]) in uid_set
        ]
        return {
            "project_id": clean_proj,
            "entity_count": len(entities),
            "link_count": len(links),
            "entities": entities,
            "links": links,
        }

    def record_audit(
        self,
        *,
        user_id: int,
        project_id: str,
        audit_kind: str,
        conforms: bool,
        violation_count: int,
        warning_count: int,
        report: dict[str, Any],
    ) -> str:
        now = int(time.time())
        audit_id = f"aud_{secrets.token_hex(8)}"
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_ontology_audits("
                "audit_id, user_id, project_id, audit_kind, conforms, "
                "violation_count, warning_count, report_json, created_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    audit_id,
                    int(user_id),
                    project_id.strip() or "default",
                    audit_kind.strip(),
                    1 if conforms else 0,
                    int(violation_count),
                    int(warning_count),
                    json.dumps(report, ensure_ascii=False),
                    now,
                ),
            )
        return audit_id

    def list_recent_audits(
        self,
        *,
        user_id: int,
        project_id: str = "",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        cap = max(1, min(100, int(limit)))
        clean_proj = project_id.strip()
        with self._db.connect() as conn:
            if clean_proj:
                rows = conn.execute(
                    "SELECT audit_id, project_id, audit_kind, conforms, violation_count, "
                    "warning_count, report_json, created_at "
                    "FROM ext_zeron_xmc_ontology_audits "
                    "WHERE user_id = ? AND project_id = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (int(user_id), clean_proj, cap),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT audit_id, project_id, audit_kind, conforms, violation_count, "
                    "warning_count, report_json, created_at "
                    "FROM ext_zeron_xmc_ontology_audits "
                    "WHERE user_id = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (int(user_id), cap),
                ).fetchall()
        return [
            {
                "audit_id": str(r["audit_id"]),
                "project_id": str(r["project_id"]),
                "audit_kind": str(r["audit_kind"]),
                "conforms": bool(r["conforms"]),
                "violation_count": int(r["violation_count"]),
                "warning_count": int(r["warning_count"]),
                "report": json.loads(str(r["report_json"] or "{}")),
                "created_at": int(r["created_at"]),
            }
            for r in rows
        ]

    def upsert_certification(
        self,
        *,
        cert_kind: str,
        target_key: str,
        status: str = "certified",
        payload: dict[str, Any] | None = None,
        certified_by: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        now = int(time.time())
        clean_kind = cert_kind.strip()
        clean_key = target_key.strip()
        if not clean_kind or not clean_key:
            raise ValueError("cert_kind and target_key are required")
        cert_id = f"cert_{secrets.token_hex(8)}"
        payload_str = json.dumps(payload or {}, ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_ontology_certifications("
                "cert_id, cert_kind, target_key, status, payload_json, certified_by, notes, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(cert_kind, target_key) DO UPDATE SET "
                "status = excluded.status, "
                "payload_json = excluded.payload_json, "
                "certified_by = excluded.certified_by, "
                "notes = excluded.notes, "
                "updated_at = excluded.updated_at",
                (
                    cert_id,
                    clean_kind,
                    clean_key,
                    status.strip() or "certified",
                    payload_str,
                    certified_by.strip(),
                    notes.strip(),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT cert_id, cert_kind, target_key, status, payload_json, certified_by, "
                "notes, created_at, updated_at "
                "FROM ext_zeron_xmc_ontology_certifications "
                "WHERE cert_kind = ? AND target_key = ?",
                (clean_kind, clean_key),
            ).fetchone()
        assert row is not None
        return self._row_to_cert(row)

    def list_certifications(
        self,
        *,
        cert_kind: str = "",
        status: str = "",
    ) -> list[dict[str, Any]]:
        clean_kind = cert_kind.strip()
        clean_status = status.strip()
        clauses: list[str] = []
        params: list[Any] = []
        if clean_kind:
            clauses.append("cert_kind = ?")
            params.append(clean_kind)
        if clean_status:
            clauses.append("status = ?")
            params.append(clean_status)
        where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT cert_id, cert_kind, target_key, status, payload_json, certified_by, "
                f"notes, created_at, updated_at FROM ext_zeron_xmc_ontology_certifications {where}"
                "ORDER BY updated_at DESC",
                tuple(params),
            ).fetchall()
        return [self._row_to_cert(r) for r in rows]

    def upsert_project_lifecycle(
        self,
        *,
        project_id: str,
        user_id: int,
        lifecycle_stage: str,
        perspective: str = "owner",
    ) -> dict[str, Any]:
        now = int(time.time())
        clean_pid = project_id.strip()
        clean_stage = lifecycle_stage.strip() or "structure"
        clean_persp = perspective.strip() or "owner"
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO ext_zeron_xmc_project_lifecycle("
                "project_id, user_id, lifecycle_stage, perspective, updated_at"
                ") VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id) DO UPDATE SET "
                "user_id = excluded.user_id, "
                "lifecycle_stage = excluded.lifecycle_stage, "
                "perspective = excluded.perspective, "
                "updated_at = excluded.updated_at",
                (clean_pid, int(user_id), clean_stage, clean_persp, now),
            )
        return {
            "project_id": clean_pid,
            "user_id": int(user_id),
            "lifecycle_stage": clean_stage,
            "perspective": clean_persp,
            "updated_at": now,
        }

    def get_project_lifecycle(self, project_id: str, *, user_id: int) -> dict[str, Any] | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT project_id, user_id, lifecycle_stage, perspective, updated_at "
                "FROM ext_zeron_xmc_project_lifecycle "
                "WHERE project_id = ? AND user_id = ?",
                (project_id.strip(), int(user_id)),
            ).fetchone()
        if row is None:
            return None
        return {
            "project_id": str(row["project_id"]),
            "user_id": int(row["user_id"]),
            "lifecycle_stage": str(row["lifecycle_stage"]),
            "perspective": str(row["perspective"]),
            "updated_at": int(row["updated_at"]),
        }

    def list_project_lifecycles(self, user_id: int) -> dict[str, dict[str, Any]]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT project_id, user_id, lifecycle_stage, perspective, updated_at "
                "FROM ext_zeron_xmc_project_lifecycle WHERE user_id = ?",
                (int(user_id),),
            ).fetchall()
        return {
            str(r["project_id"]): {
                "project_id": str(r["project_id"]),
                "user_id": int(r["user_id"]),
                "lifecycle_stage": str(r["lifecycle_stage"]),
                "perspective": str(r["perspective"]),
                "updated_at": int(r["updated_at"]),
            }
            for r in rows
        }

    def list_active_entity_scopes(self, *, limit: int = 200) -> list[tuple[int, str]]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT user_id, project_id FROM ext_zeron_xmc_ontology_entities "
                "ORDER BY user_id ASC, project_id ASC LIMIT ?",
                (max(1, min(1000, int(limit))),),
            ).fetchall()
        return [(int(r["user_id"]), str(r["project_id"])) for r in rows]

    @staticmethod
    def _row_to_cert(row: Any) -> dict[str, Any]:
        return {
            "cert_id": str(row["cert_id"]),
            "cert_kind": str(row["cert_kind"]),
            "target_key": str(row["target_key"]),
            "status": str(row["status"]),
            "payload": json.loads(str(row["payload_json"] or "{}")),
            "certified_by": str(row["certified_by"] or ""),
            "notes": str(row["notes"] or ""),
            "created_at": int(row["created_at"]),
            "updated_at": int(row["updated_at"]),
        }

    @staticmethod
    def _row_to_entity(row: Any) -> dict[str, Any]:
        return {
            "entity_uid": str(row["entity_uid"]),
            "project_id": str(row["project_id"]),
            "ontology_cls": str(row["ontology_cls"]),
            "canonical_key": str(row["canonical_key"]),
            "display_name": str(row["display_name"]),
            "payload": json.loads(str(row["payload_json"] or "{}")),
            "source_uri": str(row["source_uri"] or ""),
            "fetch_status": str(row["fetch_status"] or "success"),
            "confidence": float(row["confidence"]),
            "valid_from": str(row["valid_from"] or ""),
            "valid_to": str(row["valid_to"] or ""),
            "observed_at": int(row["observed_at"]),
            "updated_at": int(row["updated_at"]),
        }
