"""Standalone CLI wrapper for Commercial x Labor Site Visa vs. Attendance Cross-Audit.

Supports both JSON fact bundles (``--input``) and direct Excel ``.xlsx`` / ``.csv`` workbooks
(``--visa-file`` + ``--attendance-file`` + optional ``--roster-file``) via AutoOntology mapping.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zeron_xmc.ontology.auto_ontology import bootstrap_schema_to_ontology
from zeron_xmc.ontology.excel_ingest import map_rows_to_canonical, parse_tabular_bytes
from zeron_xmc.ontology.visa_audit import audit_visa_claims_against_attendance


def _load_tabular_canonical(path: Path) -> list[dict[str, Any]]:
    headers, rows = parse_tabular_bytes(path.name, path.read_bytes())
    boot = bootstrap_schema_to_ontology(source_name=path.name, columns=headers, sample_rows=rows[:20])
    return map_rows_to_canonical(rows, boot["property_mappings"])


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="穿透比对现场签证/零星计日工申报与实名制考勤记录（支持 JSON / Excel .xlsx / CSV），输出审减明细与核查报告。"
    )
    parser.add_argument("--input", default="", help="输入事实 JSON 文件路径")
    parser.add_argument("--visa-file", default="", help="现场签证申报表 (.xlsx / .csv)")
    parser.add_argument("--attendance-file", default="", help="实名制考勤表 (.xlsx / .csv)")
    parser.add_argument("--roster-file", default="", help="可选实名制花名册 (.xlsx / .csv)")
    parser.add_argument("--project-name", default="未命名工程项目", help="工程项目全称")
    parser.add_argument("--fetch-status", default="success", help="考勤采集三态 (success/failed/partial)")
    parser.add_argument("--json", dest="json_out", default="", help="输出结构化核查结果 JSON 路径")
    parser.add_argument("--out", dest="md_out", default="", help="输出 Markdown 业务报告路径")
    args = parser.parse_args(argv)

    if args.input:
        in_path = Path(args.input).resolve()
        payload: dict[str, Any] = json.loads(in_path.read_text(encoding="utf-8"))
        project_name = str(payload.get("project_name") or args.project_name)
        visa_claims = list(payload.get("visa_claims") or [])
        attendance_records = list(payload.get("attendance_records") or [])
        roster_records = list(payload.get("roster_records") or [])
        morning_briefings = list(payload.get("morning_briefings") or [])
        fetch_status = str(payload.get("attendance_fetch_status") or args.fetch_status)
        max_days = float(payload.get("max_workdays_per_person_day") or 1.25)
        rate_mult = float(payload.get("rate_tolerance_multiplier") or 1.15)
        perspective = str(payload.get("perspective") or "dual")
    elif args.visa_file:
        project_name = args.project_name
        visa_claims = _load_tabular_canonical(Path(args.visa_file).resolve())
        attendance_records = (
            _load_tabular_canonical(Path(args.attendance_file).resolve())
            if args.attendance_file
            else []
        )
        roster_records = (
            _load_tabular_canonical(Path(args.roster_file).resolve())
            if args.roster_file
            else []
        )
        morning_briefings = []
        fetch_status = args.fetch_status
        max_days = 1.25
        rate_mult = 1.15
        perspective = "dual"
    else:
        parser.error("Must provide either --input <json> or --visa-file <xlsx/csv>")

    result = audit_visa_claims_against_attendance(
        project_name=project_name,
        visa_claims=visa_claims,
        attendance_records=attendance_records,
        roster_records=roster_records,
        morning_briefings=morning_briefings,
        attendance_fetch_status=fetch_status,
        max_workdays_per_person_day=max_days,
        rate_tolerance_multiplier=rate_mult,
        perspective=perspective,
    )

    if args.json_out:
        out_json = Path(args.json_out).resolve()
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.md_out:
        out_md = Path(args.md_out).resolve()
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(str(result["report_markdown"]) + "\n", encoding="utf-8")
    elif not args.json_out:
        print(result["report_markdown"])

    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
