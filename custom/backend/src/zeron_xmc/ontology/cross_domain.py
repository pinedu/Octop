"""Cross-Domain Kinetic Engines: HSE Cert & Briefing Audit, Schedule-Workforce Coupling & 4D Impact Simulation."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from zeron_xmc.ontology.loader import resolve_trade


def _norm_date(raw: Any) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def _days_between(start_ymd: str, end_ymd: str) -> int | None:
    if len(start_ymd) != 8 or len(end_ymd) != 8:
        return None
    try:
        d1 = datetime.strptime(start_ymd, "%Y%m%d")
        d2 = datetime.strptime(end_ymd, "%Y%m%d")
    except ValueError:
        return None
    return (d2 - d1).days


def audit_special_cert_and_briefing(
    *,
    project_name: str,
    target_date: str,
    attendance_records: list[dict[str, Any]],
    certificates: list[dict[str, Any]] | None = None,
    morning_briefings: list[dict[str, Any]] | None = None,
    fetch_status: str = "success",
    expiring_warning_days: int = 30,
) -> dict[str, Any]:
    """HSE x Labor cross-audit: special-operation cert compliance & morning briefing visual coverage."""
    clean_proj = (project_name or "").strip() or "未命名工程项目"
    clean_date = _norm_date(target_date)
    status_low = (fetch_status or "success").strip().lower()

    if status_low != "success":
        return {
            "summary": {
                "project_name": clean_proj,
                "target_date": clean_date,
                "fetch_status": status_low,
                "special_workers_checked": 0,
                "violation_count": 0,
                "expiring_soon_count": 0,
                "briefing_gap_count": 0,
                "overall_status": "pending_verification",
            },
            "cert_findings": [],
            "briefing_findings": [],
            "report_markdown": (
                f"# 薪莫愁 · 特种作业人证合一与晨会安全核查报告（{clean_proj}）\n\n"
                "- **资料完整度说明**：目标日期实名制考勤或特种证资料暂未完整取得，当前结论标记为「暂未取得相关资料，建议项目核实」，不将缺失记录误判为无证或零违章。"
            ),
        }

    # Index certificates by id_card -> person_name.
    cert_by_id: dict[str, list[dict[str, Any]]] = {}
    cert_by_name: dict[str, list[dict[str, Any]]] = {}
    for cert in certificates or []:
        if not isinstance(cert, dict):
            continue
        cid = str(cert.get("id_card") or "").strip().upper()
        cname = str(cert.get("person_name") or cert.get("name") or "").strip()
        if cid:
            cert_by_id.setdefault(cid, []).append(cert)
        if cname:
            cert_by_name.setdefault(cname, []).append(cert)

    cert_findings: list[dict[str, Any]] = []
    crew_att_counts: dict[str, set[str]] = {}
    checked_special = 0
    violations = 0
    expiring_soon = 0

    for idx, att in enumerate(attendance_records or []):
        if not isinstance(att, dict):
            continue
        p_type = str(att.get("person_type") or "03").strip()
        if p_type != "03":
            continue
        dt = _norm_date(att.get("work_date") or att.get("date")) or clean_date
        if clean_date and dt and dt != clean_date:
            continue
        aid = str(att.get("id_card") or "").strip().upper()
        name = str(att.get("person_name") or att.get("name") or f"工人_{idx + 1}").strip()
        crew = str(att.get("crew_name") or att.get("crew") or "未分配班组").strip()
        crew_att_counts.setdefault(crew, set()).add(aid or f"{name}::{crew}")

        raw_trade = str(att.get("trade_name") or att.get("trade") or "").strip()
        trade = resolve_trade(raw_trade)
        if trade is None or not trade.requires_special_cert:
            continue
        checked_special += 1

        worker_certs = (cert_by_id.get(aid) if aid else None) or cert_by_name.get(name) or []
        inline_cert_no = str(att.get("cert_no") or "").strip()
        if inline_cert_no and not worker_certs:
            worker_certs = [
                {
                    "cert_no": inline_cert_no,
                    "expiry_date": att.get("cert_expiry_date") or att.get("expiry_date") or "",
                }
            ]

        if not worker_certs:
            violations += 1
            cert_findings.append(
                {
                    "person_name": name,
                    "crew_name": crew,
                    "normalized_trade_zh": trade.name_zh,
                    "bsdd_uri": trade.bsdd_uri,
                    "status": "missing_special_cert",
                    "severity": "Violation",
                    "detail_zh": f"特种作业人员「{name}」（{trade.name_zh}）当日实名进场打卡，但台账未匹配到有效特种作业操作证，建议立即核实并暂停高危作业。",
                }
            )
            continue

        # Check latest expiry among matched certificates.
        best_expiry = ""
        best_cert_no = ""
        for c in worker_certs:
            exp = _norm_date(c.get("expiry_date") or c.get("cert_expiry_date"))
            if exp >= best_expiry:
                best_expiry = exp
                best_cert_no = str(c.get("cert_no") or "")

        diff_days = _days_between(clean_date or dt, best_expiry) if (clean_date or dt) and best_expiry else None
        if diff_days is not None and diff_days < 0:
            violations += 1
            cert_findings.append(
                {
                    "person_name": name,
                    "crew_name": crew,
                    "normalized_trade_zh": trade.name_zh,
                    "bsdd_uri": trade.bsdd_uri,
                    "cert_no": best_cert_no,
                    "expiry_date": best_expiry,
                    "status": "expired_special_cert",
                    "severity": "Violation",
                    "detail_zh": f"特种作业人员「{name}」（{trade.name_zh}）操作证已逾期 {abs(diff_days)} 天（到期日 {best_expiry}），建议立即停工复审。",
                }
            )
        elif diff_days is not None and diff_days <= expiring_warning_days:
            expiring_soon += 1
            cert_findings.append(
                {
                    "person_name": name,
                    "crew_name": crew,
                    "normalized_trade_zh": trade.name_zh,
                    "bsdd_uri": trade.bsdd_uri,
                    "cert_no": best_cert_no,
                    "expiry_date": best_expiry,
                    "status": "expiring_soon_cert",
                    "severity": "Warning",
                    "detail_zh": f"特种作业人员「{name}」（{trade.name_zh}）操作证将在 {diff_days} 天内到期（{best_expiry}），建议提前安排延期复审。",
                }
            )
        else:
            cert_findings.append(
                {
                    "person_name": name,
                    "crew_name": crew,
                    "normalized_trade_zh": trade.name_zh,
                    "bsdd_uri": trade.bsdd_uri,
                    "cert_no": best_cert_no,
                    "expiry_date": best_expiry,
                    "status": "valid_compliant",
                    "severity": "Pass",
                    "detail_zh": f"特种作业人员「{name}」（{trade.name_zh}）持证状态在有效期内。",
                }
            )

    # Cross-check morning toolbox briefing headcounts vs. crew biometric attendance.
    briefing_findings: list[dict[str, Any]] = []
    briefing_gaps = 0
    briefing_by_crew: dict[str, dict[str, Any]] = {}
    for br in morning_briefings or []:
        if not isinstance(br, dict):
            continue
        b_crew = str(br.get("crew_name") or br.get("crew") or "").strip()
        if b_crew:
            briefing_by_crew[b_crew] = br

    for crew, workers_set in sorted(crew_att_counts.items()):
        att_cnt = len(workers_set)
        br = briefing_by_crew.get(crew)
        if br is None:
            briefing_gaps += 1
            briefing_findings.append(
                {
                    "crew_name": crew,
                    "attendance_headcount": att_cnt,
                    "briefing_headcount": None,
                    "status": "missing_morning_briefing",
                    "detail_zh": f"班组「{crew}」当日实名打卡 {att_cnt} 人，未检索到班组岗前安全晨会记录，建议核实补录交底台账。",
                }
            )
            continue
        visual_cnt = br.get("visual_photo_headcount")
        reported_cnt = br.get("recognized_headcount")
        eff_cnt = int(visual_cnt) if visual_cnt is not None else int(reported_cnt or 0)
        if eff_cnt < att_cnt:
            briefing_gaps += 1
            briefing_findings.append(
                {
                    "crew_name": crew,
                    "attendance_headcount": att_cnt,
                    "briefing_headcount": eff_cnt,
                    "status": "briefing_headcount_gap",
                    "detail_zh": f"班组「{crew}」实名打卡 {att_cnt} 人，晨会核点到场 {eff_cnt} 人，存在 {att_cnt - eff_cnt} 人未覆盖岗前交底的隐患。",
                }
            )
        else:
            briefing_findings.append(
                {
                    "crew_name": crew,
                    "attendance_headcount": att_cnt,
                    "briefing_headcount": eff_cnt,
                    "status": "briefing_covered",
                    "detail_zh": f"班组「{crew}」晨会交底到场人数（{eff_cnt} 人）覆盖当日打卡人数（{att_cnt} 人）。",
                }
            )

    overall = "violation_detected" if violations > 0 else ("warning" if (expiring_soon + briefing_gaps) > 0 else "compliant")
    md_lines = [
        f"# 薪莫愁 · 特种作业人证合一与晨会安全核查报告（{clean_proj}）",
        "",
        f"- **核查统计日**：{clean_date or '当前周期'}",
        f"- **在岗特种作业核查**：共核查 **{checked_special} 人**，发现无证或逾期违规 **{violations} 人**，30日内临期预警 **{expiring_soon} 人**。",
        f"- **班组晨会覆盖核验**：发现晨会缺失或到场人数缺口班组 **{briefing_gaps} 个**。",
        "",
        "## 一、特种作业持证核查明细",
        "| 姓名 | 班组 | 标准工种 | 状态 | 核查说明 |",
        "|---|---|---|---|---|",
    ]
    for f in cert_findings:
        md_lines.append(
            f"| {f['person_name']} | {f['crew_name']} | {f['normalized_trade_zh']} | {f['severity']} | {f['detail_zh']} |"
        )
    if briefing_findings:
        md_lines.extend(
            [
                "",
                "## 二、班组晨会覆盖核验明细",
                "| 班组 | 实名打卡人数 | 晨会核点人数 | 核查说明 |",
                "|---|---:|---:|---|",
            ]
        )
        for bf in briefing_findings:
            b_cnt_str = str(bf["briefing_headcount"]) if bf["briefing_headcount"] is not None else "未取得"
            md_lines.append(
                f"| {bf['crew_name']} | {bf['attendance_headcount']} | {b_cnt_str} | {bf['detail_zh']} |"
            )

    return {
        "summary": {
            "project_name": clean_proj,
            "target_date": clean_date,
            "fetch_status": status_low,
            "special_workers_checked": checked_special,
            "violation_count": violations,
            "expiring_soon_count": expiring_soon,
            "briefing_gap_count": briefing_gaps,
            "overall_status": overall,
        },
        "cert_findings": cert_findings,
        "briefing_findings": briefing_findings,
        "report_markdown": "\n".join(md_lines),
    }


def analyze_schedule_workforce_coupling(
    *,
    project_name: str,
    work_tasks: list[dict[str, Any]],
    observed_daily_headcount: dict[str, float] | None = None,
    fetch_status: str = "success",
) -> dict[str, Any]:
    """Schedule x Labor cross-analysis: couple CPM task man-days against observed daily trade headcount."""
    clean_proj = (project_name or "").strip() or "未命名工程项目"
    status_low = (fetch_status or "success").strip().lower()
    if status_low != "success":
        return {
            "summary": {
                "project_name": clean_proj,
                "fetch_status": status_low,
                "tasks_analyzed": 0,
                "critical_delayed_tasks": 0,
                "max_projected_delay_days": 0.0,
                "total_additional_workers_needed": 0,
                "estimated_rush_cost_cny": 0.0,
            },
            "tasks": [],
            "report_markdown": (
                f"# 薪莫愁 · 关键线路工期与劳动力耦合推演报告（{clean_proj}）\n\n"
                "- **资料完整度说明**：近期实名制考勤资料暂未完整取得，暂不对工期延期天数作定性推演，建议补齐近 7 日考勤后复测。"
            ),
        }

    # Normalize observed_daily_headcount keys via bSDD trade dictionary.
    norm_observed: dict[str, float] = {}
    for raw_k, val in (observed_daily_headcount or {}).items():
        tr = resolve_trade(raw_k)
        key = tr.trade_id if tr is not None else raw_k.strip().lower()
        norm_observed[key] = norm_observed.get(key, 0.0) + max(0.0, float(val or 0.0))

    analyzed_tasks: list[dict[str, Any]] = []
    critical_delayed = 0
    max_delay = 0.0
    total_extra_workers = 0
    total_rush_cost = 0.0

    for idx, task in enumerate(work_tasks or []):
        t_code = str(task.get("task_code") or f"CPM-{idx + 1:02d}").strip()
        t_name = str(task.get("task_name") or "未命名施工工序").strip()
        zone = str(task.get("building_zone") or "主体作业面").strip()
        raw_trade = str(task.get("trade_name") or "普工").strip()
        tr = resolve_trade(raw_trade)
        trade_key = tr.trade_id if tr is not None else raw_trade.strip().lower()
        trade_zh = tr.name_zh if tr is not None else raw_trade
        mid_rate = ((tr.daily_wage_min + tr.daily_wage_max) / 2.0) if tr is not None else 320.0

        rem_man_days = max(0.0, float(task.get("remaining_man_days") or 0.0))
        rem_cal_days = max(1.0, float(task.get("remaining_calendar_days") or 1.0))
        is_cpm = bool(task.get("is_critical_path", True))

        obs_daily = float(
            task.get("observed_daily_headcount")
            if task.get("observed_daily_headcount") is not None
            else norm_observed.get(trade_key, 0.0)
        )
        req_daily = round(rem_man_days / rem_cal_days, 2)
        gap_daily = round(max(0.0, req_daily - obs_daily), 2)

        if obs_daily <= 0 and rem_man_days > 0:
            projected_days = round(rem_cal_days * 2.0, 1)
            delay_days = round(rem_cal_days, 1)
            risk_level = "red"
        else:
            projected_days = round(rem_man_days / obs_daily, 1) if obs_daily > 0 else 0.0
            delay_days = round(max(0.0, projected_days - rem_cal_days), 1)
            if delay_days >= 5.0 or (is_cpm and delay_days >= 2.0):
                risk_level = "red"
            elif delay_days > 0:
                risk_level = "amber"
            else:
                risk_level = "green"

        extra_workers_int = int(-(-gap_daily // 1)) if gap_daily > 0 else 0  # ceiling
        # Rush-work premium estimate (~20% overtime/mobilization premium on missing man-days).
        rush_cost = round(gap_daily * rem_cal_days * mid_rate * 0.2, 2) if gap_daily > 0 else 0.0

        if is_cpm and delay_days > 0:
            critical_delayed += 1
        max_delay = max(max_delay, delay_days)
        total_extra_workers += extra_workers_int
        total_rush_cost += rush_cost

        analyzed_tasks.append(
            {
                "task_code": t_code,
                "task_name": t_name,
                "building_zone": zone,
                "normalized_trade_zh": trade_zh,
                "is_critical_path": is_cpm,
                "remaining_man_days": rem_man_days,
                "remaining_calendar_days": rem_cal_days,
                "required_daily_headcount": req_daily,
                "observed_daily_headcount": round(obs_daily, 2),
                "daily_headcount_gap": gap_daily,
                "recommended_extra_workers": extra_workers_int,
                "projected_duration_days": projected_days,
                "projected_delay_days": delay_days,
                "estimated_rush_premium_cny": rush_cost,
                "risk_level": risk_level,
            }
        )

    md_lines = [
        f"# 薪莫愁 · 关键线路工期与劳动力耦合推演报告（{clean_proj}）",
        "",
        f"- **关键线路预警**：分析工序 **{len(analyzed_tasks)} 项**，关键线路存在滞后风险 **{critical_delayed} 项**，最大预计滞后 **{max_delay:.1f} 天**。",
        f"- **劳动力补员建议**：累计需日均增补一线劳务 **{total_extra_workers} 人**，若采取赶工措施预计额外措施溢价约 **{total_rush_cost:,.2f} 元**。",
        "",
        "| 工序编号 | 楼栋/工序 | 主导工种 | 关键线路 | 日均需求人数 | 当前实勤人数 | 缺口人数 | 预计滞后(天) | 风险等级 |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for item in analyzed_tasks:
        cpm_tag = "关键线路" if item["is_critical_path"] else "非关键"
        md_lines.append(
            f"| {item['task_code']} | {item['building_zone']}·{item['task_name']} | {item['normalized_trade_zh']} "
            f"| {cpm_tag} | {item['required_daily_headcount']:.1f} | {item['observed_daily_headcount']:.1f} "
            f"| {item['recommended_extra_workers']} | {item['projected_delay_days']:.1f} | {item['risk_level'].upper()} |"
        )

    return {
        "summary": {
            "project_name": clean_proj,
            "fetch_status": status_low,
            "tasks_analyzed": len(analyzed_tasks),
            "critical_delayed_tasks": critical_delayed,
            "max_projected_delay_days": max_delay,
            "total_additional_workers_needed": total_extra_workers,
            "estimated_rush_cost_cny": round(total_rush_cost, 2),
        },
        "tasks": analyzed_tasks,
        "report_markdown": "\n".join(md_lines),
    }


def simulate_site_event_impact(
    *,
    project_name: str,
    event_type: str,
    affected_workers: int = 10,
    duration_days: int = 3,
    trade_name: str = "架子工",
    building_zone: str = "3#楼主体结构",
    dedicated_account_balance_cny: float | None = None,
) -> dict[str, Any]:
    """4D Kinetic Topology Impact Simulator (Schedule x Safety x Labor Payroll x Commercial Claims)."""
    clean_proj = (project_name or "").strip() or "未命名工程项目"
    ev = (event_type or "crew_mass_exit").strip().lower()
    workers_n = max(1, int(affected_workers))
    days_n = max(1, int(duration_days))
    tr = resolve_trade(trade_name)
    trade_zh = tr.name_zh if tr is not None else (trade_name or "主体工种")
    daily_mid = ((tr.daily_wage_min + tr.daily_wage_max) / 2.0) if tr is not None else 360.0
    is_special = bool(tr.requires_special_cert) if tr is not None else False

    lost_man_days = workers_n * days_n
    direct_wage_exposure = round(lost_man_days * daily_mid, 2)
    # Standby / exit settlement liability estimates.
    exit_settlement_est = round(workers_n * 22 * daily_mid, 2)

    if ev == "crew_mass_exit":
        event_label = f"班组异常集中退场（{trade_zh} {workers_n} 人）"
        est_delay_days = round(max(2.0, (workers_n / 8.0) * 2.5), 1)
        schedule_note = f"{building_zone} 关键线路预计滞后 {est_delay_days} 天，需 72 小时内补充具备资质的 {trade_zh} 班组 {workers_n} 人。"
        safety_level = "HIGH" if is_special else "MEDIUM"
        safety_note = (
            f"涉及特种工种（{trade_zh}）集中离场，新进替代人员必须 100% 通过特种证 SHACL 核验与三级安全教育方可上岗，防止抢工违章。"
            if is_special
            else "新替补班组进场前须全员完成实名登记、劳动合同签署与班组晨会安全交底。"
        )
        shortfall = (
            round(max(0.0, exit_settlement_est - float(dedicated_account_balance_cny)), 2)
            if dedicated_account_balance_cny is not None
            else 0.0
        )
        payroll_note = (
            f"退场结清工资预估敞口约 {exit_settlement_est:,.2f} 元；"
            + (
                f"当前工资专户余额缺口约 {shortfall:,.2f} 元，建议立即触发甲方人工费提前拨付预警。"
                if shortfall > 0
                else "请核验专户余额并在工人退场结清时签署离场工资确认单，防范群访讨薪风险。"
            )
        )
        commercial_note = (
            f"防范分包借机以‘变更/窝工’名义申报虚高点工签证（潜在争议敞口约 {direct_wage_exposure:,.2f} 元），"
            "建议立即固定当日退场登记清单与门禁打卡快照作为结算反索赔底稿。"
        )
    elif ev == "weather_stoppage":
        event_label = f"极端气象停工（持续 {days_n} 天，波及 {workers_n} 人）"
        est_delay_days = float(days_n)
        schedule_note = f"{building_zone} 室外及危大工序停工，关键线路顺延评估基线为 {days_n} 天；复工后需合理排班追赶节点。"
        safety_level = "HIGH"
        safety_note = "停工前须切断非必要临电、加固塔吊与悬挑脚手架、启动深基坑降水监测；复工前必须联合监理完成危大部位安全复检。"
        payroll_note = f"停工期间留场工人生活费或待岗补助按劳动合同约定核算（基准参考敞口约 {round(direct_wage_exposure * 0.45, 2):,.2f} 元），严禁私下现金发放。"
        commercial_note = (
            f"气象属不可抗力范围：工期可依法顺延 {days_n} 天，但分包窝工费用索赔（预估申报上限约 {direct_wage_exposure:,.2f} 元）须严格对照合同不可抗力分担条款及停工期间实名留场打卡记录核减。"
        )
    elif ev == "special_cert_expiry":
        event_label = f"特种作业证件逾期/无证停工整改（{trade_zh} {workers_n} 人）"
        est_delay_days = round(max(1.5, days_n * 1.0), 1)
        schedule_note = f"高危作业面暂停施工 {days_n} 天，直接影响 {building_zone} 关联工序进度约 {est_delay_days} 天。"
        safety_level = "CRITICAL"
        safety_note = f"命中 W3C SHACL 特种持证红线，必须立即停止 {workers_n} 名无证/逾期 {trade_zh} 作业，杜绝住建安监行政处罚及重大生产安全事故隐患。"
        payroll_note = "因分包自身资质瑕疵引发的停工整改不得要求建设单位额外拨付专户人工费补差。"
        commercial_note = f"严防分包将违规停工损失转嫁为现场零星签证（拦截风险约 {direct_wage_exposure:,.2f} 元），建议依据分包合同安全违约条款留存整改单据。"
    else:
        event_label = f"农民工工资专户余额预警（涉及在岗 {workers_n} 人）"
        est_delay_days = round(max(2.0, days_n * 1.2), 1)
        shortfall = (
            round(max(0.0, exit_settlement_est - float(dedicated_account_balance_cny)), 2)
            if dedicated_account_balance_cny is not None
            else exit_settlement_est
        )
        schedule_note = f"若发薪日前专户资金未能及时到位，易引发班组怠工或停工，潜在工期冲击约 {est_delay_days} 天。"
        safety_level = "MEDIUM"
        safety_note = "欠薪情绪易诱发现场作业注意力分散及群体性停工事件，需加强班组晨会安抚与实名出勤跟踪。"
        payroll_note = f"提前 15 天触发欠薪红牌预警：预估当期专户拨付缺口约 {shortfall:,.2f} 元，建议立即向建设单位发出人工费按月足额拨付催告函。"
        commercial_note = "同步核对各分包当期审定产值与工资册申请总额，防范超产值代发或虚报工资套取专户资金。"

    return {
        "project_name": clean_proj,
        "event_type": ev,
        "event_label_zh": event_label,
        "affected_zone": building_zone,
        "normalized_trade_zh": trade_zh,
        "affected_workers": workers_n,
        "duration_days": days_n,
        "four_dimensional_impact": {
            "schedule": {
                "estimated_delay_days": est_delay_days,
                "assessment_zh": schedule_note,
            },
            "safety": {
                "risk_level": safety_level,
                "assessment_zh": safety_note,
            },
            "labor_payroll": {
                "estimated_settlement_exposure_cny": exit_settlement_est,
                "assessment_zh": payroll_note,
            },
            "commercial_claim": {
                "estimated_claim_exposure_cny": direct_wage_exposure,
                "assessment_zh": commercial_note,
            },
        },
        "recommended_expert_teams": [
            "薪莫愁专家团",
            "算莫愁·签证反索赔审计团",
            "安莫愁·安全人证督导团",
            "进莫愁·工期与劳动力协同履约团",
        ],
    }
