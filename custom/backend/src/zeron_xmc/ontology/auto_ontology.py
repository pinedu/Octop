"""AutoOntology engine: automated schema & endpoint semantic bootstrapping.

Follows NVIDIA AutoOntology's Generation-Certification paradigm:
1. Inspects heterogeneous construction tables (Excel/CSV headers + sample rows)
   or live-site API endpoint contracts (e.g. ``livesite-bridge`` / ``qxb`` MCP).
2. Automatically infers target DiCon/AEC Ontology entity classes, canonical property
   bindings, primary/composite join keys, and bSDD trade normalizations.
3. Marks inferred mappings with confidence scores and certification status so
   domain experts or SHACL gates verify before production settlement/compliance runs.
"""

from __future__ import annotations

import re
from typing import Any

from zeron_xmc.ontology.loader import resolve_trade

_CLEAN_COL_RE = re.compile(r"[\s_\-./（）()【】\[\]:：]+")


def _norm_col(name: str) -> str:
    return _CLEAN_COL_RE.sub("", (name or "").strip().lower())


# Canonical property lexicon mapping heterogeneous field names -> ontology property IDs.
_PROPERTY_SYNONYMS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "project_id",
        "xmc:projectId",
        ("projectid", "prj_id", "项目id", "工程id", "platformprojectid"),
    ),
    (
        "project_code",
        "xmc:projectCode",
        ("projectcode", "projectno", "项目编号", "工程编号", "合同编号", "备案编号"),
    ),
    (
        "project_name",
        "xmc:projectFullName",
        ("projectname", "fullname", "项目名称", "项目全称", "工程名称"),
    ),
    (
        "id_card",
        "xmc:idCardAnchor",
        ("idcard", "idcardno", "zjhm", "证件号码", "身份证", "身份证号", "身份证号码"),
    ),
    (
        "person_name",
        "xmc:personName",
        ("personname", "workername", "name", "xm", "姓名", "工人姓名", "人员姓名", "申报人员"),
    ),
    (
        "person_type",
        "xmc:personType",
        ("persontype", "rylb", "type", "人员类型", "岗位类别", "人员性质"),
    ),
    (
        "crew_name",
        "xmc:crewName",
        ("crewname", "teamname", "groupname", "bzmc", "班组", "班组名称", "施工班组", "所属班组"),
    ),
    (
        "subcontractor_name",
        "xmc:subcontractorName",
        ("subcontractor", "corpname", "companyname", "分包单位", "劳务公司", "参建单位", "所属企业"),
    ),
    (
        "trade_name",
        "bsdd:tradeClassification",
        ("tradename", "worktype", "gz", "jobtype", "工种", "工种名称", "作业工种"),
    ),
    (
        "work_date",
        "xmc:workDate",
        ("workdate", "attendancedate", "clockdate", "打卡日期", "考勤日期", "出勤日期"),
    ),
    (
        "verified_workdays",
        "xmc:verifiedWorkdays",
        ("attendancedays", "workdays", "presentdays", "考勤天数", "出勤天数", "实勤工日", "打卡天数"),
    ),
    (
        "actual_paid_cny",
        "xmc:actualPaidCny",
        ("actualpay", "actualpaid", "netpay", "sfje", "实发", "实付", "实发金额", "实发工资", "代发金额"),
    ),
    (
        "target_month",
        "xmc:targetMonth",
        ("targetmonth", "paymonth", "yyyymm", "发放月份", "工资月份", "考勤月份", "统计月份"),
    ),
    (
        "visa_no",
        "xmc:visaNo",
        ("visano", "visacode", "claimno", "签证单号", "签证编号", "零星单号", "索赔单号"),
    ),
    (
        "visa_date",
        "xmc:visaDate",
        ("visadate", "claimdate", "occurdate", "签证日期", "用工日期", "发生日期", "窝工日期"),
    ),
    (
        "claimed_workdays",
        "xmc:claimedWorkdays",
        ("claimeddays", "claimedworkdays", "visadays", "申报工日", "签证工日", "签证工天", "计日工天", "窝工工日"),
    ),
    (
        "claimed_unit_rate",
        "xmc:claimedUnitRate",
        ("claimedrate", "unitrate", "dayrate", "签证单价", "申报单价", "计日工单价", "综合工日单价"),
    ),
    (
        "claimed_amount_cny",
        "xmc:claimedAmountCny",
        ("claimedamount", "visaamount", "签证金额", "申报金额", "合价", "申请金额"),
    ),
    (
        "building_zone",
        "xmc:zoneCode",
        ("building", "zone", "zonecode", "location", "楼栋", "栋号", "施工部位", "作业部位"),
    ),
    (
        "cert_no",
        "xmc:certNo",
        ("certno", "certificateno", "特种证号", "证书编号", "操作证号"),
    ),
    (
        "cert_expiry_date",
        "xmc:expiryDate",
        ("expirydate", "validuntil", "certenddate", "有效期至", "证书到期日", "复审日期"),
    ),
    (
        "entry_date",
        "xmc:entryDate",
        ("entrydate", "begindate", "indate", "进场日期", "进场时间", "入职日期"),
    ),
    (
        "exit_date",
        "xmc:exitDate",
        ("exitdate", "leavedate", "enddate", "退场日期", "离场时间", "离职日期"),
    ),
)

# Signature profiles scoring which Ontology Class a table/endpoint represents.
_CLASS_SIGNATURES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "SiteVisaEvent",
        ("visa_no", "claimed_workdays", "visa_date", "claimed_unit_rate", "claimed_amount_cny"),
        ("visa", "claim", "签证", "点工", "计日工", "窝工"),
    ),
    (
        "WageDisbursementBatch",
        ("actual_paid_cny", "target_month", "id_card", "person_name"),
        ("wage", "payroll", "salary", "工资", "代发", "专户"),
    ),
    (
        "SpecialOperationCert",
        ("cert_no", "cert_expiry_date", "trade_name", "person_name"),
        ("cert", "special", "特种", "证书", "操作证"),
    ),
    (
        "AttendanceRecord",
        ("work_date", "verified_workdays", "person_name", "crew_name"),
        ("attendance", "clock", "checkin", "考勤", "打卡", "出勤"),
    ),
    (
        "EntryExitEvent",
        ("entry_date", "exit_date", "person_name", "id_card"),
        ("entry", "exit", "leave", "进场", "退场", "离场"),
    ),
    (
        "SiteWorker",
        ("id_card", "person_name", "trade_name", "crew_name", "person_type"),
        ("worker", "person", "roster", "花名册", "人员", "实名制"),
    ),
    (
        "ConstructionProject",
        ("project_id", "project_code", "project_name"),
        ("project", "rrs/project", "项目", "工程概况"),
    ),
)


def _match_column_to_property(col_name: str) -> tuple[str, str, float] | None:
    norm = _norm_col(col_name)
    if not norm:
        return None
    for canonical_field, onto_uri, aliases in _PROPERTY_SYNONYMS:
        if norm == _norm_col(canonical_field):
            return canonical_field, onto_uri, 1.0
        for alias in aliases:
            na = _norm_col(alias)
            if norm == na:
                return canonical_field, onto_uri, 0.98
            if len(na) >= 3 and (na in norm or norm in na):
                return canonical_field, onto_uri, 0.82
    return None


def bootstrap_schema_to_ontology(
    *,
    source_name: str,
    columns: list[str],
    sample_rows: list[dict[str, Any]] | None = None,
    endpoint_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Infer AEC Ontology class, property mappings, join strategy & bSDD trade normalizations."""
    property_mappings: list[dict[str, Any]] = []
    unmapped_columns: list[str] = []
    mapped_fields: set[str] = set()
    col_by_canonical: dict[str, str] = {}

    for col in columns:
        hit = _match_column_to_property(col)
        if hit is None:
            unmapped_columns.append(col)
            continue
        canonical_field, onto_uri, conf = hit
        mapped_fields.add(canonical_field)
        col_by_canonical.setdefault(canonical_field, col)
        property_mappings.append(
            {
                "source_column": col,
                "canonical_field": canonical_field,
                "ontology_property": onto_uri,
                "confidence": conf,
            }
        )

    # Infer primary Ontology Class from mapped property signatures + source_name hints.
    norm_src = (source_name or "").lower()
    best_class = "SiteWorker"
    best_score = -1.0
    for cls_id, sig_fields, keywords in _CLASS_SIGNATURES:
        overlap = len(mapped_fields & set(sig_fields))
        kw_bonus = sum(0.8 for kw in keywords if kw in norm_src)
        score = overlap * 1.5 + kw_bonus
        if score > best_score:
            best_score = score
            best_class = cls_id

    # Determine entity resolution & cross-table join key strategy.
    if "id_card" in mapped_fields:
        join_strategy = {
            "tier": "strong_primary_anchor",
            "keys": ["id_card"],
            "note_zh": "检测到身份证唯一锚点，可直接与实名制花名册、工资专户及特种证主档精确对齐。",
        }
    elif {"person_name", "crew_name"}.issubset(mapped_fields):
        join_strategy = {
            "tier": "composite_crew_anchor",
            "keys": ["person_name", "crew_name"],
            "note_zh": "未含身份证列，自动启用 (姓名, 班组) 二元组关联，跨班组同名或转班人员将自动打标待复核。",
        }
    elif "person_name" in mapped_fields:
        join_strategy = {
            "tier": "degraded_name_only",
            "keys": ["person_name"],
            "note_zh": "仅含姓名列（缺失身份证与班组），关联置信度降级，重名记录须人工确认。",
        }
    else:
        join_strategy = {
            "tier": "aggregate_entity_only",
            "keys": sorted(mapped_fields & {"project_id", "project_code", "crew_name", "visa_no"}),
            "note_zh": "属于项目/班组/单据级汇总表，按项目或单据主键聚合核验。",
        }

    # Inspect sample_rows to normalize trade aliases via bSDD dictionary.
    trade_previews: list[dict[str, Any]] = []
    trade_col = col_by_canonical.get("trade_name")
    if trade_col and sample_rows:
        seen_raw_trades: set[str] = set()
        for row in sample_rows[:30]:
            raw_val = str(row.get(trade_col) or "").strip()
            if not raw_val or raw_val in seen_raw_trades:
                continue
            seen_raw_trades.add(raw_val)
            resolved = resolve_trade(raw_val)
            if resolved is not None:
                trade_previews.append(
                    {
                        "raw_trade": raw_val,
                        "normalized_trade_zh": resolved.name_zh,
                        "bsdd_uri": resolved.bsdd_uri,
                        "requires_special_cert": resolved.requires_special_cert,
                        "daily_wage_range_cny": [resolved.daily_wage_min, resolved.daily_wage_max],
                        "ambiguous_requires_review": resolved.ambiguous_requires_review,
                    }
                )
            else:
                trade_previews.append(
                    {
                        "raw_trade": raw_val,
                        "normalized_trade_zh": None,
                        "bsdd_uri": None,
                        "requires_special_cert": False,
                        "daily_wage_range_cny": None,
                        "ambiguous_requires_review": True,
                    }
                )

    # Also classify live-site API endpoints if provided (e.g. livesite-bridge 361 endpoints).
    endpoint_classifications: list[dict[str, Any]] = []
    for ep in endpoint_paths or []:
        ep_low = ep.lower()
        ep_cls = "ConstructionProject"
        for cls_id, _sig_fields, keywords in _CLASS_SIGNATURES:
            if any(kw in ep_low for kw in keywords):
                ep_cls = cls_id
                break
        endpoint_classifications.append({"endpoint": ep, "inferred_ontology_class": ep_cls})

    coverage_ratio = (len(property_mappings) / len(columns)) if columns else 1.0
    certification_state = (
        "certified_ready"
        if coverage_ratio >= 0.75 and best_score >= 2.0
        else "draft_requires_ontostudio_review"
    )

    return {
        "source_name": source_name,
        "inferred_ontology_class": best_class,
        "class_confidence": round(min(1.0, max(0.35, best_score / 6.0)), 2),
        "certification_state": certification_state,
        "column_coverage_ratio": round(coverage_ratio, 3),
        "property_mappings": property_mappings,
        "unmapped_columns": unmapped_columns,
        "join_strategy": join_strategy,
        "bsdd_trade_previews": trade_previews,
        "endpoint_classifications": endpoint_classifications,
    }
