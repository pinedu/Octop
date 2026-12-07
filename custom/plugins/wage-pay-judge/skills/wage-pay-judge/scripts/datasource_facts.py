"""Offline view of project-scoped, coverage-checked facts collected by qxb MCP.

This module performs no HTTP requests and never opens a credential file. Unknown,
partial and failed datasets are recorded as missing, rather than trusted zeroes.
"""
import contextlib
import json
import math
import os
import re
from collections import defaultdict
from decimal import Decimal

from datasources import DataSource


def norm_month(value):
    text = str(value or "").strip()
    match = re.fullmatch(r"(\d{4})[-.]?(\d{2})", text)
    if not match:
        match = re.fullmatch(r"(\d{2})\.(\d{1,2})", text)
        if match:
            text = f"20{match[1]}{int(match[2]):02d}"
        else:
            raise ValueError(f"Invalid facts month: {value!r}")
    else:
        text = match[1] + match[2]
    if not 1 <= int(text[4:]) <= 12:
        raise ValueError(f"Invalid facts month: {value!r}")
    return text


def number(value, field):
    if isinstance(value, bool) or value is None:
        raise ValueError(f"Missing/invalid facts numeric field {field}")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid facts numeric field {field}") from exc
    if not math.isfinite(result):
        raise ValueError(f"Non-finite facts numeric field {field}")
    return result


class FactsDataSource(DataSource):
    def __init__(self, data, config):
        with open(config["facts"], encoding="utf-8-sig") as handle:
            self.facts = json.load(handle)
        f = self.facts
        if f.get("schemaVersion") != 1 or not f.get("projectId"):
            raise ValueError("facts requires schemaVersion=1 and projectId")
        self.project_id = str(f["projectId"])
        if config.get("project_id") and config["project_id"] != self.project_id:
            raise ValueError("facts projectId differs from requested project")
        self.target = norm_month(f.get("month"))
        self.datasets = f.get("datasets") or {}
        self.missing = {}
        self._mask_conflicts = {}
        self._idc_name_conflicts = {}
        self.identity_warnings = set()
        self._norm = norm_month
        self.data = data
        history = f.get("history") or {}
        if history.get("status") != "complete":
            self.missing["history"] = history.get("reason") or "历史月份未完整采集，全年统计仅涵盖已提供月份，历史复核不足时保持待复核"

    def envelope(self, kind, month=None):
        entry = self.datasets.get(kind)
        if month is not None:
            wanted = norm_month(month)
            entry = next((v for k, v in (entry or {}).items()
                          if norm_month(k) == wanted), None)
        key = kind + (":" + norm_month(month) if month else "")
        if not isinstance(entry, dict) or entry.get("status") != "complete":
            reason = (entry or {}).get("reason") if isinstance(entry, dict) else None
            self.missing[key] = reason or "未提供完整且通过核验的数据"
            return None
        if kind != "payrolls" and "items" not in entry:
            raise ValueError(f"facts {key}.items is required; missing rows are not zero")
        if not isinstance(entry.get("items", []), list):
            raise ValueError(f"facts {key}.items must be an array")
        return entry

    def rows(self, kind, month=None):
        entry = self.envelope(kind, month)
        return entry.get("items", []) if entry is not None else []

    def project_meta(self):
        project = self.facts.get("project") or {}
        meta = dict(self.facts.get("meta") or {})
        for key, aliases in {
            "项目名称": ("name", "projectName"), "建设单位": ("constructionUnit",),
            "施工单位": ("contractor",), "监理单位": ("supervisionUnit",),
            "实际开工时间": ("startDate",), "预计完工时间": ("endDate",),
        }.items():
            if key not in meta:
                value = next((project[a] for a in aliases if project.get(a)), None)
                if value:
                    meta[key] = value
        return meta

    def project_name(self):
        return self.project_meta().get("项目名称")

    def roster(self):
        persons, by_id, by_nt = [], {}, {}
        for raw in self.rows("roster"):
            rec = dict(raw)
            rec["id"] = str(raw.get("personId") or raw.get("id") or "")
            rec["name"] = raw.get("name") or ""
            rec["team"] = raw.get("team") or ""
            rec["gong"] = raw.get("gong") or raw.get("workType") or ""
            for key in ("status", "entry", "labor", "contract"):
                rec.setdefault(key, "")
            persons.append(rec)
            if rec["id"]:
                by_id.setdefault(rec["id"], []).append(rec)
            by_nt.setdefault(rec["name"] + "|" + rec["team"], []).append(rec)
        return persons, by_id, by_nt

    def salary_agg(self, month):
        result = {}
        for raw in self.rows("salary", month):
            pid = str(raw.get("personId") or raw.get("idcard") or raw.get("id") or "")
            name, team = raw.get("name") or "", raw.get("team") or ""
            if not pid and not name:
                raise ValueError("salary row needs personId or name")
            key = pid or ("__N__", name, team)
            pay = number(raw.get("pay", raw.get("finalPay")), "salary.pay")
            rec = result.setdefault(key, {"idcard": pid, "idcard_masked": raw.get("idcard_masked", ""),
                "name": name, "team": team, "pay": 0.0, "rows": 0, "short": ""})
            if rec["name"] != name:
                raise ValueError("salary personId is assigned multiple names; manual reconciliation required")
            rec["pay"] += pay
            rec["rows"] += int(raw.get("rows", 1))
        return result

    def kaoqin(self, month):
        entry = self.envelope("attendance", month)
        if entry is None:
            return {}, {}, {}
        by_nt, names, ids = {}, defaultdict(list), defaultdict(list)
        nt_records, name_ids = defaultdict(list), defaultdict(set)
        for raw in entry.get("items", []):
            name, team = raw.get("name") or "", raw.get("team") or ""
            days = number(raw.get("days"), "attendance.days")
            if days < 0 or days > 31:
                raise ValueError("attendance.days must be a deduplicated monthly day count (0..31)")
            pid = str(raw.get("personId") or "")
            nt_records[name, team].append((pid, days))
            if pid:
                name_ids[name].add(pid)
            names[name].append(days)
            if raw.get("personId"):
                ids[str(raw["personId"])].append(days)
        for key, records in nt_records.items():
            if len(records) == 1:
                by_nt[key] = records[0][1]
            elif len({pid for pid, _days in records if pid}) == len(records):
                # Two people can share both name and team. Keep ID truth; omit this ambiguous join.
                self.identity_warnings.add("同名同班组存在多个人员ID，已按ID区分：" + key[0] + "/" + key[1])
            else:
                raise ValueError("attendance must be preaggregated once per personId/team")
        # Multiple teams can overlap on the same date. Never sum their day counts.
        by_name = {name: values[0] for name, values in names.items() if len(values) == 1}
        by_id = {pid: values[0] for pid, values in ids.items() if len(values) == 1}
        by_name.update({k: number(v, "attendance.byNameDays") for k, v in (entry.get("byNameDays") or {}).items()
                        if len(name_ids.get(k, set())) <= 1})
        by_id.update({k: number(v, "attendance.byIdDays") for k, v in (entry.get("byIdDays") or {}).items()})
        for name, values in names.items():
            if len(values) > 1 and name not in by_name and not all(pid in by_id for pid in name_ids[name]):
                self.missing["attendance_union:" + name] = "跨班组去重考勤缺失，禁止叠加班组天数"
        return by_nt, by_name, by_id

    def attendance_target(self, month):
        self.kaoqin(month)  # Validate aggregation and preserve identity warnings.
        return [{**raw, "name": raw.get("name") or "", "team": raw.get("team") or "",
                 "days": number(raw.get("days"), "attendance.days"), "personId": str(raw.get("personId") or "")}
                for raw in self.rows("attendance", month)]

    def list_salary_months(self):
        return sorted(norm_month(m) for m, e in (self.datasets.get("salary") or {}).items()
                      if isinstance(e, dict) and e.get("status") == "complete")

    def list_att_months(self):
        return sorted(norm_month(m) for m, e in (self.datasets.get("attendance") or {}).items()
                      if isinstance(e, dict) and e.get("status") == "complete")

    def _salary_all(self):
        return [dict(r, payMonth=month, finalPay=r.get("pay", r.get("finalPay")))
                for month in self.list_salary_months() for r in self.rows("salary", month)]

    def history(self, target_ym, window=None):
        target = norm_month(target_ym)
        salary_months = set(self.list_salary_months())
        attendance_months = set(self.list_att_months())
        candidates = sorted(m for m in salary_months if m < target)
        if window is not None:
            candidates = candidates[-window:] if window > 0 else []
        hist, prior = {}, []
        for month in candidates:
            if month not in attendance_months:
                self.missing["history:" + month] = "历史工资有值但未提供完整考勤，历史复核不采用该月"
                continue
            by_nt, by_name, by_id = self.kaoqin(month)
            for rec in self.salary_agg(month).values():
                days = by_id.get(rec["idcard"], by_name.get(rec["name"]))
                if days and days > 0:
                    hist.setdefault(rec["idcard"], []).append(rec["pay"] / days)
            prior.append(month)
        return hist, prior

    def salary_anchor_check(self, month):
        salary = self.envelope("salary", month)
        payrolls = self.envelope("payrolls", month)
        details = self.salary_agg(month)
        detail_exact = sum((Decimal(str(r.get("pay", r.get("finalPay"))))
                            for r in (salary or {}).get("items", [])), Decimal(0))
        detail_sum = float(detail_exact)
        batch_sum = None
        batch_count = None
        if payrolls is not None:
            batch_count = int(payrolls.get("totalCount", len(payrolls.get("items", []))))
            batch_exact = Decimal(str(payrolls["sum"])) if "sum" in payrolls else sum(
                (Decimal(str(r.get("finalPay", r.get("pay")))) for r in payrolls.get("items", [])), Decimal(0))
            if not batch_exact.is_finite():
                raise ValueError("payrolls.sum must be finite")
            batch_sum = float(batch_exact)
        not_issued = salary is not None and not details and payrolls is not None and batch_count == 0
        # Missing batches remain unknown; matching two successful zeroes is valid.
        ok = salary is not None and payrolls is not None and abs(detail_exact - batch_exact) < Decimal("0.01")
        payment_state = "not_issued" if not_issued else ("issued" if ok else "unknown")
        declared = self.facts.get("paymentStatus")
        if declared == "unknown" or (declared in ("issued", "not_issued") and declared != payment_state):
            payment_state, ok = "unknown", False
        return {"ym": norm_month(month), "detail_count": len(details), "detail_sum": detail_sum,
                "batch_count": batch_count if batch_count is not None else 0,
                "batch_sum": batch_sum if batch_sum is not None else 0,
                "ok": ok, "payment_state": payment_state,
                "reason": None if ok else "工资明细/批次缺失、不完整或金额不平，不能据此判定异常"}

    def price_table(self):
        table = self.facts.get("priceTable")
        if table is not None:
            return {k: (number(v[0], "price.low"), number(v[1], "price.high")) for k, v in table.items()}
        # Bundled reference is a market benchmark, not missing project data.
        path = os.path.join(os.path.dirname(__file__), "..", "references", "工种单价预估范围.md")
        table = {}
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                fields = [p.strip() for p in line.strip().strip("|").split("|")]
                if len(fields) >= 5:
                    with contextlib.suppress(ValueError):
                        table[fields[1]] = (float(fields[-2]), float(fields[-1]))
        return table

    def compliance(self):
        source = self.facts.get("compliance")
        if not isinstance(source, dict):
            return None
        result = dict(source)
        balance = source.get("accountBalance") or {}
        if isinstance(balance, dict) and balance.get("unit") == "元" and balance.get("amount") is not None:
            amount = Decimal(str(balance["amount"]))
            if amount.is_finite():
                result["account_balance_yuan"] = float(amount)
                result["balance_asof"] = balance.get("sourceUpdatedAt") or source.get("retrievedAt")
        deposit = source.get("deposit") or {}
        if isinstance(deposit, dict):
            kind = deposit.get("depositType") or deposit.get("type")
            if kind:
                result["deposit_type"] = kind
            amount = deposit.get("depositAmount") or {}
            if isinstance(amount, dict) and amount.get("amount") is not None and amount.get("unit") in ("万元", "元"):
                exact = Decimal(str(amount["amount"]))
                if exact.is_finite():
                    result["deposit_amount_wan"] = float(exact / (10000 if amount["unit"] == "元" else 1))
            validity = deposit.get("validity") or deposit.get("depositValidity")
            if validity:
                result["deposit_validity"] = validity
        return result

    def complaint_ledger(self):
        entry = self.envelope("complaints")
        return entry.get("items", []) if entry is not None else None

    def offline_attendance(self, month): return self.rows("offlineAttendance", month)
    def fund_flow(self): return self.rows("fundFlow")
    def output_value(self): return self.rows("outputValue")
    def six_indicator_status(self, month): return self.rows("sixIndicators", month)
    def inspections(self): return self.rows("inspections")
    def entry_exit(self, month): return self.rows("entryExit", month)
    def next_attendance(self, month): return self.attendance_target(month)
    def yearly_salary(self): return self.rows("yearlySalary")

    def facts_status(self, month):
        salary = self.envelope("salary", month)
        attendance = self.envelope("attendance", month)
        anchor = self.salary_anchor_check(month)
        return {"projectId": self.project_id, "month": norm_month(month),
                "generatedAt": self.facts.get("generatedAt"), "missing": dict(self.missing),
                "salaryComplete": salary is not None, "attendanceComplete": attendance is not None,
                "auditStatus": ("not_issued" if anchor["payment_state"] == "not_issued" else
                                "complete" if salary is not None and attendance is not None and anchor["ok"] else "pending"),
                "paymentState": anchor["payment_state"], "scope": self.facts.get("scope"),
                "identityWarnings": sorted(self.identity_warnings),
                "datasets": self.datasets_metadata()}

    def datasets_metadata(self):
        def strip_rows(value):
            if isinstance(value, dict):
                return {k: strip_rows(v) for k, v in value.items()
                        if k not in ("items", "byNameDays", "byIdDays")}
            return value
        return strip_rows(self.datasets)
