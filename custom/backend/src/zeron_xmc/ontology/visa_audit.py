"""Commercial × Labor Cross-Domain Kinetic Engine: Site Visa & Daywork vs. Attendance Audit.

Audits subcontractor site visa claims (零星用工签证 / 设计变更返工计日工 / 停工窝工索赔)
against objective real-name biometric attendance, roster personType classification,
morning briefing visual headcounts, and buildingSMART bSDD trade daily rate bounds.
"""

from __future__ import annotations

import hashlib
from typing import Any

from zeron_xmc.ontology.loader import resolve_trade


def _norm_date(raw: Any) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def _fmt_date_zh(ymd: str) -> str:
    if len(ymd) == 8 and ymd.isdigit():
        return f"{ymd[:4]}年{int(ymd[4:6])}月{int(ymd[6:8])}日"
    return ymd or "待核实日期"


def _mask_id_card(raw_id: str) -> str:
    clean = (raw_id or "").strip()
    if len(clean) >= 14:
        return f"{clean[:4]}**********{clean[-4:]}"
    if len(clean) >= 6:
        return f"{clean[:2]}****{clean[-2:]}"
    return ""


def _worker_fingerprint(id_card: str, name: str, crew: str) -> str:
    seed = (id_card.strip().upper() or f"{name.strip()}::{crew.strip()}").encode("utf-8")
    return hashlib.sha256(seed).hexdigest()[:16]


def audit_visa_claims_against_attendance(
    *,
    project_name: str,
    visa_claims: list[dict[str, Any]],
    attendance_records: list[dict[str, Any]] | None = None,
    roster_records: list[dict[str, Any]] | None = None,
    morning_briefings: list[dict[str, Any]] | None = None,
    attendance_fetch_status: str = "success",
    max_workdays_per_person_day: float = 1.25,
    rate_tolerance_multiplier: float = 1.15,
    perspective: str = "dual",
) -> dict[str, Any]:
    """Cross-audit site visa / daywork claims against real-name attendance and bSDD trade caps.

    Strict Ontology Guarantees:
    1. Tri-state closed-world safety: when ``attendance_fetch_status != 'success'``,
       absence of attendance rows is classified as ``pending_attendance_evidence``
       (never falsely accused as ghost workers).
    2. Management separation: ``person_type == '01'`` (management/supervision) is
       excluded from labour daywork billing (100% man-day deduction recommended).
    3. Cross-visa duplicate billing detection: tracks cumulative approved man-days per
       worker per date across all submitted visa slips so the same worker cannot be
       billed twice on two different visa slips on the same day beyond ``max_workdays_per_person_day``.
    4. Crew-level aggregate cap: when a visa slip claims an unnamed crew batch (e.g.
       "外架班组 8 人"), caps approved man-days against that crew's verified labour
       attendance count (and morning briefing photo headcount when available).
    5. bSDD rate ceiling: compares claimed unit rate against contract rate or
       ``bsdd.daily_wage_max * rate_tolerance_multiplier``.
    """
    clean_project = (project_name or "").strip() or "未命名工程项目"
    att_status = (attendance_fetch_status or "success").strip().lower()
    att_complete = att_status == "success"

    # Index roster by ID card -> (name, crew) -> name.
    roster_by_id: dict[str, dict[str, Any]] = {}
    roster_by_name_crew: dict[tuple[str, str], dict[str, Any]] = {}
    roster_by_name: dict[str, list[dict[str, Any]]] = {}
    for r in roster_records or []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id_card") or "").strip().upper()
        rname = str(r.get("person_name") or r.get("name") or "").strip()
        rcrew = str(r.get("crew_name") or r.get("crew") or "").strip()
        if rid:
            roster_by_id[rid] = r
        if rname and rcrew:
            roster_by_name_crew[(rname, rcrew)] = r
        if rname:
            roster_by_name.setdefault(rname, []).append(r)

    def _resolve_roster(id_card: str, name: str, crew: str) -> tuple[dict[str, Any] | None, str]:
        if id_card and id_card in roster_by_id:
            return roster_by_id[id_card], "身份证精确匹配"
        if name and crew and (name, crew) in roster_by_name_crew:
            return roster_by_name_crew[(name, crew)], "姓名+班组匹配"
        candidates = roster_by_name.get(name, []) if name else []
        if len(candidates) == 1:
            return candidates[0], "按姓名匹配（班组待复核）"
        return None, "花名册未命中"

    # Index attendance by (date, id_card), (date, name, crew), (date, name), and crew-date labour totals.
    att_by_date_id: dict[tuple[str, str], float] = {}
    att_by_date_name_crew: dict[tuple[str, str, str], float] = {}
    att_by_date_name: dict[tuple[str, str], float] = {}
    crew_labour_headcount_by_date: dict[tuple[str, str], set[str]] = {}

    for att in attendance_records or []:
        if not isinstance(att, dict):
            continue
        dt = _norm_date(att.get("work_date") or att.get("date"))
        if not dt:
            continue
        aid = str(att.get("id_card") or "").strip().upper()
        aname = str(att.get("person_name") or att.get("name") or "").strip()
        acrew = str(att.get("crew_name") or att.get("crew") or "").strip()
        roster_hit, _ = _resolve_roster(aid, aname, acrew)
        p_type = str(
            att.get("person_type")
            or (roster_hit.get("person_type") if roster_hit else "")
            or "03"
        ).strip()
        # Only person_type == '03' counts as verified frontline labour attendance!
        if p_type != "03":
            continue
        days_val = float(att.get("verified_workdays") or att.get("workdays") or 1.0)
        if days_val <= 0:
            continue
        if aid:
            att_by_date_id[(dt, aid)] = att_by_date_id.get((dt, aid), 0.0) + days_val
        if aname and acrew:
            att_by_date_name_crew[(dt, aname, acrew)] = (
                att_by_date_name_crew.get((dt, aname, acrew), 0.0) + days_val
            )
        if aname:
            att_by_date_name[(dt, aname)] = att_by_date_name.get((dt, aname), 0.0) + days_val
        if acrew:
            fp = _worker_fingerprint(aid, aname, acrew)
            crew_labour_headcount_by_date.setdefault((dt, acrew), set()).add(fp)

    # Index optional morning briefing visual photo headcounts by (date, crew).
    briefing_visual_by_date_crew: dict[tuple[str, str], int] = {}
    for br in morning_briefings or []:
        if not isinstance(br, dict):
            continue
        b_dt = _norm_date(br.get("briefing_date") or br.get("date"))
        b_crew = str(br.get("crew_name") or br.get("crew") or "").strip()
        v_cnt = br.get("visual_photo_headcount")
        if b_dt and b_crew and v_cnt is not None:
            briefing_visual_by_date_crew[(b_dt, b_crew)] = int(v_cnt)

    # Track cumulative approved man-days per worker-date and per crew-date across multiple visa slips.
    consumed_worker_date: dict[tuple[str, str], float] = {}
    consumed_crew_date: dict[tuple[str, str], float] = {}

    audited_items: list[dict[str, Any]] = []
    total_claimed_days = 0.0
    total_approved_days = 0.0
    total_claimed_cny = 0.0
    total_approved_cny = 0.0
    status_counts: dict[str, int] = {}

    for idx, claim in enumerate(visa_claims):
        visa_no = str(claim.get("visa_no") or f"VISA-{idx + 1:03d}").strip()
        visa_dt = _norm_date(claim.get("visa_date") or claim.get("date"))
        reason = str(claim.get("visa_reason") or claim.get("reason") or "零星用工签证").strip()
        zone = str(claim.get("building_zone") or claim.get("zone") or "现场作业面").strip()
        crew = str(claim.get("crew_name") or claim.get("crew") or "").strip()
        raw_id = str(claim.get("id_card") or "").strip().upper()
        name = str(claim.get("person_name") or claim.get("name") or "").strip()
        claimed_days = max(0.0, float(claim.get("claimed_workdays") or 0.0))

        roster_row, match_tier = _resolve_roster(raw_id, name, crew)
        person_type = str(
            claim.get("person_type")
            or (roster_row.get("person_type") if roster_row else "")
            or "03"
        ).strip()
        raw_trade = str(
            claim.get("trade_name")
            or (roster_row.get("trade_name") if roster_row else "")
            or ""
        ).strip()
        trade_entry = resolve_trade(raw_trade)

        # Determine claimed & benchmark unit rate.
        default_guide_max = trade_entry.daily_wage_max if trade_entry is not None else 350.0
        claimed_rate_raw = claim.get("claimed_unit_rate")
        claimed_rate = (
            float(claimed_rate_raw)
            if claimed_rate_raw is not None and float(claimed_rate_raw) > 0
            else default_guide_max
        )
        contract_rate_raw = claim.get("contract_unit_rate") or (
            roster_row.get("agreed_daily_rate") if roster_row else None
        )
        rate_cap = (
            float(contract_rate_raw)
            if contract_rate_raw is not None and float(contract_rate_raw) > 0
            else round(default_guide_max * rate_tolerance_multiplier, 2)
        )
        claimed_amount = (
            float(claim["claimed_amount_cny"])
            if claim.get("claimed_amount_cny") is not None
            else round(claimed_days * claimed_rate, 2)
        )

        tags: list[str] = []
        if trade_entry is None or trade_entry.ambiguous_requires_review:
            tags.append("工种待对照合同复核")

        # Decision tree for man-days & audit status.
        if not att_complete:
            audit_status = "pending_attendance_evidence"
            status_label_zh = "考勤资料待核实"
            approved_days = claimed_days
            approved_rate = min(claimed_rate, rate_cap)
            finding_zh = (
                f"{_fmt_date_zh(visa_dt)}考勤记录暂未完整取得，暂按申报工日保留待核，不得直接视作缺勤或虚报。"
            )
        elif person_type != "03":
            audit_status = "management_disguised_as_labour"
            status_label_zh = "管理岗混充计日工（建议核减）"
            approved_days = 0.0
            approved_rate = 0.0
            finding_zh = (
                f"申报人员「{name or '未具名'}」在实名制台账中属管理/监理岗位，相关费用已含于综合管理费，建议全额审减计日工。"
            )
        elif name or raw_id:
            # Named worker cross-audit against biometric attendance.
            worker_fp = _worker_fingerprint(
                raw_id or str((roster_row or {}).get("id_card") or ""),
                name,
                crew,
            )
            verified_att = 0.0
            att_join_note = match_tier
            if raw_id and (visa_dt, raw_id) in att_by_date_id:
                verified_att = att_by_date_id[(visa_dt, raw_id)]
            elif name and crew and (visa_dt, name, crew) in att_by_date_name_crew:
                verified_att = att_by_date_name_crew[(visa_dt, name, crew)]
            elif name and (visa_dt, name) in att_by_date_name:
                verified_att = att_by_date_name[(visa_dt, name)]
                if crew:
                    tags.append("按姓名匹配考勤（班组不一致需复核）")
                    att_join_note = "按姓名跨班组匹配"

            if verified_att <= 0:
                audit_status = "ghost_worker_suspected"
                status_label_zh = "无当日实名考勤支撑（疑似空挂）"
                approved_days = 0.0
                approved_rate = min(claimed_rate, rate_cap)
                finding_zh = (
                    f"人员「{name}」于{_fmt_date_zh(visa_dt)}在实名制门禁流水中无打卡记录，建议项目核实旁站证据并审减。"
                )
            else:
                already_used = consumed_worker_date.get((visa_dt, worker_fp), 0.0)
                person_cap = min(max_workdays_per_person_day, verified_att * max_workdays_per_person_day)
                remaining_cap = max(0.0, round(person_cap - already_used, 4))
                approved_days = round(min(claimed_days, remaining_cap), 2)
                consumed_worker_date[(visa_dt, worker_fp)] = round(already_used + approved_days, 4)
                if crew:
                    consumed_crew_date[(visa_dt, crew)] = round(
                        consumed_crew_date.get((visa_dt, crew), 0.0) + approved_days,
                        4,
                    )
                approved_rate = min(claimed_rate, rate_cap)
                if approved_days < claimed_days:
                    if already_used > 0:
                        audit_status = "duplicate_cross_visa_claim"
                        status_label_zh = "跨签证单重复计工（建议审减）"
                        tags.append("同日多单重复申报")
                        finding_zh = (
                            f"人员「{name}」于{_fmt_date_zh(visa_dt)}在其他签证单已计取 {already_used:.2f} 工日，"
                            f"超出单日可核定上限，本单建议审减 {claimed_days - approved_days:.2f} 工日。"
                        )
                    else:
                        audit_status = "workdays_overclaimed"
                        status_label_zh = "申报工日超在岗上限（建议审减）"
                        finding_zh = (
                            f"人员「{name}」当日实名打卡在岗，但单日申报 {claimed_days:.2f} 工日超出合理折算上限 {person_cap:.2f} 工日。"
                        )
                elif claimed_rate > rate_cap:
                    audit_status = "unit_rate_exceeds_cap"
                    status_label_zh = "工日单价超指导上限（建议审减单价）"
                    finding_zh = (
                        f"人员「{name}」在岗考勤核对一致，但申报单价 {claimed_rate:.2f} 元/工日高于核定上限 {rate_cap:.2f} 元/工日。"
                    )
                else:
                    audit_status = "verified_consistent"
                    status_label_zh = "考勤与单价核对一致"
                    finding_zh = f"人员「{name}」当日实名打卡与工种单价区间核对一致（{att_join_note}）。"
        else:
            # Crew-level batch visa claim (no individual worker name supplied).
            crew_att_count = float(len(crew_labour_headcount_by_date.get((visa_dt, crew), set())))
            visual_cnt = briefing_visual_by_date_crew.get((visa_dt, crew))
            effective_crew_headcount = crew_att_count
            if visual_cnt is not None and visual_cnt < effective_crew_headcount:
                effective_crew_headcount = float(visual_cnt)
                tags.append(f"结合晨会合照视觉核点({visual_cnt}人)交叉卡控")

            already_crew_used = consumed_crew_date.get((visa_dt, crew), 0.0)
            crew_cap = round(effective_crew_headcount * max_workdays_per_person_day, 2)
            remaining_crew_cap = max(0.0, round(crew_cap - already_crew_used, 2))
            approved_days = round(min(claimed_days, remaining_crew_cap), 2)
            if crew:
                consumed_crew_date[(visa_dt, crew)] = round(already_crew_used + approved_days, 4)
            approved_rate = min(claimed_rate, rate_cap)

            if effective_crew_headcount <= 0:
                audit_status = "ghost_worker_suspected"
                status_label_zh = "班组当日无实名考勤记录（建议审减）"
                finding_zh = (
                    f"班组「{crew or '未填班组'}」于{_fmt_date_zh(visa_dt)}无劳务人员实名打卡记录，且签证未附实名人员明细。"
                )
            elif approved_days < claimed_days:
                audit_status = "workdays_overclaimed"
                status_label_zh = "班组批量签证超当日在岗人数上限"
                finding_zh = (
                    f"班组「{crew}」当日实名在岗核定基数 {effective_crew_headcount:.0f} 人（上限 {crew_cap:.2f} 工日），"
                    f"批量申报 {claimed_days:.2f} 工日超出在岗承载上限。"
                )
            elif claimed_rate > rate_cap:
                audit_status = "unit_rate_exceeds_cap"
                status_label_zh = "工日单价超指导上限（建议审减单价）"
                finding_zh = (
                    f"班组「{crew}」在岗人数可覆盖申报工日，但单价 {claimed_rate:.2f} 元/工日高于核定上限 {rate_cap:.2f} 元/工日。"
                )
            else:
                audit_status = "verified_consistent"
                status_label_zh = "班组在岗基数与单价核对一致"
                tags.append("建议补附具体实名作业人员清单")
                finding_zh = f"班组「{crew}」当日在岗人数可覆盖申报工日，建议归档时补齐具体作业人员名单。"

        approved_amount = round(approved_days * approved_rate, 2)
        deducted_days = round(max(0.0, claimed_days - approved_days), 2)
        deducted_amount = round(max(0.0, claimed_amount - approved_amount), 2)

        total_claimed_days += claimed_days
        total_approved_days += approved_days
        total_claimed_cny += claimed_amount
        total_approved_cny += approved_amount
        status_counts[audit_status] = status_counts.get(audit_status, 0) + 1

        audited_items.append(
            {
                "visa_no": visa_no,
                "visa_date": visa_dt,
                "building_zone": zone,
                "visa_reason": reason,
                "crew_name": crew or "待确认班组",
                "person_name": name or "（班组汇总申报）",
                "id_card_masked": _mask_id_card(raw_id),
                "person_type": person_type,
                "raw_trade": raw_trade or "未填",
                "normalized_trade_zh": trade_entry.name_zh if trade_entry else "未匹配·需人工",
                "bsdd_uri": trade_entry.bsdd_uri if trade_entry else None,
                "claimed_workdays": round(claimed_days, 2),
                "approved_workdays": approved_days,
                "deducted_workdays": deducted_days,
                "claimed_unit_rate": round(claimed_rate, 2),
                "approved_unit_rate": round(approved_rate, 2),
                "claimed_amount_cny": round(claimed_amount, 2),
                "approved_amount_cny": approved_amount,
                "deducted_amount_cny": deducted_amount,
                "audit_status": audit_status,
                "status_label_zh": status_label_zh,
                "tags": tags,
                "finding_zh": finding_zh,
            }
        )

    total_deducted_days = round(max(0.0, total_claimed_days - total_approved_days), 2)
    total_deducted_cny = round(max(0.0, total_claimed_cny - total_approved_cny), 2)
    deduction_rate_pct = (
        round((total_deducted_cny / total_claimed_cny) * 100.0, 2) if total_claimed_cny > 0 else 0.0
    )

    summary = {
        "project_name": clean_project,
        "attendance_fetch_status": att_status,
        "perspective": perspective,
        "item_count": len(audited_items),
        "total_claimed_workdays": round(total_claimed_days, 2),
        "total_approved_workdays": round(total_approved_days, 2),
        "total_deducted_workdays": total_deducted_days,
        "total_claimed_amount_cny": round(total_claimed_cny, 2),
        "total_approved_amount_cny": round(total_approved_cny, 2),
        "total_deducted_amount_cny": total_deducted_cny,
        "recommended_deduction_rate_pct": deduction_rate_pct,
        "status_breakdown": status_counts,
    }

    report_md = _render_business_markdown_report(summary=summary, items=audited_items)
    return {
        "summary": summary,
        "items": audited_items,
        "report_markdown": report_md,
    }


def _render_business_markdown_report(
    *,
    summary: dict[str, Any],
    items: list[dict[str, Any]],
) -> str:
    """Render an owner/contractor-ready business audit report (zero technical jargon)."""
    lines: list[str] = [
        f"# 薪莫愁 · 现场签证与零星用工考勤穿透核查报告（{summary['project_name']}）",
        "",
        "## 一、核查结论总览",
        (
            f"- **申报签证条目**：共 {summary['item_count']} 项，合计申报用工 **{summary['total_claimed_workdays']:.2f} 工日**，"
            f"申报金额 **{summary['total_claimed_amount_cny']:,.2f} 元**。"
        ),
        (
            f"- **考勤与单价穿透核定**：建议核定 **{summary['total_approved_workdays']:.2f} 工日**，"
            f"建议核定金额 **{summary['total_approved_amount_cny']:,.2f} 元**；"
            f"建议关注并审减 **{summary['total_deducted_workdays']:.2f} 工日**，"
            f"审减预估金额 **{summary['total_deducted_amount_cny']:,.2f} 元**（审减率 **{summary['recommended_deduction_rate_pct']:.2f}%**）。"
        ),
    ]
    if summary["attendance_fetch_status"] != "success":
        lines.append(
            "- **资料完整度说明**：部分统计日期的实名制考勤资料暂未完整取得，对应条目已单列为「考勤资料待核实」，建议补齐门禁记录后再作终审结算。"
        )

    lines.extend(
        [
            "",
            "## 二、逐项穿透比对明细",
            "",
            "| 签证单号 | 作业日期 | 部位/事由 | 班组/人员 | 标准工种 | 申报工日 | 建议核定工日 | 申报金额(元) | 建议审减(元) | 核查状态与事实依据 |",
            "|---|---|---|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for it in items:
        who = f"{it['crew_name']} / {it['person_name']}"
        lines.append(
            f"| {it['visa_no']} | {_fmt_date_zh(it['visa_date'])} | {it['building_zone']}·{it['visa_reason']} "
            f"| {who} | {it['normalized_trade_zh']} | {it['claimed_workdays']:.2f} | {it['approved_workdays']:.2f} "
            f"| {it['claimed_amount_cny']:,.2f} | {it['deducted_amount_cny']:,.2f} | {it['status_label_zh']}：{it['finding_zh']} |"
        )

    lines.extend(
        [
            "",
            "## 三、管理建议（建设单位与施工总包协同口径）",
            "1. **严控不在场与跨单重复计工**：对当日实名制门禁无打卡记录或同一人员跨多张签证单重复申报的条目，请分包班组提供监理当日旁站签认影像或书面说明，无法佐证的建议按实审减。",
            "2. **剥离管理岗位与规范工种单价**：零星计日工签证仅计取一线实际施工作业工人，项目管理及监理人员不得混入；超出合同约定或住建指导单价上限的工种单价建议按约核减。",
            "3. **落实‘当日发生、当日实名签认’**：后续现场零星用工及停工窝工签证，建议同步附具当日班组实名打卡名单与晨会现场照片，实现商务结算与劳资实名专户发放数据同源闭环。",
            "",
            "> 注：本报告审减金额为基于实名制考勤记录与建筑工种指导单价区间的穿透核查预警测算，最终结算金额以甲乙双方合同约定及经签认的完整结算资料为准。",
        ]
    )
    return "\n".join(lines)
