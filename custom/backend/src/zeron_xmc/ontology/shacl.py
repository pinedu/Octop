"""Deterministic W3C SHACL closed-world validation engine for AEC Site Ontology."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from zeron_xmc.ontology.loader import resolve_trade


@dataclass(frozen=True)
class ShaclResult:
    """Single SHACL validation finding (Violation or Warning)."""

    focus_node: str
    shape_id: str
    rule_code: str
    severity: str
    result_path: str
    message_zh: str
    message_en: str
    remediation_zh: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "focus_node": self.focus_node,
            "shape_id": self.shape_id,
            "rule_code": self.rule_code,
            "severity": self.severity,
            "result_path": self.result_path,
            "message_zh": self.message_zh,
            "message_en": self.message_en,
            "remediation_zh": self.remediation_zh,
        }


def _norm_date(raw: Any) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def validate_site_payload_shacl(
    payload: dict[str, Any],
    *,
    authorized_project_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Validate a site data batch against W3C SHACL closed-world shapes.

    Supported payload keys (all optional; validates every present section):
    - ``project_id``: target project string
    - ``observations``: list of ``{metric_name, fetch_status, value}`` (TriStateObservationShape)
    - ``workers``: list of worker records (SiteWorkerShape & SpecialCertComplianceShape)
    - ``wage_records``: list of monthly payroll rows (WageAuditRecordShape)
    - ``visa_events``: list of site visa / daywork claim items (SiteVisaEventShape)
    """
    results: list[ShaclResult] = []

    # 1. TenantProjectIsolationShape
    project_id = str(payload.get("project_id") or "").strip()
    if authorized_project_ids is not None and project_id:
        allowed = {str(pid).strip() for pid in authorized_project_ids if str(pid).strip()}
        if project_id not in allowed:
            results.append(
                ShaclResult(
                    focus_node=f"Project:{project_id}",
                    shape_id="TenantProjectIsolationShape",
                    rule_code="SHACL-SEC-001",
                    severity="Violation",
                    result_path="xmc:projectId",
                    message_zh=f"项目 {project_id} 不在当前账号已授权项目清单内，已按租户安全边界拦截。",
                    message_en=f"Project {project_id} is outside the caller's authorized scope.",
                    remediation_zh="请切换至当前令牌已授权的项目，或联系项目管理员开通项目权限。",
                )
            )

    # 2. TriStateObservationShape (prevents coercing failed fetches into "0 records")
    for idx, obs in enumerate(payload.get("observations") or []):
        if not isinstance(obs, dict):
            continue
        metric_name = str(obs.get("metric_name") or f"obs_{idx}")
        fetch_status = str(obs.get("fetch_status") or "success").strip().lower()
        val = obs.get("value")
        if fetch_status != "success" and (val == 0 or val == "0" or obs.get("coerced_zero") is True):
            results.append(
                ShaclResult(
                    focus_node=f"Observation:{metric_name}",
                    shape_id="TriStateObservationShape",
                    rule_code="SHACL-TRISTATE-001",
                    severity="Violation",
                    result_path="xmc:observationValue",
                    message_zh=(
                        f"指标「{metric_name}」采集状态为 {fetch_status}（未完整成功取数），"
                        "禁止将数值写作 0 或‘无记录’。"
                    ),
                    message_en=(
                        f"Observation '{metric_name}' has fetch_status={fetch_status!r} and must not be coerced to 0."
                    ),
                    remediation_zh="请将该指标值置为 null，并在报告中表述为‘暂未取得相关资料，建议项目核实’。",
                )
            )

    # 3. SiteWorkerShape & SpecialCertComplianceShape
    for idx, worker in enumerate(payload.get("workers") or []):
        if not isinstance(worker, dict):
            continue
        w_name = str(worker.get("person_name") or worker.get("name") or f"worker_{idx}").strip()
        anchor = (
            str(worker.get("id_card") or worker.get("id_card_hash") or worker.get("worker_key") or "")
            .strip()
        )
        focus = f"SiteWorker:{w_name}"
        if not anchor:
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteWorkerShape",
                    rule_code="SHACL-WORKER-001",
                    severity="Violation",
                    result_path="xmc:idCardAnchor",
                    message_zh=f"人员「{w_name}」缺失身份证或实名唯一标识，无法纳入跨表精确审计。",
                    message_en=f"Worker '{w_name}' lacks identity anchor.",
                    remediation_zh="请在实名制花名册中补录该人员身份证信息后再执行自动结算关联。",
                )
            )

        p_type = str(worker.get("person_type") or "03").strip()
        if p_type != "03":
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteWorkerShape",
                    rule_code="SHACL-WORKER-002",
                    severity="Violation",
                    result_path="xmc:personType",
                    message_zh=f"人员「{w_name}」岗位类型为 {p_type}（非 03 劳务工人），不得混入劳务考勤与计日工基数。",
                    message_en=f"Personnel '{w_name}' has personType={p_type!r} and must be excluded from SiteWorker.",
                    remediation_zh="请将其归类至 ManagementStaff（现场管理/监理岗）并从劳务工日基数中剔除。",
                )
            )

        raw_trade = str(worker.get("trade_name") or worker.get("trade") or "").strip()
        trade_entry = resolve_trade(raw_trade)
        if trade_entry is None or trade_entry.ambiguous_requires_review:
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteWorkerShape",
                    rule_code="SHACL-WORKER-003",
                    severity="Warning",
                    result_path="bsdd:tradeClassification",
                    message_zh=(
                        f"人员「{w_name}」工种登记为「{raw_trade or '未填'}」，属于兜底或未匹配标准工种，"
                        "易引发超欠付假性异常，建议复核合同真实工种。"
                    ),
                    message_en=f"Worker '{w_name}' trade {raw_trade!r} requires manual contract verification.",
                    remediation_zh="请对照劳动合同明确具体作业工种（如钢筋工、木工、架子工等）并更新花名册。",
                )
            )
        elif trade_entry.requires_special_cert:
            attended = bool(worker.get("attended_on_date")) or float(
                worker.get("verified_workdays") or 0
            ) > 0
            work_dt = _norm_date(worker.get("work_date")) or "99991231"
            cert_no = str(worker.get("cert_no") or "").strip()
            expiry_dt = _norm_date(worker.get("cert_expiry_date"))
            cert_valid = bool(cert_no) and (not expiry_dt or expiry_dt >= work_dt)
            if attended and not cert_valid:
                reason = "未登记特种作业操作证" if not cert_no else f"特种证已于 {expiry_dt} 到期"
                results.append(
                    ShaclResult(
                        focus_node=focus,
                        shape_id="SpecialCertComplianceShape",
                        rule_code="SHACL-SAFETY-001",
                        severity="Violation",
                        result_path="xmc:holdsSpecialCert",
                        message_zh=(
                            f"特种作业人员「{w_name}」（{trade_entry.name_zh}）存在在岗考勤记录，但{reason}，建议立即停工核实。"
                        ),
                        message_en=(
                            f"Special-trade worker '{w_name}' ({trade_entry.name_en}) attended site without valid certificate."
                        ),
                        remediation_zh="请核验住建/应急管理部门颁发的有效期内特种作业操作证，未持有效证前严禁安排特种作业。",
                    )
                )

    # 4. WageAuditRecordShape
    for idx, wage in enumerate(payload.get("wage_records") or []):
        if not isinstance(wage, dict):
            continue
        w_name = str(wage.get("person_name") or wage.get("name") or f"wage_{idx}").strip()
        paid = float(wage.get("actual_paid_cny") or 0)
        days = wage.get("verified_workdays")
        if paid > 0 and (days is None or float(days) <= 0):
            results.append(
                ShaclResult(
                    focus_node=f"WageRecord:{w_name}",
                    shape_id="WageAuditRecordShape",
                    rule_code="SHACL-WAGE-001",
                    severity="Warning",
                    result_path="xmc:verifiedWorkdays",
                    message_zh=f"人员「{w_name}」当月实发 {paid:.2f} 元，但未匹配到有效实名考勤天数，无法计算日薪。",
                    message_en=f"Wage record for '{w_name}' lacks positive verified attendance days.",
                    remediation_zh="请核查是否属于跨月补发工资、班组名称不一致或未走实名通道打卡。",
                )
            )

    # 5. SiteVisaEventShape
    for idx, visa in enumerate(payload.get("visa_events") or []):
        if not isinstance(visa, dict):
            continue
        v_no = str(visa.get("visa_no") or "").strip()
        v_dt = _norm_date(visa.get("visa_date"))
        c_days = visa.get("claimed_workdays")
        focus = f"SiteVisaEvent:{v_no or f'row_{idx}'}"
        if not v_no or not v_dt or c_days is None or float(c_days) <= 0:
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteVisaEventShape",
                    rule_code="SHACL-VISA-001",
                    severity="Violation",
                    result_path="xmc:claimedWorkdays",
                    message_zh=f"签证记录 {focus} 缺失签证单号、有效发生日期或正数申报工日。",
                    message_en=f"{focus} is missing visa_no, valid visa_date, or positive claimed_workdays.",
                    remediation_zh="请补齐签证单编号、具体作业日期及申报计日工数量后再提交商务审核。",
                )
            )
            continue

        if str(visa.get("person_type") or "03").strip() == "01":
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteVisaEventShape",
                    rule_code="SHACL-VISA-003",
                    severity="Violation",
                    result_path="xmc:personType",
                    message_zh=f"签证单 {v_no} 申报人员包含管理/监理岗（personType='01'），不得重复计取零星劳务工日。",
                    message_en=f"Visa {v_no} bills management staff (personType='01') as daywork labour.",
                    remediation_zh="请剔除管理岗位人员工日，仅保留实际投入的一线劳务作业工人。",
                )
            )

        att_status = str(visa.get("attendance_fetch_status") or "success").strip().lower()
        v_att_days = visa.get("verified_attendance_workdays")
        if att_status == "success" and v_att_days is not None and float(c_days) > float(v_att_days) * 1.5:
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteVisaEventShape",
                    rule_code="SHACL-VISA-002",
                    severity="Violation",
                    result_path="xmc:evidencedByAttendance",
                    message_zh=(
                        f"签证单 {v_no}（{v_dt}）申报 {float(c_days):.2f} 工日，超出当日实名考勤可佐证上限（实勤基数 {float(v_att_days):.2f}）。"
                    ),
                    message_en=f"Visa {v_no} claimed {c_days} workdays exceeding verified attendance capacity {v_att_days}.",
                    remediation_zh="请核对当日门禁打卡流水及监理旁站记录，审减无实名考勤支撑的虚增工日。",
                )
            )

        trade_entry = resolve_trade(str(visa.get("trade_name") or ""))
        unit_rate = visa.get("claimed_unit_rate")
        if (
            trade_entry is not None
            and not trade_entry.ambiguous_requires_review
            and unit_rate is not None
            and float(unit_rate) > trade_entry.daily_wage_max * 1.15
        ):
            results.append(
                ShaclResult(
                    focus_node=focus,
                    shape_id="SiteVisaEventShape",
                    rule_code="SHACL-VISA-004",
                    severity="Warning",
                    result_path="xmc:claimedUnitRate",
                    message_zh=(
                        f"签证单 {v_no} 申报 {trade_entry.name_zh} 单价 {float(unit_rate):.2f} 元/工日，"
                        f"超出指导上限×1.15（{trade_entry.daily_wage_max * 1.15:.2f} 元/工日）。"
                    ),
                    message_en=f"Visa {v_no} unit rate {unit_rate} exceeds 1.15x bSDD guide maximum.",
                    remediation_zh="建议按分包合同约定计日工单价或市场指导单价上限审减综合单价。",
                )
            )

    violations = sum(1 for r in results if r.severity == "Violation")
    warnings = sum(1 for r in results if r.severity == "Warning")
    return {
        "conforms": violations == 0,
        "violation_count": violations,
        "warning_count": warnings,
        "results": [r.to_dict() for r in results],
    }
