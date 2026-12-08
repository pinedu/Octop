"""ZERON 薪莫愁 AEC Site Ontology & Cross-Domain Kinetic Harness Tool Plugin (7 tools)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from langgraph.config import get_config
from octop_harness.plugins import PluginContext, get_tool_config
from zeron_xmc.ontology import (
    SiteEntityGraphRepo,
    analyze_schedule_workforce_coupling,
    audit_special_cert_and_briefing,
    audit_visa_claims_against_attendance,
    bootstrap_schema_to_ontology,
    get_active_ontology_runtime,
    resolve_concepts,
    run_ontoflow_quality_gate,
    simulate_site_event_impact,
    validate_site_payload_shacl,
)
from zeron_xmc.projects_repo import ProjectWorkspaceRepo


def _read_tool_config(tool_name: str) -> dict[str, Any]:
    try:
        cfg = get_tool_config(tool_name)
    except RuntimeError:
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _safe_json_loads(raw: str | list[Any] | dict[str, Any], default: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    text = (raw or "").strip()
    if not text:
        return default
    return json.loads(text)


async def ontology_resolve_concept(query: str = "", domain: str = "") -> str:
    """Resolve construction site terms, Competency Questions, certified metrics, and bSDD trade guide rates."""
    resolved = resolve_concepts(query=query, domain=domain, limit=8)
    gate = run_ontoflow_quality_gate()
    resolved["ontoflow_certified"] = gate["passed"]
    return json.dumps(resolved, ensure_ascii=False, indent=2)


async def ontology_bootstrap_schema(
    source_name: str,
    columns_json: str,
    sample_rows_json: str = "[]",
    endpoint_paths_json: str = "[]",
) -> str:
    """AutoOntology schema bootstrapper: map raw Excel/CSV headers or API endpoints to AEC Ontology classes and bSDD trades."""
    cols = [str(c) for c in _safe_json_loads(columns_json, [])]
    rows = _safe_json_loads(sample_rows_json, [])
    endpoints = [str(e) for e in _safe_json_loads(endpoint_paths_json, [])]
    result = bootstrap_schema_to_ontology(
        source_name=source_name,
        columns=cols,
        sample_rows=rows if isinstance(rows, list) else [],
        endpoint_paths=endpoints,
    )
    return json.dumps(result, ensure_ascii=False, indent=2)


async def ontology_validate_shacl(
    payload_json: str,
    authorized_project_ids_json: str = "[]",
) -> str:
    """Run deterministic W3C SHACL closed-world validation over site workers, special certificates, observations, payrolls, and visas."""
    payload = _safe_json_loads(payload_json, {})
    if not isinstance(payload, dict):
        raise ValueError("payload_json must decode to a JSON object")
    auth_projects = _safe_json_loads(authorized_project_ids_json, [])
    allowed = [str(p) for p in auth_projects] if isinstance(auth_projects, list) and auth_projects else None
    report = validate_site_payload_shacl(payload, authorized_project_ids=allowed)
    return json.dumps(report, ensure_ascii=False, indent=2)


async def ontology_audit_visa_attendance(
    project_name: str,
    visa_claims_json: str,
    attendance_records_json: str = "[]",
    roster_records_json: str = "[]",
    morning_briefings_json: str = "[]",
    attendance_fetch_status: str = "success",
) -> str:
    """Commercial x Labor cross-domain kinetic audit: verify site visa / daywork / standby claims against real-name biometric attendance."""
    cfg = _read_tool_config("ontology_audit_visa_attendance")
    max_days = float(cfg.get("max_workdays_per_person_day") or 1.25)
    rate_mult = float(cfg.get("rate_tolerance_multiplier") or 1.15)

    claims = _safe_json_loads(visa_claims_json, [])
    attendance = _safe_json_loads(attendance_records_json, [])
    roster = _safe_json_loads(roster_records_json, [])
    briefings = _safe_json_loads(morning_briefings_json, [])

    report = audit_visa_claims_against_attendance(
        project_name=project_name,
        visa_claims=claims if isinstance(claims, list) else [],
        attendance_records=attendance if isinstance(attendance, list) else [],
        roster_records=roster if isinstance(roster, list) else [],
        morning_briefings=briefings if isinstance(briefings, list) else [],
        attendance_fetch_status=attendance_fetch_status,
        max_workdays_per_person_day=max_days,
        rate_tolerance_multiplier=rate_mult,
    )
    return json.dumps(report, ensure_ascii=False, indent=2)


async def ontology_audit_safety_and_schedule(
    mode: str,
    project_name: str,
    payload_json: str,
) -> str:
    """HSE x Labor & Schedule x Labor cross-domain engine.

    Args:
        mode: ``safety_cert`` (special-trade cert + morning briefing check) or ``schedule_workforce`` (CPM schedule vs. daily trade attendance gap).
        project_name: Full name of the construction project.
        payload_json: JSON object with mode-specific records.
    """
    data = _safe_json_loads(payload_json, {})
    if not isinstance(data, dict):
        raise ValueError("payload_json must decode to a JSON object")
    clean_mode = (mode or "safety_cert").strip().lower()
    if clean_mode == "schedule_workforce":
        out = analyze_schedule_workforce_coupling(
            project_name=project_name,
            work_tasks=list(data.get("work_tasks") or []),
            observed_daily_headcount=data.get("observed_daily_headcount") or {},
            fetch_status=str(data.get("fetch_status") or "success"),
        )
    else:
        out = audit_special_cert_and_briefing(
            project_name=project_name,
            target_date=str(data.get("target_date") or ""),
            attendance_records=list(data.get("attendance_records") or []),
            certificates=list(data.get("certificates") or []),
            morning_briefings=list(data.get("morning_briefings") or []),
            fetch_status=str(data.get("fetch_status") or "success"),
        )
    return json.dumps(out, ensure_ascii=False, indent=2)


async def ontology_simulate_impact(
    project_name: str,
    event_type: str = "crew_mass_exit",
    affected_workers: int = 10,
    duration_days: int = 3,
    trade_name: str = "架子工",
    building_zone: str = "3#楼主体结构",
    dedicated_account_balance_cny: float | None = None,
) -> str:
    """4D Kinetic Topology Impact Simulator across Schedule, Safety, Labor Payroll & Commercial Claims.

    Args:
        project_name: Construction project name.
        event_type: One of ``crew_mass_exit``, ``weather_stoppage``, ``special_cert_expiry``, ``wage_account_shortfall``.
        affected_workers: Headcount impacted.
        duration_days: Event duration in days.
        trade_name: Primary construction trade (resolved via bSDD).
        building_zone: Affected building or spatial work zone.
        dedicated_account_balance_cny: Optional current dedicated wage account balance in CNY.
    """
    out = simulate_site_event_impact(
        project_name=project_name,
        event_type=event_type,
        affected_workers=affected_workers,
        duration_days=duration_days,
        trade_name=trade_name,
        building_zone=building_zone,
        dedicated_account_balance_cny=dedicated_account_balance_cny,
    )
    return json.dumps(out, ensure_ascii=False, indent=2)


def _resolve_turn_caller_context(
    server: Any,
    migrator: Any,
) -> tuple[int | None, str | None]:
    """Resolve authenticated caller user_id and bound project_id from active LangGraph turn."""
    try:
        configurable = get_config().get("configurable") or {}
    except RuntimeError:
        return None, None
    if not isinstance(configurable, dict):
        return None, None

    thread_id = str(configurable.get("thread_id") or "").strip()
    agent_id = str(configurable.get("agent_id") or "").strip()
    services = getattr(server, "services", None)
    db = getattr(services, "db", None)

    bound_project_id: str | None = None
    owner_uid: int | None = None

    if thread_id and db is not None:
        assignment = migrator.run_with_self_heal(
            db,
            lambda: ProjectWorkspaceRepo(db).get_thread_assignment(thread_id),
        )
        if assignment is not None:
            owner_uid = int(assignment.user_id)
            bound_project_id = str(assignment.project_id)
        if owner_uid is None and getattr(services, "thread_repo", None) is not None:
            row = services.thread_repo.get(thread_id)
            if row is not None:
                owner_uid = int(row.user_id)

    if owner_uid is None and agent_id and getattr(server, "app_runtime", None) is not None:
        row = server.app_runtime.agent_registry.get_row(agent_id)
        if row is not None:
            owner_uid = int(row.user_id)

    return owner_uid, bound_project_id


async def ontology_entity_graph(
    action: str = "query",
    project_id: str = "",
    ontology_cls: str = "",
    canonical_key: str = "",
    display_name: str = "",
    payload_json: str = "{}",
    source_uri: str = "",
    fetch_status: str = "success",
    predicate: str = "",
    source_uid: str = "",
    target_uid: str = "",
    limit: int = 100,
) -> str:
    """Query or persist bi-temporal construction site entities and semantic links in the caller's isolated project entity graph.

    Args:
        action: ``query`` (default), ``upsert`` (persist entity), or ``link`` (connect two entity UIDs).
        project_id: Project scope identifier (auto-resolves to current chat's bound project when omitted).
        ontology_cls: AEC Ontology class name (e.g. ``SiteVisaEvent``, ``SiteWorker``, ``SpecialOperationCert``).
        canonical_key: Unique key within ``(project_id, ontology_cls)`` when ``action='upsert'``.
        display_name: Human-readable label for the entity.
        payload_json: JSON object of entity attributes (or link metadata when ``action='link'``).
        source_uri: Provenance URI (e.g. ``qxb://attendance/2026-10-18`` or ``upload://visa.xlsx``).
        fetch_status: Tri-state acquisition status (``success`` / ``failed`` / ``empty``).
        predicate: Semantic edge predicate when ``action='link'`` (e.g. ``dicon:hasWorker``).
        source_uid: Source entity UID when ``action='link'``.
        target_uid: Target entity UID when ``action='link'``.
        limit: Maximum entities to return for ``action='query'``.
    """
    server, migrator = get_active_ontology_runtime()
    if server is None or getattr(server, "services", None) is None or migrator is None:
        return json.dumps(
            {
                "ok": False,
                "error": "ontology_runtime_unbound",
                "message": "当前服务端实体图谱数据库尚未绑定，无法读写项目图谱。",
            },
            ensure_ascii=False,
        )

    def _run() -> dict[str, Any]:
        owner_uid, bound_project_id = _resolve_turn_caller_context(server, migrator)
        if owner_uid is None:
            return {
                "ok": False,
                "error": "caller_identity_unavailable",
                "message": "未识别到当前对话归属用户，为保障多用户数据隔离，已拒绝访问实体图谱。",
            }
        clean_proj = (project_id or "").strip() or (bound_project_id or "default")
        db = server.services.db
        clean_action = (action or "query").strip().lower()
        if clean_action == "upsert":
            clean_key = (canonical_key or "").strip()
            if not clean_key:
                raise ValueError("canonical_key is required when action='upsert'")
            pl = _safe_json_loads(payload_json, {})
            if not isinstance(pl, dict):
                raise ValueError("payload_json must decode to a JSON object")
            return migrator.run_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).upsert_entity(
                    user_id=owner_uid,
                    project_id=clean_proj,
                    ontology_cls=(ontology_cls or "SiteEntity").strip() or "SiteEntity",
                    canonical_key=clean_key,
                    display_name=(display_name or clean_key).strip(),
                    payload=pl,
                    source_uri=(source_uri or "tool://ontology_entity_graph").strip(),
                    fetch_status=(fetch_status or "success").strip(),
                ),
            )
        if clean_action == "link":
            if not (predicate.strip() and source_uid.strip() and target_uid.strip()):
                raise ValueError("predicate, source_uid, target_uid are required for action='link'")
            meta = _safe_json_loads(payload_json, {})
            return migrator.run_with_self_heal(
                db,
                lambda: SiteEntityGraphRepo(db).upsert_link(
                    user_id=owner_uid,
                    project_id=clean_proj,
                    predicate=predicate.strip(),
                    source_uid=source_uid.strip(),
                    target_uid=target_uid.strip(),
                    meta=meta if isinstance(meta, dict) else {},
                ),
            )
        lim = max(1, min(500, int(limit or 100)))
        return migrator.run_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).query_subgraph(
                user_id=owner_uid,
                project_id=clean_proj,
                ontology_cls=(ontology_cls or "").strip(),
                limit=lim,
            ),
        )

    out = await asyncio.to_thread(_run)
    return json.dumps(out, ensure_ascii=False, indent=2)


def setup(ctx: PluginContext) -> None:
    """Register all 7 AEC Site Ontology & Cross-Domain Kinetic tools."""
    ctx.tool(
        "ontology_resolve_concept",
        ontology_resolve_concept,
        description="查询建筑工地本体概念（DiCon/ifcOWL）、认证统计口径与防幻觉规则、能力问题（CQs）及 bSDD 标准建筑工种单价区间",
    )
    ctx.tool(
        "ontology_bootstrap_schema",
        ontology_bootstrap_schema,
        description="AutoOntology 自动本体自举：识别异构工地 Excel/CSV 表头或 API 接口契约，自动推断目标工程实体、字段映射、关联主键及工种编码",
    )
    ctx.tool(
        "ontology_validate_shacl",
        ontology_validate_shacl,
        description="执行 W3C SHACL 闭合工程约束校验（未取数与零记录三态校验、特种作业人证合一核查、实名人员分类及现场签证要素门禁）",
    )
    ctx.tool(
        "ontology_audit_visa_attendance",
        ontology_audit_visa_attendance,
        description="商务×劳资跨界反虚报引擎：将现场零星用工签证/变更计日工/停工窝工申报与实名制考勤、花名册岗位分类、晨会人数及 bSDD 工种指导价交叉穿透核定，输出审减工日、审减金额与审计报告",
        config_fields=[
            {
                "name": "max_workdays_per_person_day",
                "type": "text",
                "required": False,
                "label": "单人单日最高可核定工日上限（含加班折算）",
                "default": "1.25",
            },
            {
                "name": "rate_tolerance_multiplier",
                "type": "text",
                "required": False,
                "label": "无合同约定单价时相对指导价上限浮动系数",
                "default": "1.15",
            },
        ],
    )
    ctx.tool(
        "ontology_audit_safety_and_schedule",
        ontology_audit_safety_and_schedule,
        description="安全×劳资（特种作业人证合一与班组晨会核验）及进度×劳资（关键线路工期与各工种实勤耦合缺口预警）双模跨界动力学引擎",
    )
    ctx.tool(
        "ontology_simulate_impact",
        ontology_simulate_impact,
        description="工程现场突发事件四维连锁影响推演引擎：模拟班组集中退场、极端气象停工、特种证逾期或专户余额缺口对工期、安全、劳资专户与反索赔商务敞口的连锁冲击",
    )
    ctx.tool(
        "ontology_entity_graph",
        ontology_entity_graph,
        description="项目级建筑工地实体图谱读写工具：在严格按用户隔离的项目知识图谱中沉淀或查询双时态工程实体（人员、签证单、特种证、考勤、分包班组）及其语义关系边，自动绑定当前会话所属项目",
    )
