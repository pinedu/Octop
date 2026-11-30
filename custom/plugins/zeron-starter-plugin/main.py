"""ZERON 薪莫愁 Harness starter tool plugin (kind=tool).

Copy this directory as a starting point for custom ZERON 薪莫愁 agent tools
without modifying upstream ``src/octop/``:

  1. Keep ``plugin.yaml`` with a unique ``id``, ``kind: tool``, and ``entry: main.py``.
  2. Export ``setup(ctx: PluginContext)`` and register async tools via ``ctx.tool(...)``.
  3. Declare admin-configurable settings via ``config_fields`` and read them at
     runtime with ``get_tool_config("<tool_name>")``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from octop_harness.plugins import PluginContext, get_tool_config

DEFAULT_COMPANY_NAME = "ZERON 薪莫愁"
DEFAULT_PAYROLL_CYCLE = "每月 10 日"
DEFAULT_SUPPORT_CONTACT = "hr-ops@zeron.local"


def _read_tool_config(tool_name: str) -> dict[str, Any]:
    """Read per-agent tool configuration, returning empty dict outside a runnable."""
    try:
        cfg = get_tool_config(tool_name)
    except RuntimeError:
        return {}
    return cfg if isinstance(cfg, dict) else {}


async def zeron_workspace_info(tz: str = "Asia/Shanghai") -> str:
    """Return configured ZERON 薪莫愁 tenant metadata and current server timestamp."""
    cfg = _read_tool_config("zeron_workspace_info")
    company_name = str(cfg.get("company_name") or DEFAULT_COMPANY_NAME).strip()
    payroll_cycle = str(cfg.get("payroll_cycle") or DEFAULT_PAYROLL_CYCLE).strip()
    support_contact = str(cfg.get("support_contact") or DEFAULT_SUPPORT_CONTACT).strip()

    try:
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(tz)
    except Exception:
        zone = UTC

    payload = {
        "platform": "ZERON 薪莫愁",
        "company_name": company_name,
        "payroll_cycle": payroll_cycle,
        "support_contact": support_contact,
        "current_time": datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S %Z"),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


async def zeron_payroll_checklist(period: str, department: str = "全公司") -> str:
    """Generate a standardized payroll verification checklist for a pay period.

    Args:
        period: Payroll period label, e.g. ``2026-11``.
        department: Target department or business unit name.
    """
    cfg = _read_tool_config("zeron_payroll_checklist")
    company_name = str(cfg.get("company_name") or DEFAULT_COMPANY_NAME).strip()
    payroll_cycle = str(cfg.get("payroll_cycle") or DEFAULT_PAYROLL_CYCLE).strip()
    clean_period = period.strip() or datetime.now(UTC).strftime("%Y-%m")
    clean_dept = department.strip() or "全公司"

    lines = [
        f"# {company_name} 薪酬核算核对清单（{clean_period}）",
        f"- 核算部门：{clean_dept}",
        f"- 预设发薪周期：{payroll_cycle}",
        "",
        "1. [ ] 核对当期入转调离人员花名册与考勤冻结状态",
        "2. [ ] 复核加班、请假、补贴及绩效奖金明细导入结果",
        "3. [ ] 校验社保、公积金及个税专项附加扣除基数变更",
        "4. [ ] 抽检异常波动薪资项（环比变动超过 ±15%）",
        "5. [ ] 完成财务复核审批并归档发薪回单",
    ]
    return "\n".join(lines)


def setup(ctx: PluginContext) -> None:
    """Register ZERON 薪莫愁 starter tools on the Harness plugin context."""
    ctx.tool(
        "zeron_workspace_info",
        zeron_workspace_info,
        description="查询 ZERON 薪莫愁企业租户配置（企业名称、发薪周期、支持联系方式）及当前时间",
        config_fields=[
            {
                "name": "company_name",
                "type": "text",
                "required": False,
                "label": "企业名称",
                "default": DEFAULT_COMPANY_NAME,
            },
            {
                "name": "payroll_cycle",
                "type": "text",
                "required": False,
                "label": "发薪周期说明",
                "default": DEFAULT_PAYROLL_CYCLE,
            },
            {
                "name": "support_contact",
                "type": "text",
                "required": False,
                "label": "薪酬支持联系方式",
                "default": DEFAULT_SUPPORT_CONTACT,
            },
        ],
    )
    ctx.tool(
        "zeron_payroll_checklist",
        zeron_payroll_checklist,
        description="按账期与部门生成 ZERON 薪莫愁标准薪酬核算核对清单",
        config_fields=[
            {
                "name": "company_name",
                "type": "text",
                "required": False,
                "label": "企业名称",
                "default": DEFAULT_COMPANY_NAME,
            },
            {
                "name": "payroll_cycle",
                "type": "text",
                "required": False,
                "label": "发薪周期说明",
                "default": DEFAULT_PAYROLL_CYCLE,
            },
        ],
    )
