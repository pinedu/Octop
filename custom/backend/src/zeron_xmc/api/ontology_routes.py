"""Site Ontology REST, OntoStudio Governance, Cross-Domain Kinetics & Standard MCP JSON-RPC 2.0 endpoints."""

from __future__ import annotations

import asyncio
import json
import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from octop.api.deps import current_user, get_server
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.server import OctopServer
from octop.infra.users.identity import User
from pydantic import BaseModel, Field

from zeron_xmc.aec_experts_catalog import (
    AEC_DOMAINS,
    AEC_EXPERT_CATALOG,
    AEC_PERSPECTIVES,
    AEC_STAGES,
)
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo
from zeron_xmc.jobs.site_proactive_audit import execute_proactive_site_scan_sync
from zeron_xmc.ontology import (
    SiteEntityGraphRepo,
    analyze_schedule_workforce_coupling,
    audit_special_cert_and_briefing,
    audit_visa_claims_against_attendance,
    bootstrap_schema_to_ontology,
    ingest_tabular_file_to_ontology,
    load_competency_questions_doc,
    load_ontology_doc,
    load_shacl_shapes_doc,
    load_trade_dictionary_doc,
    resolve_concepts,
    run_ontoflow_quality_gate,
    set_runtime_trade_overrides,
    simulate_site_event_impact,
    validate_site_payload_shacl,
)
from zeron_xmc.projects_repo import ProjectWorkspaceRepo

MCP_SESSION_HEADER = "mcp-session-id"


class AutoOntologyBootstrapBody(BaseModel):
    """Input schema metadata for AutoOntology class & property inference."""

    source_name: str = Field(..., min_length=1, max_length=256)
    columns: list[str] = Field(default_factory=list)
    sample_rows: list[dict[str, Any]] = Field(default_factory=list)
    endpoint_paths: list[str] = Field(default_factory=list)


class ShaclValidateBody(BaseModel):
    """Site data batch to validate against W3C SHACL closed-world shapes."""

    project_id: str = Field(default="default", max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    authorized_project_ids: list[str] | None = None
    persist_audit: bool = True


class EntityUpsertBody(BaseModel):
    """Single bi-temporal construction site entity upsert payload."""

    project_id: str = Field(default="default", max_length=128)
    ontology_cls: str = Field(..., min_length=1, max_length=128)
    canonical_key: str = Field(..., min_length=1, max_length=256)
    display_name: str = Field(default="", max_length=256)
    payload: dict[str, Any] = Field(default_factory=dict)
    source_uri: str = Field(default="", max_length=512)
    fetch_status: str = Field(default="success", max_length=32)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    valid_from: str = Field(default="", max_length=32)
    valid_to: str = Field(default="", max_length=32)


class LinkUpsertBody(BaseModel):
    """Typed semantic relationship link between two project entities."""

    project_id: str = Field(default="default", max_length=128)
    predicate: str = Field(..., min_length=1, max_length=128)
    source_uid: str = Field(..., min_length=1, max_length=128)
    target_uid: str = Field(..., min_length=1, max_length=128)
    meta: dict[str, Any] = Field(default_factory=dict)


class VisaAttendanceAuditBody(BaseModel):
    """Commercial x Labor Site Visa vs. Real-Name Attendance cross-audit request."""

    project_id: str = Field(default="default", max_length=128)
    project_name: str = Field(..., min_length=1, max_length=256)
    visa_claims: list[dict[str, Any]] = Field(default_factory=list)
    attendance_records: list[dict[str, Any]] = Field(default_factory=list)
    roster_records: list[dict[str, Any]] = Field(default_factory=list)
    morning_briefings: list[dict[str, Any]] = Field(default_factory=list)
    attendance_fetch_status: str = Field(default="success", max_length=32)
    max_workdays_per_person_day: float = Field(default=1.25, gt=0.0, le=3.0)
    rate_tolerance_multiplier: float = Field(default=1.15, ge=1.0, le=2.5)
    perspective: str = Field(default="dual", max_length=32)
    persist_audit: bool = True


class SafetyCertAuditBody(BaseModel):
    """HSE x Labor special-operation cert & morning briefing cross-audit request."""

    project_id: str = Field(default="default", max_length=128)
    project_name: str = Field(..., min_length=1, max_length=256)
    target_date: str = Field(default="", max_length=32)
    attendance_records: list[dict[str, Any]] = Field(default_factory=list)
    certificates: list[dict[str, Any]] = Field(default_factory=list)
    morning_briefings: list[dict[str, Any]] = Field(default_factory=list)
    fetch_status: str = Field(default="success", max_length=32)
    expiring_warning_days: int = Field(default=30, ge=1, le=180)
    persist_audit: bool = True


class ScheduleWorkforceBody(BaseModel):
    """Schedule x Labor CPM task man-days vs. daily attendance coupling request."""

    project_id: str = Field(default="default", max_length=128)
    project_name: str = Field(..., min_length=1, max_length=256)
    work_tasks: list[dict[str, Any]] = Field(default_factory=list)
    observed_daily_headcount: dict[str, float] = Field(default_factory=dict)
    fetch_status: str = Field(default="success", max_length=32)
    persist_audit: bool = True


class ImpactSimulationBody(BaseModel):
    """4D Kinetic Topology Impact Simulator request."""

    project_name: str = Field(..., min_length=1, max_length=256)
    event_type: Literal[
        "crew_mass_exit",
        "weather_stoppage",
        "special_cert_expiry",
        "wage_account_shortfall",
    ] = "crew_mass_exit"
    affected_workers: int = Field(default=10, ge=1, le=5000)
    duration_days: int = Field(default=3, ge=1, le=180)
    trade_name: str = Field(default="架子工", max_length=64)
    building_zone: str = Field(default="3#楼主体结构", max_length=128)
    dedicated_account_balance_cny: float | None = Field(default=None, ge=0.0)


class OntoStudioCertifyBody(BaseModel):
    """Human-in-the-loop OntoStudio certification record (Generation-Certification Loop)."""

    cert_kind: Literal["trade_alias_override", "schema_mapping_cert", "shacl_threshold_cert"]
    target_key: str = Field(..., min_length=1, max_length=200)
    status: Literal["draft", "certified", "revoked"] = "certified"
    payload: dict[str, Any] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=1000)


class ProjectLifecycleBody(BaseModel):
    """Persist construction lifecycle stage & stakeholder perspective for a bound project."""

    lifecycle_stage: Literal[
        "bidding_mobilization",
        "foundation",
        "structure",
        "mep_finishing",
        "settlement",
    ] = "structure"
    perspective: Literal["owner", "contractor"] = "owner"


class ProactiveScanBody(BaseModel):
    """Optional scope filter for manual proactive SHACL compliance sweep."""

    project_id: str = Field(default="", max_length=128)


_MCP_TOOLS_SPEC: tuple[dict[str, Any], ...] = (
    {
        "name": "ontology_resolve_concept",
        "description": "查询建筑工地语义本体概念（DiCon/ifcOWL）、认证口径规则、能力问题（CQs）及 bSDD 标准建筑工种单价区间",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "业务术语、工种俗称或问题关键词"},
                "domain": {"type": "string", "description": "可选业务域过滤"},
            },
        },
    },
    {
        "name": "ontology_bootstrap_schema",
        "description": "AutoOntology 自动本体自举：从异构工地 Excel/CSV 表头或 API 接口契约推断目标工程实体、字段映射、关联主键及工种编码",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_name": {"type": "string"},
                "columns": {"type": "array", "items": {"type": "string"}},
                "sample_rows": {"type": "array", "items": {"type": "object"}},
                "endpoint_paths": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["source_name", "columns"],
        },
    },
    {
        "name": "ontology_validate_shacl",
        "description": "执行 W3C SHACL 闭合工程约束校验（未取数与零记录三态校验、特种作业持证上岗核查、实名人员分类及现场签证要素门禁）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "payload": {"type": "object"},
                "authorized_project_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["payload"],
        },
    },
    {
        "name": "ontology_audit_visa_attendance",
        "description": "商务×劳资跨界反虚报引擎：将现场签证/计日工/窝工申报与实名制考勤、花名册岗位类别、晨会人数及 bSDD 工种指导单价交叉穿透核定",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_name": {"type": "string"},
                "visa_claims": {"type": "array", "items": {"type": "object"}},
                "attendance_records": {"type": "array", "items": {"type": "object"}},
                "roster_records": {"type": "array", "items": {"type": "object"}},
                "morning_briefings": {"type": "array", "items": {"type": "object"}},
                "attendance_fetch_status": {"type": "string"},
            },
            "required": ["project_name", "visa_claims"],
        },
    },
    {
        "name": "ontology_audit_safety_and_schedule",
        "description": "安全×劳资（特种证与晨会核验）及进度×劳资（关键线路工期与实勤耦合缺口预警）双模跨界引擎",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["safety_cert", "schedule_workforce"]},
                "project_name": {"type": "string"},
                "payload": {"type": "object"},
            },
            "required": ["mode", "project_name", "payload"],
        },
    },
    {
        "name": "ontology_simulate_impact",
        "description": "工程现场突发事件四维连锁影响推演引擎（工期 × 安全 × 劳资专户 × 商务反索赔）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_name": {"type": "string"},
                "event_type": {"type": "string"},
                "affected_workers": {"type": "integer"},
                "duration_days": {"type": "integer"},
                "trade_name": {"type": "string"},
                "building_zone": {"type": "string"},
                "dedicated_account_balance_cny": {"type": "number"},
            },
            "required": ["project_name", "event_type"],
        },
    },
    {
        "name": "ontology_entity_graph",
        "description": "项目级建筑工地实体图谱读写工具（双时态事实沉淀与按用户/项目隔离查询，支持 query / upsert / link）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["query", "upsert", "link"]},
                "project_id": {"type": "string", "description": "项目编号（默认 default）"},
                "ontology_cls": {"type": "string", "description": "工程实体类名，如 SiteVisaEvent / SiteWorker"},
                "canonical_key": {"type": "string", "description": "upsert 时实体唯一业务键"},
                "display_name": {"type": "string", "description": "upsert 时展示名称"},
                "payload": {"type": "object", "description": "upsert 时结构化属性"},
                "source_uri": {"type": "string", "description": "数据溯源 URI"},
                "fetch_status": {"type": "string", "description": "采集状态（success / failed / empty）"},
                "valid_from": {"type": "string"},
                "valid_to": {"type": "string"},
                "predicate": {"type": "string", "description": "link 时语义关系谓词"},
                "source_uid": {"type": "string", "description": "link 时源实体 UID"},
                "target_uid": {"type": "string", "description": "link 时目标实体 UID"},
                "limit": {"type": "integer", "description": "query 返回条数上限"},
            },
        },
    },
)


def _handle_ontology_mcp_rpc(
    body: dict[str, Any],
    *,
    server: OctopServer | None = None,
    migrator: ExtensionMigrator | None = None,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    method = str(body.get("method") or "")
    rpc_id = body.get("id")
    params = body.get("params") if isinstance(body.get("params"), dict) else {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        requested_ver = str(params.get("protocolVersion") or "2024-11-05")
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": requested_ver,
                "serverInfo": {
                    "name": "zeron-ontology-mcp",
                    "version": "1.1.0",
                },
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"listChanged": False},
                },
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"tools": list(_MCP_TOOLS_SPEC)},
        }

    if method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "resources": [
                    {
                        "uri": "ontology://zeron-xmc/aec/dicon-schema",
                        "name": "DiCon & ISO 19650 AEC Site Ontology Schema",
                        "mimeType": "application/ld+json",
                    },
                    {
                        "uri": "ontology://zeron-xmc/aec/bsdd-trades",
                        "name": "buildingSMART bSDD Construction Trades Dictionary",
                        "mimeType": "application/json",
                    },
                    {
                        "uri": "ontology://zeron-xmc/aec/shacl-shapes",
                        "name": "W3C SHACL Closed-World Construction Quality Shapes",
                        "mimeType": "application/json",
                    },
                    {
                        "uri": "ontology://zeron-xmc/aec/competency-questions",
                        "name": "OntoFlow & ISO 19650 Competency Questions",
                        "mimeType": "application/json",
                    },
                ]
            },
        }

    if method == "resources/read":
        uri = str(params.get("uri") or "")
        resource_map = {
            "ontology://zeron-xmc/aec/dicon-schema": load_ontology_doc,
            "ontology://zeron-xmc/aec/bsdd-trades": load_trade_dictionary_doc,
            "ontology://zeron-xmc/aec/shacl-shapes": load_shacl_shapes_doc,
            "ontology://zeron-xmc/aec/competency-questions": load_competency_questions_doc,
        }
        loader_fn = resource_map.get(uri)
        if loader_fn is None:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {"code": -32602, "message": f"Unknown ontology resource URI: {uri}"},
            }
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(loader_fn(), ensure_ascii=False, indent=2),
                    }
                ]
            },
        }

    if method == "tools/call":
        t_name = str(params.get("name") or "")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            if t_name == "ontology_resolve_concept":
                out = resolve_concepts(
                    query=str(args.get("query") or ""),
                    domain=str(args.get("domain") or ""),
                )
            elif t_name == "ontology_bootstrap_schema":
                out = bootstrap_schema_to_ontology(
                    source_name=str(args.get("source_name") or "unnamed"),
                    columns=[str(c) for c in (args.get("columns") or [])],
                    sample_rows=list(args.get("sample_rows") or []),
                    endpoint_paths=[str(e) for e in (args.get("endpoint_paths") or [])],
                )
            elif t_name == "ontology_validate_shacl":
                raw_payload = args.get("payload")
                allowed = args.get("authorized_project_ids")
                out = validate_site_payload_shacl(
                    raw_payload if isinstance(raw_payload, dict) else {},
                    authorized_project_ids=[str(x) for x in allowed] if isinstance(allowed, list) else None,
                )
            elif t_name == "ontology_audit_visa_attendance":
                out = audit_visa_claims_against_attendance(
                    project_name=str(args.get("project_name") or "未命名工程项目"),
                    visa_claims=list(args.get("visa_claims") or []),
                    attendance_records=list(args.get("attendance_records") or []),
                    roster_records=list(args.get("roster_records") or []),
                    morning_briefings=list(args.get("morning_briefings") or []),
                    attendance_fetch_status=str(args.get("attendance_fetch_status") or "success"),
                )
            elif t_name == "ontology_audit_safety_and_schedule":
                mode = str(args.get("mode") or "safety_cert").strip().lower()
                pl = args.get("payload") if isinstance(args.get("payload"), dict) else {}
                if mode == "schedule_workforce":
                    out = analyze_schedule_workforce_coupling(
                        project_name=str(args.get("project_name") or "未命名工程项目"),
                        work_tasks=list(pl.get("work_tasks") or []),
                        observed_daily_headcount=pl.get("observed_daily_headcount") or {},
                        fetch_status=str(pl.get("fetch_status") or "success"),
                    )
                else:
                    out = audit_special_cert_and_briefing(
                        project_name=str(args.get("project_name") or "未命名工程项目"),
                        target_date=str(pl.get("target_date") or ""),
                        attendance_records=list(pl.get("attendance_records") or []),
                        certificates=list(pl.get("certificates") or []),
                        morning_briefings=list(pl.get("morning_briefings") or []),
                        fetch_status=str(pl.get("fetch_status") or "success"),
                    )
            elif t_name == "ontology_simulate_impact":
                bal_raw = args.get("dedicated_account_balance_cny")
                out = simulate_site_event_impact(
                    project_name=str(args.get("project_name") or "未命名工程项目"),
                    event_type=str(args.get("event_type") or "crew_mass_exit"),
                    affected_workers=int(args.get("affected_workers") or 10),
                    duration_days=int(args.get("duration_days") or 3),
                    trade_name=str(args.get("trade_name") or "架子工"),
                    building_zone=str(args.get("building_zone") or "3#楼主体结构"),
                    dedicated_account_balance_cny=float(bal_raw) if bal_raw is not None else None,
                )
            elif t_name == "ontology_entity_graph":
                if (
                    server is None
                    or server.services is None
                    or migrator is None
                    or user_id is None
                ):
                    raise RuntimeError("Ontology entity graph DB is not bound to current server")
                db = server.services.db
                action = str(args.get("action") or "query").strip().lower()
                proj_id = str(args.get("project_id") or "default").strip() or "default"
                if action == "upsert":
                    canon_key = str(args.get("canonical_key") or "").strip()
                    if not canon_key:
                        raise ValueError("canonical_key is required when action='upsert'")
                    pl_obj = args.get("payload") if isinstance(args.get("payload"), dict) else {}
                    out = migrator.run_with_self_heal(
                        db,
                        lambda: SiteEntityGraphRepo(db).upsert_entity(
                            user_id=int(user_id),
                            project_id=proj_id,
                            ontology_cls=str(args.get("ontology_cls") or "SiteEntity").strip()
                            or "SiteEntity",
                            canonical_key=canon_key,
                            display_name=str(args.get("display_name") or canon_key),
                            payload=pl_obj,
                            source_uri=str(
                                args.get("source_uri") or "mcp://ontology_entity_graph"
                            ),
                            fetch_status=str(args.get("fetch_status") or "success"),
                            confidence=float(args.get("confidence") or 1.0),
                            valid_from=str(args.get("valid_from") or ""),
                            valid_to=str(args.get("valid_to") or ""),
                        ),
                    )
                elif action == "link":
                    pred = str(args.get("predicate") or "").strip()
                    src_uid = str(args.get("source_uid") or "").strip()
                    tgt_uid = str(args.get("target_uid") or "").strip()
                    if not (pred and src_uid and tgt_uid):
                        raise ValueError(
                            "predicate, source_uid and target_uid are required when action='link'"
                        )
                    meta_obj = args.get("meta") if isinstance(args.get("meta"), dict) else {}
                    out = migrator.run_with_self_heal(
                        db,
                        lambda: SiteEntityGraphRepo(db).upsert_link(
                            user_id=int(user_id),
                            project_id=proj_id,
                            predicate=pred,
                            source_uid=src_uid,
                            target_uid=tgt_uid,
                            meta=meta_obj,
                        ),
                    )
                else:
                    lim = max(1, min(500, int(args.get("limit") or 100)))
                    out = migrator.run_with_self_heal(
                        db,
                        lambda: SiteEntityGraphRepo(db).query_subgraph(
                            user_id=int(user_id),
                            project_id=proj_id,
                            ontology_cls=str(args.get("ontology_cls") or ""),
                            limit=lim,
                        ),
                    )
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {t_name}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
    }


def _merge_certified_trades(
    base_trades: list[dict[str, Any]],
    certifications: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Overlay certified OntoStudio trade overrides on top of static bSDD dictionary."""
    overrides: dict[str, dict[str, Any]] = {}
    for c in certifications:
        if c.get("cert_kind") == "trade_alias_override" and c.get("status") == "certified":
            overrides[str(c["target_key"])] = c
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tr in base_trades:
        tid = str(tr.get("trade_id") or "")
        seen.add(tid)
        copy_tr = dict(tr)
        ov = overrides.get(tid)
        if ov is not None:
            pl = ov.get("payload") or {}
            if isinstance(pl.get("extra_aliases"), list):
                existing = list(copy_tr.get("aliases") or [])
                for alias in pl["extra_aliases"]:
                    s = str(alias).strip()
                    if s and s not in existing:
                        existing.append(s)
                copy_tr["aliases"] = existing
            if pl.get("daily_wage_min") is not None:
                copy_tr["daily_wage_min"] = float(pl["daily_wage_min"])
            if pl.get("daily_wage_max") is not None:
                copy_tr["daily_wage_max"] = float(pl["daily_wage_max"])
            copy_tr["ontostudio_certified"] = True
            copy_tr["certified_by"] = ov.get("certified_by") or ""
        merged.append(copy_tr)
    return merged


def build_ontology_router(*, migrator: ExtensionMigrator) -> APIRouter:
    """Build `/api/ext/ontology` router for OntoStudio, OntoFlow, Entity Graph & MCP."""
    router = APIRouter(prefix="/ontology", tags=["zeron-xmc"])

    @router.get(
        "/summary",
        summary="Get AEC Site Ontology metadata, international standards alignment & OntoFlow quality status",
    )
    async def get_ontology_summary(
        _user: Annotated[User, Depends(current_user)],
    ) -> dict[str, Any]:
        onto = load_ontology_doc()
        gate = run_ontoflow_quality_gate()
        return {
            "ontology_id": onto.get("ontology_id"),
            "version": onto.get("version"),
            "standards_alignment": onto.get("standards_alignment", []),
            "upper_modules": onto.get("upper_modules", []),
            "quality_gate": gate,
        }

    @router.get(
        "/studio",
        summary="Get complete OntoStudio workbench payload (classes, bSDD trades, SHACL, CQs, certifications & audits)",
    )
    async def get_ontostudio_workbench(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        onto = load_ontology_doc()
        trades_doc = load_trade_dictionary_doc()
        shacl_doc = load_shacl_shapes_doc()
        cqs_doc = load_competency_questions_doc()
        gate = run_ontoflow_quality_gate()

        certifications: list[dict[str, Any]] = []
        recent_audits: list[dict[str, Any]] = []
        if server.services is not None:
            db = server.services.db

            def _load_db() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
                repo = SiteEntityGraphRepo(db)
                return (
                    repo.list_certifications(),
                    repo.list_recent_audits(user_id=int(user.id), limit=20),
                )

            certifications, recent_audits = await migrator.arun_with_self_heal(db, _load_db)

        merged_trades = _merge_certified_trades(
            list(trades_doc.get("trades", [])),
            certifications,
        )
        return {
            "ontology_id": onto.get("ontology_id"),
            "version": onto.get("version"),
            "standards_alignment": onto.get("standards_alignment", []),
            "quality_gate": gate,
            "upper_modules": onto.get("upper_modules", []),
            "classes": onto.get("classes", []),
            "object_properties": onto.get("object_properties", []),
            "certified_metrics": onto.get("certified_metrics", []),
            "kinetic_actions": onto.get("kinetic_actions", []),
            "bsdd_trades": merged_trades,
            "shacl_shapes": shacl_doc.get("shapes", []),
            "competency_questions": cqs_doc.get("questions", []),
            "certifications": certifications,
            "recent_audits": recent_audits,
            "taxonomy": {
                "domains": list(AEC_DOMAINS),
                "stages": list(AEC_STAGES),
                "perspectives": list(AEC_PERSPECTIVES),
            },
        }

    @router.post(
        "/certify",
        summary="OntoStudio Generation-Certification Loop: certify trade overrides, schema mappings or SHACL rules",
    )
    async def post_ontostudio_certify(
        body: OntoStudioCertifyBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _save() -> dict[str, Any]:
            repo = SiteEntityGraphRepo(db)
            rec = repo.upsert_certification(
                cert_kind=body.cert_kind,
                target_key=body.target_key,
                status=body.status,
                payload=body.payload,
                certified_by=user.username,
                notes=body.notes,
            )
            AuditEventRepo(db).record(
                actor_user_id=int(user.id),
                actor_username=user.username,
                event_type="ext.ontostudio.certified",
                target=f"{body.cert_kind}:{body.target_key}",
                payload={"status": body.status, "notes": body.notes},
            )
            if body.cert_kind == "trade_alias_override":
                active_certs = repo.list_certifications(
                    cert_kind="trade_alias_override",
                    status="certified",
                )
                set_runtime_trade_overrides(active_certs)
            return rec

        return await migrator.arun_with_self_heal(db, _save)

    @router.get(
        "/concepts",
        summary="Search and ground construction business terms, Competency Questions & bSDD trades",
    )
    async def search_ontology_concepts(
        _user: Annotated[User, Depends(current_user)],
        q: str = Query(default="", max_length=200),
        domain: str = Query(default="", max_length=64),
        limit: int = Query(default=8, ge=1, le=30),
    ) -> dict[str, Any]:
        return resolve_concepts(query=q, domain=domain, limit=limit)

    @router.post(
        "/bootstrap",
        summary="AutoOntology: infer AEC Ontology classes, property bindings & bSDD trades from raw schema",
    )
    async def post_auto_ontology_bootstrap(
        body: AutoOntologyBootstrapBody,
        _user: Annotated[User, Depends(current_user)],
    ) -> dict[str, Any]:
        return bootstrap_schema_to_ontology(
            source_name=body.source_name,
            columns=body.columns,
            sample_rows=body.sample_rows,
            endpoint_paths=body.endpoint_paths,
        )

    @router.post(
        "/ingest-file",
        summary="Upload a real .xlsx or .csv site ledger for AutoOntology mapping, SHACL check & entity graph ingestion",
    )
    async def post_ingest_tabular_file(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        file: Annotated[UploadFile, File(...)],
        project_id: Annotated[str, Form()] = "default",
        persist_entities: Annotated[bool, Form()] = True,
    ) -> dict[str, Any]:
        filename = (file.filename or "upload.csv").strip()
        lower_name = filename.lower()
        if not (lower_name.endswith(".xlsx") or lower_name.endswith(".csv")):
            raise OctopError(
                ErrorCode.VALIDATION_ERROR,
                "仅支持上传 .xlsx 或 .csv 格式的工地台账文件",
            )
        raw_bytes = await file.read()
        if not raw_bytes:
            raise OctopError(ErrorCode.VALIDATION_ERROR, "上传文件为空")
        if len(raw_bytes) > 10 * 1024 * 1024:
            raise OctopError(ErrorCode.VALIDATION_ERROR, "单文件大小不能超过 10MB")

        clean_project_id = project_id.strip() or "default"
        if server.services is None:
            return await asyncio.to_thread(
                ingest_tabular_file_to_ontology,
                filename=filename,
                raw_bytes=raw_bytes,
                project_id=clean_project_id,
                persist_entities=False,
            )

        db = server.services.db

        def _ingest() -> dict[str, Any]:
            return ingest_tabular_file_to_ontology(
                filename=filename,
                raw_bytes=raw_bytes,
                project_id=clean_project_id,
                persist_entities=bool(persist_entities),
                repo=SiteEntityGraphRepo(db),
                user_id=int(user.id),
            )

        return await migrator.arun_with_self_heal(db, _ingest)

    @router.post(
        "/validate",
        summary="Validate site data against W3C SHACL closed-world shapes",
    )
    async def post_validate_shacl(
        body: ShaclValidateBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        merged_payload = {"project_id": body.project_id, **body.payload}
        report = validate_site_payload_shacl(
            merged_payload,
            authorized_project_ids=body.authorized_project_ids,
        )
        if body.persist_audit and server.services is not None:
            db = server.services.db
            audit_id = await migrator.arun_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).record_audit(
                    user_id=int(user.id),
                    project_id=body.project_id,
                    audit_kind="shacl_validation",
                    conforms=bool(report["conforms"]),
                    violation_count=int(report["violation_count"]),
                    warning_count=int(report["warning_count"]),
                    report=report,
                ),
            )
            report["audit_id"] = audit_id
        return report

    @router.post(
        "/entities",
        summary="Upsert a bi-temporal construction site entity into the project entity graph",
    )
    async def post_upsert_entity(
        body: EntityUpsertBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        return await migrator.arun_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).upsert_entity(
                user_id=int(user.id),
                project_id=body.project_id,
                ontology_cls=body.ontology_cls,
                canonical_key=body.canonical_key,
                display_name=body.display_name,
                payload=body.payload,
                source_uri=body.source_uri,
                fetch_status=body.fetch_status,
                confidence=body.confidence,
                valid_from=body.valid_from,
                valid_to=body.valid_to,
            ),
        )

    @router.post(
        "/links",
        summary="Upsert a typed semantic link between two construction site entities",
    )
    async def post_upsert_link(
        body: LinkUpsertBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        return await migrator.arun_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).upsert_link(
                user_id=int(user.id),
                project_id=body.project_id,
                predicate=body.predicate,
                source_uid=body.source_uid,
                target_uid=body.target_uid,
                meta=body.meta,
            ),
        )

    @router.get(
        "/entities",
        summary="Query caller-isolated project entity subgraph",
    )
    async def get_project_subgraph(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
        project_id: str = Query(default="default", max_length=128),
        ontology_cls: str = Query(default="", max_length=128),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        return await migrator.arun_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).query_subgraph(
                user_id=int(user.id),
                project_id=project_id,
                ontology_cls=ontology_cls,
                limit=limit,
            ),
        )

    @router.post(
        "/audit/visa-attendance",
        summary="Commercial x Labor cross-audit: verify site visa claims against biometric attendance",
    )
    async def post_audit_visa_attendance(
        body: VisaAttendanceAuditBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        result = audit_visa_claims_against_attendance(
            project_name=body.project_name,
            visa_claims=body.visa_claims,
            attendance_records=body.attendance_records,
            roster_records=body.roster_records,
            morning_briefings=body.morning_briefings,
            attendance_fetch_status=body.attendance_fetch_status,
            max_workdays_per_person_day=body.max_workdays_per_person_day,
            rate_tolerance_multiplier=body.rate_tolerance_multiplier,
            perspective=body.perspective,
        )
        if body.persist_audit and server.services is not None:
            db = server.services.db
            summary = result["summary"]
            deducted_cnt = sum(
                1 for item in result["items"] if float(item.get("deducted_amount_cny") or 0) > 0
            )
            audit_id = await migrator.arun_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).record_audit(
                    user_id=int(user.id),
                    project_id=body.project_id,
                    audit_kind="visa_attendance_cross_audit",
                    conforms=deducted_cnt == 0,
                    violation_count=deducted_cnt,
                    warning_count=int(
                        summary["status_breakdown"].get("pending_attendance_evidence", 0)
                    ),
                    report=summary,
                ),
            )
            result["audit_id"] = audit_id
        return result

    @router.post(
        "/audit/safety-cert",
        summary="HSE x Labor cross-audit: verify special-operation certs & morning briefing headcounts",
    )
    async def post_audit_safety_cert(
        body: SafetyCertAuditBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        result = audit_special_cert_and_briefing(
            project_name=body.project_name,
            target_date=body.target_date,
            attendance_records=body.attendance_records,
            certificates=body.certificates,
            morning_briefings=body.morning_briefings,
            fetch_status=body.fetch_status,
            expiring_warning_days=body.expiring_warning_days,
        )
        if body.persist_audit and server.services is not None:
            db = server.services.db
            s = result["summary"]
            audit_id = await migrator.arun_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).record_audit(
                    user_id=int(user.id),
                    project_id=body.project_id,
                    audit_kind="safety_cert_briefing_audit",
                    conforms=int(s["violation_count"]) == 0,
                    violation_count=int(s["violation_count"]),
                    warning_count=int(s["expiring_soon_count"]) + int(s["briefing_gap_count"]),
                    report=s,
                ),
            )
            result["audit_id"] = audit_id
        return result

    @router.post(
        "/audit/schedule-workforce",
        summary="Schedule x Labor coupling: forecast critical-path delay & trade headcount gaps",
    )
    async def post_audit_schedule_workforce(
        body: ScheduleWorkforceBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        result = analyze_schedule_workforce_coupling(
            project_name=body.project_name,
            work_tasks=body.work_tasks,
            observed_daily_headcount=body.observed_daily_headcount,
            fetch_status=body.fetch_status,
        )
        if body.persist_audit and server.services is not None:
            db = server.services.db
            s = result["summary"]
            audit_id = await migrator.arun_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).record_audit(
                    user_id=int(user.id),
                    project_id=body.project_id,
                    audit_kind="schedule_workforce_coupling",
                    conforms=int(s["critical_delayed_tasks"]) == 0,
                    violation_count=int(s["critical_delayed_tasks"]),
                    warning_count=int(s["total_additional_workers_needed"]),
                    report=s,
                ),
            )
            result["audit_id"] = audit_id
        return result

    @router.post(
        "/simulate-impact",
        summary="4D Kinetic Topology Impact Simulator (Schedule x Safety x Labor Payroll x Commercial Claims)",
    )
    async def post_simulate_impact(
        body: ImpactSimulationBody,
        _user: Annotated[User, Depends(current_user)],
    ) -> dict[str, Any]:
        return simulate_site_event_impact(
            project_name=body.project_name,
            event_type=body.event_type,
            affected_workers=body.affected_workers,
            duration_days=body.duration_days,
            trade_name=body.trade_name,
            building_zone=body.building_zone,
            dedicated_account_balance_cny=body.dedicated_account_balance_cny,
        )

    @router.post(
        "/proactive-scan",
        summary="Trigger on-demand proactive SHACL health scan over caller's project entity graph",
    )
    async def post_proactive_scan(
        body: ProactiveScanBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            execute_proactive_site_scan_sync,
            server,
            migrator=migrator,
            user_id=int(user.id),
            project_id=body.project_id,
        )

    @router.put(
        "/projects/{project_id}/lifecycle",
        summary="Save construction lifecycle stage & perspective for a bound project workspace",
    )
    async def put_project_lifecycle(
        project_id: str,
        body: ProjectLifecycleBody,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db
        return await migrator.arun_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).upsert_project_lifecycle(
                project_id=project_id,
                user_id=int(user.id),
                lifecycle_stage=body.lifecycle_stage,
                perspective=body.perspective,
            ),
        )

    @router.get(
        "/projects/recommendations",
        summary="List caller's bound projects with lifecycle stage & auto-recommended AEC expert slugs",
    )
    async def get_project_expert_recommendations(
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        assert server.services is not None
        db = server.services.db

        def _load() -> tuple[list[Any], dict[str, dict[str, Any]]]:
            projects = ProjectWorkspaceRepo(db).list_projects_for_user(int(user.id))
            lifecycles = SiteEntityGraphRepo(db).list_project_lifecycles(int(user.id))
            return projects, lifecycles

        projects, lifecycles = await migrator.arun_with_self_heal(db, _load)
        items: list[dict[str, Any]] = []
        for proj in projects:
            lc = lifecycles.get(proj.project_id)
            stage = lc["lifecycle_stage"] if lc else "structure"
            persp = lc["perspective"] if lc else "owner"
            recommended = [
                {
                    "slug": m.slug,
                    "label_zh": m.label_zh,
                    "domain": m.domain,
                    "featured": m.featured,
                }
                for m in AEC_EXPERT_CATALOG
                if stage in m.stages and persp in m.perspectives
            ]
            recommended.sort(key=lambda r: (0 if r["featured"] else 1, r["slug"]))
            items.append(
                {
                    "project_id": proj.project_id,
                    "name": proj.name,
                    "lifecycle_stage": stage,
                    "perspective": persp,
                    "recommended_experts": recommended[:8],
                }
            )
        return {
            "projects": items,
            "stages": list(AEC_STAGES),
            "perspectives": list(AEC_PERSPECTIVES),
        }

    @router.post(
        "/mcp",
        summary="Standard Streamable HTTP MCP JSON-RPC 2.0 endpoint for AEC Site Ontology (7 tools)",
    )
    async def post_ontology_mcp(
        request: Request,
        user: Annotated[User, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> Response:
        raw_body = await request.json()
        if not isinstance(raw_body, dict):
            return JSONResponse(
                status_code=400,
                content={
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Expected JSON-RPC object"},
                },
            )
        rpc_resp = await asyncio.to_thread(
            _handle_ontology_mcp_rpc,
            raw_body,
            server=server,
            migrator=migrator,
            user_id=int(user.id),
        )
        if rpc_resp is None:
            return Response(status_code=202)
        session_id = request.headers.get(MCP_SESSION_HEADER) or secrets.token_urlsafe(12)
        return JSONResponse(
            content=rpc_resp,
            headers={MCP_SESSION_HEADER: session_id},
        )

    return router
