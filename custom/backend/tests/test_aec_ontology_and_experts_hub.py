"""G1~G4 Gate Acceptance Tests for AEC Site Ontology OS, SHACL, Visa Anti-Inflation & Expert Hub."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import httpx
import openpyxl
import pytest
from tests.support.app import octop_client

from zeron_xmc.aec_experts_catalog import AEC_EXPERT_CATALOG, AEC_STARTER_EXPERT_SLUGS
from zeron_xmc.builtin_plugins import BUNDLED_TOOL_PLUGIN_IDS, BUNDLED_TOOLPLANE_PLUGIN_IDS
from zeron_xmc.builtin_provisioning import (
    _PROVISIONED_CACHE,
    aec_expert_agent_id,
    anmouchou_team_agent_id,
    default_assistant_agent_id,
    jinmouchou_team_agent_id,
    suanmouchou_team_agent_id,
    team_agent_id,
)
from zeron_xmc.db.repos import PlatformStateRepo
from zeron_xmc.ontology import (
    analyze_schedule_workforce_coupling,
    audit_special_cert_and_briefing,
    audit_visa_claims_against_attendance,
    bootstrap_schema_to_ontology,
    clear_runtime_trade_overrides,
    resolve_concepts,
    resolve_trade,
    run_ontoflow_quality_gate,
    simulate_site_event_impact,
    validate_site_payload_shacl,
)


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


def test_g2_ontoflow_quality_gate_oops_zero_pitfalls_and_bsdd_alignment() -> None:
    """Gate G2: OntoFlow quality gate passes with 0 OOPS! pitfalls and >=95% CQ grounding."""
    gate = run_ontoflow_quality_gate()
    assert gate["passed"] is True, f"OntoFlow quality gate failed: {gate}"
    assert gate["oops_critical_pitfalls"] == []
    assert gate["oops_important_pitfalls"] == []
    assert gate["stats"]["upper_module_count"] == 6
    assert gate["stats"]["class_count"] >= 18
    assert gate["stats"]["bsdd_trade_count"] >= 20
    assert gate["stats"]["cq_grounding_coverage"] >= 0.95

    # Verify bSDD trade alias normalization & special-operation flags.
    scaffolder = resolve_trade("外架工")
    assert scaffolder is not None
    assert scaffolder.name_zh == "架子工"
    assert scaffolder.requires_special_cert is True
    assert scaffolder.bsdd_uri.startswith("bsdd:")

    mason = resolve_trade("泥瓦工")
    assert mason is not None
    assert mason.name_zh == "砌筑工"
    assert mason.requires_special_cert is False

    fallback = resolve_trade("其它")
    assert fallback is not None
    assert fallback.ambiguous_requires_review is True

    # Concept grounding returns classes + anti-hallucination rules + CQs.
    grounded = resolve_concepts("现场签证 考勤 虚报", domain="commercial_cost")
    cls_ids = {c["id"] for c in grounded["matched_classes"]}
    assert "SiteVisaEvent" in cls_ids
    assert len(grounded["matched_competency_questions"]) >= 1
    assert len(grounded["certified_metrics"]) >= 1


def test_g2_auto_ontology_schema_bootstrap() -> None:
    """Gate G2: AutoOntology maps heterogeneous Excel headers & live-site endpoints to AEC classes."""
    boot = bootstrap_schema_to_ontology(
        source_name="3#住院楼10月分包零星用工签证申报表.xlsx",
        columns=["签证编号", "用工日期", "所属班组", "工人姓名", "作业工种", "签证工天", "计日工单价"],
        sample_rows=[
            {"作业工种": "外架工"},
            {"作业工种": "砖工"},
            {"作业工种": "其它"},
        ],
        endpoint_paths=[
            "/rrs/project/find",
            "/collect-api/attendance/records",
            "/collect-api/wage/batch/list",
        ],
    )
    assert boot["inferred_ontology_class"] == "SiteVisaEvent"
    assert boot["certification_state"] == "certified_ready"
    assert boot["column_coverage_ratio"] == 1.0
    assert boot["join_strategy"]["tier"] == "composite_crew_anchor"

    previews = {p["raw_trade"]: p for p in boot["bsdd_trade_previews"]}
    assert previews["外架工"]["normalized_trade_zh"] == "架子工"
    assert previews["外架工"]["requires_special_cert"] is True
    assert previews["砖工"]["normalized_trade_zh"] == "砌筑工"
    assert previews["其它"]["ambiguous_requires_review"] is True


def test_g3_w3c_shacl_closed_world_validation_rules() -> None:
    """Gate G3: W3C SHACL enforces tri-state null vs zero, special certs, worker separation & tenant scope."""
    report = validate_site_payload_shacl(
        {
            "project_id": "prj_unauth_99",
            "observations": [
                {"metric_name": "当日离场退场人数", "fetch_status": "timeout", "value": 0},
            ],
            "workers": [
                {
                    "person_name": "陈无证",
                    "id_card": "520102199001011234",
                    "person_type": "03",
                    "trade_name": "外架工",
                    "work_date": "2026-10-20",
                    "attended_on_date": True,
                    "cert_no": "",
                },
                {
                    "person_name": "刘管理",
                    "id_card": "520102198805054321",
                    "person_type": "01",
                    "trade_name": "普工",
                },
                {
                    "person_name": "周兜底",
                    "id_card": "520102199203039876",
                    "person_type": "03",
                    "trade_name": "其它",
                },
            ],
        },
        authorized_project_ids=["prj_auth_01"],
    )
    assert report["conforms"] is False
    codes = {r["rule_code"] for r in report["results"]}
    assert "SHACL-SEC-001" in codes
    assert "SHACL-TRISTATE-001" in codes
    assert "SHACL-SAFETY-001" in codes
    assert "SHACL-WORKER-002" in codes
    assert "SHACL-WORKER-003" in codes


def test_g4_commercial_labor_visa_attendance_cross_audit_and_cli(tmp_path: Path) -> None:
    """Gate G4: Flagship Commercial x Labor Visa vs. Attendance audit catches ghost/duplicate/mgmt/rate & tri-state."""
    raw_id_zhang = "520102199106153318"
    audit = audit_visa_claims_against_attendance(
        project_name="贵阳某医疗健康产业园项目",
        attendance_fetch_status="success",
        visa_claims=[
            # 1. Valid frontline mason present in biometric attendance.
            {
                "visa_no": "QZ-101",
                "visa_date": "2026-10-18",
                "building_zone": "3#楼二层",
                "visa_reason": "设计变更砌体拆除",
                "crew_name": "砌筑一班",
                "person_name": "张建国",
                "id_card": raw_id_zhang,
                "trade_name": "瓦工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 400,
            },
            # 2. Same worker billed AGAIN on a second visa slip on the same day -> cross-visa duplicate deduction!
            {
                "visa_no": "QZ-102",
                "visa_date": "2026-10-18",
                "building_zone": "5#楼一层",
                "visa_reason": "零星修补",
                "crew_name": "砌筑一班",
                "person_name": "张建国",
                "id_card": raw_id_zhang,
                "trade_name": "瓦工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 400,
            },
            # 3. Ghost worker with zero biometric attendance on 2026-10-18.
            {
                "visa_no": "QZ-103",
                "visa_date": "2026-10-18",
                "building_zone": "3#楼外架",
                "visa_reason": "外架局部改搭",
                "crew_name": "外架班",
                "person_name": "李空挂",
                "trade_name": "外架工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 450,
            },
            # 4. Management staff (person_type='01') disguised as labour daywork.
            {
                "visa_no": "QZ-104",
                "visa_date": "2026-10-18",
                "building_zone": "现场",
                "visa_reason": "现场协调配合",
                "crew_name": "项目部",
                "person_name": "王施工员",
                "trade_name": "普工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 300,
            },
            # 5. Rate inflation exceeding bSDD max * 1.15.
            {
                "visa_no": "QZ-105",
                "visa_date": "2026-10-18",
                "building_zone": "地下室",
                "visa_reason": "清理积水杂工",
                "crew_name": "普工班",
                "person_name": "赵杂工",
                "trade_name": "小工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 600,
            },
        ],
        attendance_records=[
            {
                "work_date": "2026-10-18",
                "person_name": "张建国",
                "id_card": raw_id_zhang,
                "crew_name": "砌筑一班",
                "person_type": "03",
                "verified_workdays": 1.0,
            },
            {
                "work_date": "2026-10-18",
                "person_name": "赵杂工",
                "crew_name": "普工班",
                "person_type": "03",
                "verified_workdays": 1.0,
            },
        ],
        roster_records=[
            {
                "person_name": "王施工员",
                "crew_name": "项目部",
                "person_type": "01",
                "trade_name": "施工员",
            }
        ],
    )

    by_no = {item["visa_no"]: item for item in audit["items"]}
    assert by_no["QZ-101"]["audit_status"] == "verified_consistent"
    assert by_no["QZ-101"]["approved_workdays"] == 1.0

    assert by_no["QZ-102"]["audit_status"] == "duplicate_cross_visa_claim"
    assert by_no["QZ-102"]["approved_workdays"] == 0.25
    assert by_no["QZ-102"]["deducted_workdays"] == 0.75

    assert by_no["QZ-103"]["audit_status"] == "ghost_worker_suspected"
    assert by_no["QZ-103"]["approved_workdays"] == 0.0
    assert by_no["QZ-103"]["deducted_amount_cny"] == 450.0

    assert by_no["QZ-104"]["audit_status"] == "management_disguised_as_labour"
    assert by_no["QZ-104"]["approved_workdays"] == 0.0

    assert by_no["QZ-105"]["audit_status"] == "unit_rate_exceeds_cap"
    assert by_no["QZ-105"]["approved_unit_rate"] == 322.0  # 280 * 1.15
    assert by_no["QZ-105"]["deducted_amount_cny"] == 278.0

    # PII protection: raw 18-digit ID card must never appear in business Markdown report!
    assert raw_id_zhang not in audit["report_markdown"]

    # Tri-state safety check: when attendance_fetch_status != 'success', zero false ghost accusations!
    pending_audit = audit_visa_claims_against_attendance(
        project_name="考勤未采集测试项目",
        attendance_fetch_status="failed",
        visa_claims=[
            {
                "visa_no": "QZ-201",
                "visa_date": "2026-10-19",
                "crew_name": "外架班",
                "person_name": "李待核",
                "trade_name": "外架工",
                "claimed_workdays": 1.0,
                "claimed_unit_rate": 450,
            }
        ],
        attendance_records=[],
    )
    assert pending_audit["items"][0]["audit_status"] == "pending_attendance_evidence"
    assert pending_audit["summary"]["total_deducted_workdays"] == 0.0


def test_g4_phase3_hse_schedule_and_4d_impact_kinetics() -> None:
    """Phase 3-4 kinetics: HSE cert/briefing audit, CPM schedule-workforce coupling & 4D event simulator."""
    hse = audit_special_cert_and_briefing(
        project_name="贵阳某医院建设工程",
        target_date="2026-10-20",
        attendance_records=[
            {"person_name": "陈无证", "crew_name": "外架班", "trade_name": "外架工", "person_type": "03"},
            {"person_name": "赵过期", "crew_name": "机电班", "trade_name": "电焊工", "person_type": "03"},
            {"person_name": "孙临期", "crew_name": "机电班", "trade_name": "临电电工", "person_type": "03"},
        ],
        certificates=[
            {"person_name": "赵过期", "cert_no": "T-001", "expiry_date": "2026-10-01"},
            {"person_name": "孙临期", "cert_no": "T-002", "expiry_date": "2026-11-05"},
        ],
        morning_briefings=[
            {"crew_name": "机电班", "visual_photo_headcount": 1},
        ],
    )
    assert hse["summary"]["special_workers_checked"] == 3
    assert hse["summary"]["violation_count"] == 2
    assert hse["summary"]["expiring_soon_count"] == 1
    assert hse["summary"]["briefing_gap_count"] == 2  # 外架班 missing + 机电班 1 < 2

    sched = analyze_schedule_workforce_coupling(
        project_name="贵阳某医院建设工程",
        work_tasks=[
            {
                "task_code": "CPM-01",
                "task_name": "3#楼主体钢筋绑扎",
                "building_zone": "3#楼",
                "trade_name": "钢筋工",
                "remaining_man_days": 300,
                "remaining_calendar_days": 15,
                "is_critical_path": True,
            }
        ],
        observed_daily_headcount={"钢筋班": 12},
    )
    assert sched["summary"]["critical_delayed_tasks"] == 1
    assert sched["summary"]["max_projected_delay_days"] == 10.0
    assert sched["summary"]["total_additional_workers_needed"] == 8

    sim = simulate_site_event_impact(
        project_name="贵阳某医院建设工程",
        event_type="crew_mass_exit",
        affected_workers=21,
        duration_days=4,
        trade_name="外架工",
        dedicated_account_balance_cny=50000,
    )
    assert sim["normalized_trade_zh"] == "架子工"
    assert sim["four_dimensional_impact"]["safety"]["risk_level"] == "HIGH"
    assert sim["four_dimensional_impact"]["schedule"]["estimated_delay_days"] >= 2.0
    assert "进莫愁·工期与劳动力协同履约团" in sim["recommended_expert_teams"]


@pytest.mark.asyncio
async def test_g1_g4_aec_expert_hub_3d_filtering_install_and_ontology_mcp_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end HTTP verification of offline AEC Expert Hub, starter experts/teams, and Ontology MCP."""
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    # Guard: public octop.cloud market must NEVER be contacted!
    monkeypatch.setattr(
        "octop.api.routers.experts.list_market_experts",
        lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("octop.cloud market must never be called in AEC air-gapped mode")
        ),
    )

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        assert server.app_runtime is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # 1. Verify both ToolPlane skill plugins (incl. site-visa-claim-audit) and zeron-ontology-mcp tool plugin are active.
        plugins_resp = await client.get("/api/plugins", headers=admin_headers)
        assert plugins_resp.status_code == 200
        plugins_by_id = {p["id"]: p for p in plugins_resp.json()}
        for pid in (*BUNDLED_TOOLPLANE_PLUGIN_IDS, *BUNDLED_TOOL_PLUGIN_IDS):
            assert pid in plugins_by_id
            assert plugins_by_id[pid]["enabled"] is True
            assert plugins_by_id[pid]["loaded"] is True
        assert plugins_by_id["zeron-ontology-mcp"]["kind"] == "tool"
        assert plugins_by_id["site-visa-claim-audit"]["kind"] == "skill"

        # 2. Verify GET /api/experts contains ONLY the 18 AEC standalone experts (0% CVM/IT ops templates).
        experts_resp = await client.get("/api/experts", headers=admin_headers)
        assert experts_resp.status_code == 200
        expert_ids = [item["id"] for item in experts_resp.json()]
        assert len(expert_ids) == len(AEC_EXPERT_CATALOG) == 18
        assert "ops-engineer" not in expert_ids
        assert "tencent-cvm-ops" not in expert_ids

        # 3. Verify GET /api/experts/hub 3D filtering (domain x stage x perspective x keyword).
        hub_all = await client.get("/api/experts/hub", headers=admin_headers)
        assert hub_all.status_code == 200
        hub_body = hub_all.json()
        assert len(hub_body["items"]) == 18
        assert all(len(i.get("quick_prompts") or []) >= 1 for i in hub_body["items"])
        assert all((i.get("welcome_message") or {}).get("zh") for i in hub_body["items"])
        assert len(hub_body["taxonomy"]["domains"]) == 6
        assert len(hub_body["taxonomy"]["stages"]) == 5
        assert len(hub_body["taxonomy"]["perspectives"]) == 2

        hub_commercial = await client.get(
            "/api/experts/hub",
            params={"scene": "commercial_cost", "stage": "settlement", "perspective": "owner"},
            headers=admin_headers,
        )
        assert hub_commercial.status_code == 200
        comm_slugs = {item["slug"] for item in hub_commercial.json()["items"]}
        assert "visa-claim-auditor" in comm_slugs
        assert "site-log-synthesizer" not in comm_slugs  # contractor-only schedule expert

        hub_contractor_only = await client.get(
            "/api/experts/hub",
            params={"q": "施工日志", "scene": "schedule_delivery", "perspective": "contractor"},
            headers=admin_headers,
        )
        assert [i["slug"] for i in hub_contractor_only.json()["items"]] == ["site-log-synthesizer"]

        # 4. Detail & 1-click offline installation from /api/experts/hub/{slug}/install.
        detail_resp = await client.get(
            "/api/experts/hub/subcontract-settlement-auditor",
            headers=admin_headers,
        )
        assert detail_resp.status_code == 200
        assert "WageDisbursementBatch" in detail_resp.json()["aec_metadata"]["ontology_classes"]
        assert "SOUL" not in detail_resp.json()["label"]["zh"]
        assert len(detail_resp.json()["quick_prompts"]) >= 2

        create_user = await client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": "engineer_li", "password": "LiUser2026!", "role": "user"},
        )
        assert create_user.status_code == 201
        li_id = int(create_user.json()["id"])
        li_headers = await _login_header(client, "engineer_li", "LiUser2026!")

        # Newly logged-in site user immediately has 智能助手 (index 0) + 4 starter AEC experts + 3 flagship teams!
        li_agents = (await client.get("/api/agents", headers=li_headers)).json()
        assert li_agents[0]["agent_id"] == default_assistant_agent_id(li_id)
        li_agent_ids = {a["agent_id"] for a in li_agents}
        for starter_slug in AEC_STARTER_EXPERT_SLUGS:
            assert aec_expert_agent_id(li_id, starter_slug) in li_agent_ids

        li_teams = (await client.get("/api/teams", headers=li_headers)).json()
        li_team_ids = {t["agent_id"] for t in li_teams}
        assert {
            team_agent_id(li_id),
            suanmouchou_team_agent_id(li_id),
            anmouchou_team_agent_id(li_id),
            jinmouchou_team_agent_id(li_id),
        }.issubset(li_team_ids)

        # Install an additional expert from AEC Hub completely offline!
        install_resp = await client.post(
            "/api/experts/hub/subcontract-settlement-auditor/install",
            headers=li_headers,
            json={"name": "我的分包产值结算师"},
        )
        assert install_resp.status_code == 201, install_resp.text
        inst_body = install_resp.json()
        assert inst_body["market"]["source"] == "zeron-aec-hub"
        assert inst_body["name"] == "我的分包产值结算师"

        # 5. Verify Ontology REST & Standard MCP JSON-RPC 2.0 endpoints + Entity Graph user isolation.
        summary_resp = await client.get("/api/ext/ontology/summary", headers=li_headers)
        assert summary_resp.status_code == 200
        assert summary_resp.json()["quality_gate"]["passed"] is True

        ent_resp = await client.post(
            "/api/ext/ontology/entities",
            headers=li_headers,
            json={
                "project_id": "prj_site_01",
                "ontology_cls": "SiteWorker",
                "canonical_key": "worker_zhang_01",
                "display_name": "张建国",
                "payload": {"trade_name": "砌筑工", "person_type": "03"},
                "source_uri": "qxb://roster/202610",
            },
        )
        assert ent_resp.status_code == 200
        ent_uid = ent_resp.json()["entity_uid"]

        # Admin querying prj_site_01 does not see engineer_li's isolated personal entity graph.
        admin_graph = (
            await client.get(
                "/api/ext/ontology/entities",
                params={"project_id": "prj_site_01"},
                headers=admin_headers,
            )
        ).json()
        assert admin_graph["entity_count"] == 0

        li_graph = (
            await client.get(
                "/api/ext/ontology/entities",
                params={"project_id": "prj_site_01"},
                headers=li_headers,
            )
        ).json()
        assert li_graph["entity_count"] == 1
        assert li_graph["entities"][0]["entity_uid"] == ent_uid

        # Standard MCP JSON-RPC 2.0 Streamable HTTP check.
        mcp_init = await client.post(
            "/api/ext/ontology/mcp",
            headers=li_headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        assert mcp_init.status_code == 200
        assert mcp_init.json()["result"]["serverInfo"]["name"] == "zeron-ontology-mcp"
        assert "mcp-session-id" in mcp_init.headers

        mcp_tools = await client.post(
            "/api/ext/ontology/mcp",
            headers=li_headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        tool_names = {t["name"] for t in mcp_tools.json()["result"]["tools"]}
        assert {
            "ontology_resolve_concept",
            "ontology_bootstrap_schema",
            "ontology_validate_shacl",
            "ontology_audit_visa_attendance",
            "ontology_audit_safety_and_schedule",
            "ontology_simulate_impact",
            "ontology_entity_graph",
        } == tool_names

        # Verify 7th MCP tool ontology_entity_graph (upsert + user-isolated query).
        mcp_upsert = await client.post(
            "/api/ext/ontology/mcp",
            headers=li_headers,
            json={
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "ontology_entity_graph",
                    "arguments": {
                        "action": "upsert",
                        "project_id": "prj_mcp_graph",
                        "ontology_cls": "SiteVisaEvent",
                        "canonical_key": "QZ-MCP-GRAPH-01",
                        "display_name": "3#楼临时抽水签证",
                        "payload": {"claimed_workdays": 2.0, "trade_name": "普工"},
                    },
                },
            },
        )
        assert mcp_upsert.status_code == 200
        assert mcp_upsert.json()["result"]["isError"] is False

        mcp_query_li = await client.post(
            "/api/ext/ontology/mcp",
            headers=li_headers,
            json={
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "ontology_entity_graph",
                    "arguments": {"action": "query", "project_id": "prj_mcp_graph"},
                },
            },
        )
        li_mcp_sub = json.loads(mcp_query_li.json()["result"]["content"][0]["text"])
        assert li_mcp_sub["entity_count"] == 1

        mcp_query_admin = await client.post(
            "/api/ext/ontology/mcp",
            headers=admin_headers,
            json={
                "jsonrpc": "2.0",
                "id": 23,
                "method": "tools/call",
                "params": {
                    "name": "ontology_entity_graph",
                    "arguments": {"action": "query", "project_id": "prj_mcp_graph"},
                },
            },
        )
        admin_mcp_sub = json.loads(mcp_query_admin.json()["result"]["content"][0]["text"])
        assert admin_mcp_sub["entity_count"] == 0

        mcp_call = await client.post(
            "/api/ext/ontology/mcp",
            headers=li_headers,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "ontology_audit_visa_attendance",
                    "arguments": {
                        "project_name": "MCP接口联调工地",
                        "visa_claims": [
                            {
                                "visa_no": "QZ-MCP-01",
                                "visa_date": "2026-10-22",
                                "crew_name": "外架班",
                                "person_name": "孙无打卡",
                                "trade_name": "外架工",
                                "claimed_workdays": 1.0,
                                "claimed_unit_rate": 460,
                            }
                        ],
                        "attendance_records": [],
                    },
                },
            },
        )
        assert mcp_call.status_code == 200
        assert mcp_call.json()["result"]["isError"] is False
        call_payload = json.loads(mcp_call.json()["result"]["content"][0]["text"])
        assert call_payload["summary"]["total_deducted_workdays"] == 1.0

        # 6. OntoStudio Workbench, Generation-Certification Loop, Project Recommendations & Proactive SHACL Scan.
        cert_resp = await client.post(
            "/api/ext/ontology/certify",
            headers=li_headers,
            json={
                "cert_kind": "trade_alias_override",
                "target_key": "scaffolder",
                "status": "certified",
                "payload": {
                    "extra_aliases": ["悬挑外架工"],
                    "daily_wage_min": 340,
                    "daily_wage_max": 560,
                },
                "notes": "贵州省2026年架子工市场指导价认证",
            },
        )
        assert cert_resp.status_code == 200
        studio_resp = await client.get("/api/ext/ontology/studio", headers=li_headers)
        assert studio_resp.status_code == 200
        studio_body = studio_resp.json()
        assert studio_body["quality_gate"]["passed"] is True
        scaff_row = next(t for t in studio_body["bsdd_trades"] if t["trade_id"] == "scaffolder")
        assert scaff_row["daily_wage_max"] == 560.0
        assert "悬挑外架工" in scaff_row["aliases"]
        assert scaff_row["ontostudio_certified"] is True

        # Live Generation-Certification Loop verification: runtime resolve_trade & visa_audit MUST reflect
        # the newly certified alias and wage cap immediately without restarting the server!
        try:
            hot_tr = resolve_trade("悬挑外架工")
            assert hot_tr is not None
            assert hot_tr.name_zh == "架子工"
            assert hot_tr.daily_wage_max == 560.0

            hot_audit = audit_visa_claims_against_attendance(
                project_name="认证实时生效测试项目",
                visa_claims=[
                    {
                        "visa_no": "QZ-CERT-01",
                        "visa_date": "2026-10-25",
                        "crew_name": "悬挑外架班",
                        "person_name": "周架子",
                        "trade_name": "悬挑外架工",
                        "claimed_workdays": 1.0,
                        "claimed_unit_rate": 600,  # > old 500*1.15=575, <= certified 560*1.15=644
                    }
                ],
                attendance_records=[
                    {
                        "work_date": "2026-10-25",
                        "person_name": "周架子",
                        "crew_name": "悬挑外架班",
                        "person_type": "03",
                        "verified_workdays": 1.0,
                    }
                ],
            )
            assert hot_audit["items"][0]["normalized_trade_zh"] == "架子工"
            assert hot_audit["items"][0]["audit_status"] == "verified_consistent"
            assert hot_audit["summary"]["total_deducted_amount_cny"] == 0.0
        finally:
            clear_runtime_trade_overrides()

        # 6b. Real .xlsx multipart upload -> AutoOntology -> SHACL -> Entity Graph ingestion.
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.append(["签证单号", "用工日期", "楼栋部位", "所属班组", "工人姓名", "作业工种", "签证工天", "计日工单价"])
        ws.append(["QZ-XLSX-01", "2026-10-26", "3#楼主体", "外架班", "陈一", "外架工", 1.0, 460])
        ws.append(["QZ-XLSX-02", "2026-10-26", "3#楼主体", "砌筑班", "林二", "瓦工", 1.0, 410])
        xlsx_buf = io.BytesIO()
        wb.save(xlsx_buf)
        xlsx_bytes = xlsx_buf.getvalue()

        ingest_resp = await client.post(
            "/api/ext/ontology/ingest-file",
            headers=li_headers,
            files={
                "file": (
                    "3#楼10月零星签证台账.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"project_id": "prj_xlsx_01", "persist_entities": "true"},
        )
        assert ingest_resp.status_code == 200, ingest_resp.text
        ingest_body = ingest_resp.json()
        assert ingest_body["row_count"] == 2
        assert ingest_body["ingested_entities"] == 2
        assert ingest_body["bootstrap"]["inferred_ontology_class"] == "SiteVisaEvent"

        xlsx_graph = (
            await client.get(
                "/api/ext/ontology/entities",
                params={"project_id": "prj_xlsx_01", "ontology_cls": "SiteVisaEvent"},
                headers=li_headers,
            )
        ).json()
        assert xlsx_graph["entity_count"] == 2

        # 6c. Upgraded MVP user compatibility: simulate an existing user who already had user_aec_starter_v1=1
        #     and deleted one starter expert (safety-cert-inspector) plus had no jinmouchou-team yet.
        #     On next login/API call, jinmouchou-team MUST be provisioned once without recreating the deleted expert.
        deleted_expert_id = aec_expert_agent_id(li_id, "safety-cert-inspector")
        jm_id = jinmouchou_team_agent_id(li_id)
        await server.app_runtime.agent_registry.delete(deleted_expert_id)
        await server.app_runtime.agent_registry.delete(jm_id)
        PlatformStateRepo(server.services.db).set(f"user_aec_jinmouchou_v1:{li_id}", "0")
        _PROVISIONED_CACHE.clear()

        upgraded_teams = (await client.get("/api/teams", headers=li_headers)).json()
        assert jm_id in {t["agent_id"] for t in upgraded_teams}
        upgraded_agents = (await client.get("/api/agents", headers=li_headers)).json()
        assert deleted_expert_id not in {a["agent_id"] for a in upgraded_agents}

        # Project lifecycle stage persistence & smart expert recommendations.
        proj_resp = await client.post(
            "/api/ext/projects",
            headers=li_headers,
            json={"name": "贵阳二期主体施工项目"},
        )
        assert proj_resp.status_code == 200
        pid = proj_resp.json()["project"]["project_id"]
        lc_resp = await client.put(
            f"/api/ext/ontology/projects/{pid}/lifecycle",
            headers=li_headers,
            json={"lifecycle_stage": "settlement", "perspective": "owner"},
        )
        assert lc_resp.status_code == 200
        recs_resp = await client.get("/api/ext/ontology/projects/recommendations", headers=li_headers)
        assert recs_resp.status_code == 200
        rec_proj = next(p for p in recs_resp.json()["projects"] if p["project_id"] == pid)
        assert rec_proj["lifecycle_stage"] == "settlement"
        assert any(e["slug"] == "visa-claim-auditor" for e in rec_proj["recommended_experts"])

        # Seed a non-compliant special-trade worker entity and trigger on-demand proactive SHACL scan.
        await client.post(
            "/api/ext/ontology/entities",
            headers=li_headers,
            json={
                "project_id": pid,
                "ontology_cls": "SiteWorker",
                "canonical_key": "worker_uncert_01",
                "display_name": "高无证",
                "payload": {
                    "id_card": "520102199501018888",
                    "person_type": "03",
                    "trade_name": "外架工",
                    "attended_on_date": True,
                    "cert_no": "",
                },
            },
        )
        scan_resp = await client.post(
            "/api/ext/ontology/proactive-scan",
            headers=li_headers,
            json={"project_id": pid},
        )
        assert scan_resp.status_code == 200
        assert scan_resp.json()["scanned_projects"] == 1
        assert scan_resp.json()["total_violations"] >= 1


def test_g3_audit_visa_cli_reads_real_xlsx_and_csv_files(tmp_path: Path) -> None:
    """Verify site-visa-claim-audit CLI parses real .xlsx visa & .csv attendance files end-to-end."""
    visa_xlsx = tmp_path / "visa_claims.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["签证单号", "用工日期", "楼栋部位", "所属班组", "工人姓名", "作业工种", "签证工天", "计日工单价"])
    ws.append(["QZ-CLI-01", "2026-10-28", "2#楼", "砌筑班", "张实勤", "瓦工", 1.0, 400])
    ws.append(["QZ-CLI-02", "2026-10-28", "2#楼", "外架班", "李空挂", "外架工", 1.0, 450])
    wb.save(visa_xlsx)

    att_csv = tmp_path / "attendance.csv"
    att_csv.write_text(
        "考勤日期,工人姓名,所属班组,人员类别,核定工日\n2026-10-28,张实勤,砌筑班,03,1.0\n",
        encoding="utf-8-sig",
    )

    out_json = tmp_path / "result.json"
    out_md = tmp_path / "report.md"
    script_path = (
        Path(__file__).resolve().parents[2]
        / "plugins"
        / "site-visa-claim-audit"
        / "skills"
        / "site-visa-claim-audit"
        / "scripts"
        / "audit_visa.py"
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--project-name",
            "CLI实表联调项目",
            "--visa-file",
            str(visa_xlsx),
            "--attendance-file",
            str(att_csv),
            "--json",
            str(out_json),
            "--out",
            str(out_md),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    result = json.loads(out_json.read_text(encoding="utf-8"))
    assert result["summary"]["item_count"] == 2
    assert result["summary"]["total_approved_workdays"] == 1.0
    assert result["summary"]["total_deducted_workdays"] == 1.0
    assert result["summary"]["total_deducted_amount_cny"] == 450.0
    assert "CLI实表联调项目" in out_md.read_text(encoding="utf-8")
