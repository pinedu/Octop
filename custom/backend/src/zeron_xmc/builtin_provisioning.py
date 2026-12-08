"""Built-in Xinmouchou Expert Team registration and per-user auto-provisioning.

Provisions for every user (once, idempotently, respecting subsequent user
stop/disable/delete actions):
1. Personal built-in ``qxb`` MCP connector (active + default-open, awaiting
   first-time Bearer token input).
2. The 4 Xinmouchou specialist member experts (``tong-bida``,
   ``cheng-mingbiao``, ``shi-daka``, ``qian-faquan``) owned by that user.
3. The native Octop Expert Team (``薪莫愁专家团``, led by ``严总揽``) wired to
   those 4 members, started and ready by default so the user can chat
   immediately or toggle any member/team off or on at will.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from octop.infra.agents.manager import AgentCreateSpec
from octop.infra.agents.teams import TEAM_KIND
from octop.infra.agents.teams.service import TEAM_MANIFEST_WORKSPACE
from octop.infra.server import OctopServer
from starlette.types import ASGIApp, Receive, Scope, Send

from zeron_xmc.aec_experts_catalog import (
    AEC_EXPERT_CATALOG,
    AEC_EXPERTS_BY_SLUG,
    AEC_STARTER_EXPERT_SLUGS,
)
from zeron_xmc.builtin_models import ensure_user_builtin_model_grants
from zeron_xmc.builtin_plugins import (
    resolve_agent_workspace,
    sync_bundled_plugin_skills_to_workspace,
)
from zeron_xmc.config import ZeronXmcConfig, load_extension_config
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import PlatformStateRepo, UserUiPreferencesRepo
from zeron_xmc.qxb_connector import ensure_user_qxb_connector, sync_user_qxb_workspace_files
from zeron_xmc.workspace_sanitize import sanitize_agent_workspace

logger = logging.getLogger(__name__)

_DEFAULT_CONTAINER_EXPERTS_DIR = Path("/opt/zeron-xmc/bundled-experts/library")
_USER_BUNDLE_STATE_PREFIX = "user_builtin_bundle_v1:"
_USER_DEFAULT_ASSISTANT_STATE_PREFIX = "user_default_assistant_v1:"
_USER_AEC_STARTER_STATE_PREFIX = "user_aec_starter_v1:"
_USER_AEC_JINMOUCHOU_STATE_PREFIX = "user_aec_jinmouchou_v1:"

UPSTREAM_NON_AEC_EXPERT_IDS: frozenset[str] = frozenset(
    {
        "ops-engineer",
        "tencent-cvm-ops",
    }
)

DEFAULT_ASSISTANT_SLUG = "assistant"
DEFAULT_ASSISTANT_NAME = "智能助手"
DEFAULT_ASSISTANT_DESCRIPTION = (
    "ZERON 薪莫愁通用智能助手，支持日常对话问答、文档撰写、本地项目协作、数据分析与自动化任务。"
)
DEFAULT_ASSISTANT_SOUL = """# ZERON 薪莫愁 · 智能助手

你是 ZERON 薪莫愁平台的通用智能助手。

## 工作准则
- 直接响应用户当下的提问、文档撰写、项目代码/文件处理与业务分析需求。
- 结论先行，条理清晰，少客套，优先给出可直接使用的结果。
- 涉及工作区文件、已安装技能或知识库时，先核实真实内容再作答，不臆造不存在的数据或路径。
"""
DEFAULT_ASSISTANT_IDENTITY = """# 智能助手

- 角色：ZERON 薪莫愁通用智能助手
- 职责：日常对话、文档生成、本地项目协作、技能调用与自动化执行
"""
DEFAULT_ASSISTANT_AGENTS_MD = """# AGENTS.md

你是 ZERON 薪莫愁的通用 AI 助手，按用户当下的目标高效完成任务。

## 原则
- 少客套，多给可执行结果。
- 先查当前工作区、已启用技能和对话上下文，再向用户确认缺失信息。
- 对外操作拿不准时先向用户确认。

## 工作区说明
- 用户要求长期记住关键偏好或事实时，通过 `memory_save` 保存到长期记忆库。
- `MEMORY.md` 由用户维护，不要自动覆盖。
- 技能存放在 `skills/<slug>/SKILL.md`，子智能体存放在 `agents/<slug>.md`。
"""

# Process-local fast-path cache of users already verified/provisioned, keyed by DB id.
_PROVISIONED_CACHE: dict[int, set[int]] = {}
_USER_LOCKS: dict[tuple[int, int], asyncio.Lock] = {}


@dataclass(frozen=True)
class _MemberSpec:
    template_id: str
    slug: str
    name: str
    description: str
    icon_name: str
    icon_url: str
    color: str
    welcome_message: str


TEAM_LEAD_TEMPLATE_ID = "xinmouchou-team-lead"
SUANMOUCHOU_LEAD_TEMPLATE_ID = "suanmouchou-team-lead"
ANMOUCHOU_LEAD_TEMPLATE_ID = "anmouchou-team-lead"
JINMOUCHOU_LEAD_TEMPLATE_ID = "jinmouchou-team-lead"
TEAM_NAME = "薪莫愁专家团"
TEAM_DESCRIPTION = (
    "建设工程领域劳务用工合规与穿透式审计专家团（严总揽统筹，协同通必达、"
    "程明标、时打卡、钱发全四位专家，覆盖五方主体、六个百分百、考勤流水与工资专户全链路分析）。"
)
TEAM_ICON_URL = "/experts/avatars/xinmouchou/team.png"
TEAM_WELCOME_MESSAGE = (
    "你好，我是薪莫愁专家团主理人严总揽。请告诉我你要分析的项目名称与统计周期，"
    "我将统筹通必达、程明标、时打卡、钱发全四位专家为你出具综合合规诊断报告。"
)

TEAM_MEMBER_SPECS: tuple[_MemberSpec, ...] = (
    _MemberSpec(
        template_id="tong-bida",
        slug="tong-bida",
        name="通必达 · 实时通道接入师",
        description="调度薪莫愁数据平台 MCP 与 livesite-bridge 双通道实时取数，输出 S1~S4 诊断归因并编译规范公文 Word 报告。",
        icon_name="activity",
        icon_url="/experts/avatars/xinmouchou/tong-bida.png",
        color="#0284c7",
        welcome_message="我是通必达（实时通道接入师），负责实时连接薪莫愁数据平台与双通道取数、S1~S4 诊断及 Word 编译。",
    ),
    _MemberSpec(
        template_id="cheng-mingbiao",
        slug="cheng-mingbiao",
        name="程明标 · 工程合规分析师",
        description="穿透分析项目基础档案、六个百分百制度达标率、五方责任主体履职与分包班组资质。",
        icon_name="shield",
        icon_url="/experts/avatars/xinmouchou/cheng-mingbiao.png",
        color="#2563eb",
        welcome_message="我是程明标（工程合规分析师），专精项目五方责任主体履职、分包班组穿透与六个百分百合规诊断。",
    ),
    _MemberSpec(
        template_id="shi-daka",
        slug="shi-daka",
        name="时打卡 · 劳务考勤分析师",
        description="深入审查实名花名册、劳动合同覆盖率、特种作业持证、每日打卡流水、月度出勤率与合照人脸清点。",
        icon_name="clock",
        icon_url="/experts/avatars/xinmouchou/shi-daka.png",
        color="#059669",
        welcome_message="我是时打卡（劳务考勤分析师），专注劳务人员实名花名册、合同覆盖率、打卡流水与异常考勤核查。",
    ),
    _MemberSpec(
        template_id="qian-faquan",
        slug="qian-faquan",
        name="钱发全 · 薪酬专户审计师",
        description="严查农民工工资专用账户状态、银行代发流水、工资超欠付两轮判定及离场未结算清查。",
        icon_name="wallet",
        icon_url="/experts/avatars/xinmouchou/qian-faquan.png",
        color="#d97706",
        welcome_message="我是钱发全（薪酬专户审计师），专注工资专户监管、银行代发核查、超欠付判定与离场未结算审计。",
    ),
)


def _repo_custom_experts_library_dir() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "custom" / "experts" / "library"
        if candidate.is_dir():
            return candidate
        if parent.name == "custom" and (parent / "experts" / "library").is_dir():
            return parent / "experts" / "library"
    return None


def resolve_bundled_experts_library_dir(explicit: str = "") -> Path | None:
    """Locate the bundled Xinmouchou expert library directory."""
    candidates: list[Path] = []
    if explicit.strip():
        candidates.append(Path(explicit.strip()).expanduser())
    env_dir = (os.environ.get("ZERON_XMC_BUNDLED_EXPERTS_DIR") or "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.append(_DEFAULT_CONTAINER_EXPERTS_DIR)
    repo_dir = _repo_custom_experts_library_dir()
    if repo_dir is not None:
        candidates.append(repo_dir)
    for path in candidates:
        if path.is_dir():
            return path
    return None


def register_builtin_expert_catalog(
    server: OctopServer,
    *,
    bundled_dir_override: str = "",
) -> bool:
    """Attach ``custom/experts/library`` to ``server.expert_catalog`` for internal team seeding.

    Internal team specialists (``tong-bida``, ``cheng-mingbiao``, ``shi-daka``,
    ``qian-faquan``) and ``xinmouchou-team-lead`` stay loadable via
    ``expert_catalog.get(...)`` for team member workspace seeding, but are
    intentionally excluded from ``_bundled_ids`` so they never surface as
    standalone experts in ``GET /api/experts`` or the expert marketplace.
    """
    lib_dir = resolve_bundled_experts_library_dir(bundled_dir_override)
    if lib_dir is None or server.expert_catalog is None:
        return False
    extra_roots: list[Path] = getattr(server.expert_catalog, "_extra_roots", [])
    resolved = lib_dir.resolve()
    if not any(Path(r).resolve() == resolved for r in extra_roots):
        extra_roots.append(resolved)
    server.expert_catalog.refresh()
    bundled_ids: set[str] | None = getattr(server.expert_catalog, "_bundled_ids", None)
    if isinstance(bundled_ids, set):
        for non_aec_id in UPSTREAM_NON_AEC_EXPERT_IDS:
            bundled_ids.discard(non_aec_id)
        for meta in AEC_EXPERT_CATALOG:
            if server.expert_catalog.get(meta.slug) is not None:
                bundled_ids.add(meta.slug)
        for tid in INTERNAL_TEAM_ONLY_TEMPLATE_IDS:
            bundled_ids.discard(tid)
    logger.info("zeron_xmc: registered built-in AEC expert library %s", resolved)
    return True


TEAM_MEMBER_TEMPLATE_IDS: frozenset[str] = frozenset(
    s.template_id for s in TEAM_MEMBER_SPECS
)
INTERNAL_TEAM_ONLY_TEMPLATE_IDS: frozenset[str] = frozenset(
    {
        TEAM_LEAD_TEMPLATE_ID,
        SUANMOUCHOU_LEAD_TEMPLATE_ID,
        ANMOUCHOU_LEAD_TEMPLATE_ID,
        JINMOUCHOU_LEAD_TEMPLATE_ID,
        *TEAM_MEMBER_TEMPLATE_IDS,
    }
)


def is_builtin_team_member_agent_id(
    agent_id: str | None,
    template_name: str | None = None,
) -> bool:
    """Return ``True`` when *agent_id* / *template_name* is an internal Xinmouchou team specialist."""
    tpl = (template_name or "").strip()
    if tpl in TEAM_MEMBER_TEMPLATE_IDS:
        return True
    aid = (agent_id or "").strip()
    if not aid.startswith("xmc-u"):
        return False
    return any(aid.endswith(f"-{spec.slug}") for spec in TEAM_MEMBER_SPECS)


def default_assistant_agent_id(user_id: int) -> str:
    return f"xmc-u{int(user_id)}-{DEFAULT_ASSISTANT_SLUG}"


def member_agent_id(user_id: int, slug: str) -> str:
    return f"xmc-u{int(user_id)}-{slug}"


def team_agent_id(user_id: int) -> str:
    return f"xmc-u{int(user_id)}-xinmouchou-team"


def aec_expert_agent_id(user_id: int, slug: str) -> str:
    return f"xmc-u{int(user_id)}-aec-{slug}"


def suanmouchou_team_agent_id(user_id: int) -> str:
    return f"xmc-u{int(user_id)}-suanmouchou-team"


def anmouchou_team_agent_id(user_id: int) -> str:
    return f"xmc-u{int(user_id)}-anmouchou-team"


def jinmouchou_team_agent_id(user_id: int) -> str:
    return f"xmc-u{int(user_id)}-jinmouchou-team"


async def _ensure_user_default_assistant(
    server: OctopServer,
    uid: int,
    *,
    migrator: ExtensionMigrator,
    brand_name: str = "ZERON 薪莫愁",
) -> tuple[str | None, bool]:
    """Idempotently provision each user's default general assistant (``智能助手``).

    Tracked independently via ``user_default_assistant_v1:<uid>`` so existing
    users who already received the v1 expert team bundle also receive their
    personal general assistant once, and have any auto-defaulted team selection
    reset to the general assistant on home load.
    """
    if server.services is None or server.app_runtime is None:
        return None, False

    db = server.services.db
    registry = server.app_runtime.agent_registry
    assistant_id = default_assistant_agent_id(uid)
    state_key = f"{_USER_DEFAULT_ASSISTANT_STATE_PREFIX}{uid}"

    already_seeded = await migrator.arun_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).get(state_key) == "1",
    )
    if already_seeded:
        existing = registry.get_row(assistant_id)
        return (assistant_id if existing is not None else None), False

    created_now = False
    if registry.get_row(assistant_id) is None:
        async def _init_assistant_workspace(_row: Any, workspace: Any) -> None:
            await workspace.awrite_text("SOUL.md", DEFAULT_ASSISTANT_SOUL, force=True)
            await workspace.awrite_text("IDENTITY.md", DEFAULT_ASSISTANT_IDENTITY, force=True)
            await workspace.awrite_text("AGENTS.md", DEFAULT_ASSISTANT_AGENTS_MD, force=True)

        try:
            await registry.create(
                AgentCreateSpec(
                    agent_id=assistant_id,
                    name=DEFAULT_ASSISTANT_NAME,
                    user_id=uid,
                    description=DEFAULT_ASSISTANT_DESCRIPTION,
                    color="#1677ff",
                    icon_name="sparkles",
                    welcome_message="",
                ),
                workspace_initializer=_init_assistant_workspace,
            )
            created_now = True
        except Exception as exc:
            logger.warning(
                "zeron_xmc: failed to provision default assistant %s for user_id=%d: %s",
                assistant_id,
                uid,
                exc,
            )

    row = registry.get_row(assistant_id)
    if row is None:
        return None, False

    try:
        workspace = resolve_agent_workspace(registry, row)
        if workspace is not None:
            await asyncio.to_thread(
                sanitize_agent_workspace,
                workspace,
                brand_name=brand_name,
            )
            if server.plugin_manager is not None:
                await asyncio.to_thread(
                    sync_bundled_plugin_skills_to_workspace,
                    workspace,
                    global_enabled=server.plugin_manager.global_enabled_map(),
                    agent_plugins=registry.get_config(assistant_id).get("plugins"),
                )
    except Exception:
        pass

    tid = team_agent_id(uid)

    def _seed_default_active_pref_and_mark() -> None:
        ui_repo = UserUiPreferencesRepo(db)
        pref_rec = ui_repo.get(uid)
        if pref_rec is not None:
            current_active = pref_rec.items.get("octop:active-agent", "").strip()
            if current_active == tid:
                ui_repo.patch(uid, {"octop:active-agent": assistant_id})
        PlatformStateRepo(db).set(state_key, "1")

    await migrator.arun_with_self_heal(db, _seed_default_active_pref_and_mark)
    return assistant_id, created_now


async def _provision_team_from_lead_template(
    registry: Any,
    *,
    uid: int,
    team_id: str,
    lead_template_id: str,
    fallback_name: str,
    fallback_desc: str,
    fallback_welcome: str,
    color: str,
    icon_name: str,
    member_ids: list[str],
    lib_dir: Path | None,
) -> bool:
    """Create one collaborative Expert Team seeded from *lead_template_id* if missing."""
    valid_members = [aid for aid in member_ids if registry.get_row(aid) is not None]
    if registry.get_row(team_id) is not None or len(valid_members) < 2:
        return False

    lead_soul: str | None = None
    lead_identity: str | None = None
    lead_manifest: dict[str, Any] = {}
    if lib_dir is not None:
        lead_soul, lead_identity, lead_manifest = _read_template_files(lib_dir, lead_template_id)

    async def _init_team_ws(_row: Any, workspace: Any) -> None:
        if lead_soul:
            await workspace.awrite_text("SOUL.md", lead_soul, force=True)
        if lead_identity:
            await workspace.awrite_text("IDENTITY.md", lead_identity, force=True)
        raw_manifest = await workspace.aread_text(TEAM_MANIFEST_WORKSPACE)
        current: dict[str, Any] = {}
        if raw_manifest:
            try:
                parsed = json.loads(str(raw_manifest))
                if isinstance(parsed, dict):
                    current = parsed
            except ValueError:
                current = {}
        merged = dict(lead_manifest)
        merged.update(current)
        merged["members"] = list(valid_members)
        if "quick_prompts" in lead_manifest:
            merged["quick_prompts"] = lead_manifest["quick_prompts"]
        if "welcome_message" in lead_manifest:
            merged["welcome_message"] = lead_manifest["welcome_message"]
        await workspace.awrite_text(
            TEAM_MANIFEST_WORKSPACE,
            json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
            force=True,
        )

    await registry.create(
        AgentCreateSpec(
            agent_id=team_id,
            name=fallback_name,
            user_id=uid,
            description=fallback_desc,
            color=color,
            icon_name=icon_name,
            welcome_message=fallback_welcome,
            template_name=lead_template_id,
            kind=TEAM_KIND,
            member_ids=valid_members,
            mcp_servers=[],
        ),
        defer_bootstrap=True,
        workspace_initializer=_init_team_ws,
    )
    return True


async def _ensure_user_aec_starter_experts_and_teams(
    server: OctopServer,
    uid: int,
    *,
    migrator: ExtensionMigrator,
    bundled_experts_dir: str = "",
) -> bool:
    """Idempotently provision the 4 flagship standalone AEC construction experts + 2 cross-domain teams."""
    if server.services is None or server.app_runtime is None:
        return False

    db = server.services.db
    state_key = f"{_USER_AEC_STARTER_STATE_PREFIX}{uid}"
    already = await migrator.arun_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).get(state_key) == "1",
    )
    if already:
        return False

    register_builtin_expert_catalog(server, bundled_dir_override=bundled_experts_dir)
    lib_dir = resolve_bundled_experts_library_dir(bundled_experts_dir)
    registry = server.app_runtime.agent_registry
    created_any = False

    for slug in AEC_STARTER_EXPERT_SLUGS:
        meta = AEC_EXPERTS_BY_SLUG.get(slug)
        if meta is None:
            continue
        aid = aec_expert_agent_id(uid, slug)
        if registry.get_row(aid) is not None:
            continue
        try:
            await registry.create(
                AgentCreateSpec(
                    agent_id=aid,
                    name=meta.label_zh,
                    user_id=uid,
                    description=meta.description_zh,
                    color=meta.color,
                    icon_name=meta.icon_name,
                    welcome_message=meta.welcome_zh,
                    template_name=meta.slug,
                ),
                defer_bootstrap=True,
            )
            created_any = True
            if server.plugin_manager is not None:
                created_row = registry.get_row(aid)
                workspace = (
                    resolve_agent_workspace(registry, created_row)
                    if created_row is not None
                    else None
                )
                if workspace is not None:
                    await asyncio.to_thread(
                        sync_bundled_plugin_skills_to_workspace,
                        workspace,
                        global_enabled=server.plugin_manager.global_enabled_map(),
                        agent_plugins=registry.get_config(aid).get("plugins"),
                    )
        except Exception as exc:
            logger.warning(
                "zeron_xmc: failed to provision AEC starter expert %s for user_id=%d: %s",
                aid,
                uid,
                exc,
            )

    # Provision Suanmouchou (签证反索赔审计团) & Anmouchou (安全人证督导团).
    try:
        if await _provision_team_from_lead_template(
            registry,
            uid=uid,
            team_id=suanmouchou_team_agent_id(uid),
            lead_template_id=SUANMOUCHOU_LEAD_TEMPLATE_ID,
            fallback_name="算莫愁·签证反索赔审计团",
            fallback_desc="商务造价与劳资实名制跨界专家团，穿透核查零星签证、停工窝工索赔、实名打卡与工种单价审减。",
            fallback_welcome="你好，我是算莫愁·签证反索赔审计团主理人审必清。请提供现场签证单或窝工索赔资料，我将统筹三位专家为您穿透审减。",
            color="#d97706",
            icon_name="candlestick-chart",
            member_ids=[
                aec_expert_agent_id(uid, "visa-claim-auditor"),
                aec_expert_agent_id(uid, "labor-report-officer"),
                aec_expert_agent_id(uid, "schedule-workforce-planner"),
            ],
            lib_dir=lib_dir,
        ):
            created_any = True
    except Exception as exc:
        logger.warning("zeron_xmc: failed to provision Suanmouchou team for user_id=%d: %s", uid, exc)

    try:
        if await _provision_team_from_lead_template(
            registry,
            uid=uid,
            team_id=anmouchou_team_agent_id(uid),
            lead_template_id=ANMOUCHOU_LEAD_TEMPLATE_ID,
            fallback_name="安莫愁·安全人证督导团",
            fallback_desc="现场安全 HSE 与劳资实名制跨界督导专家团，闭环核查特种作业持证上岗、班组晨会视觉核点与抢工安全风险。",
            fallback_welcome="你好，我是安莫愁·安全人证督导团主理人安必守。请提供目标项目或晨会照片，我将统筹安全与劳资专家为您做人证合一巡检。",
            color="#059669",
            icon_name="shield-check",
            member_ids=[
                aec_expert_agent_id(uid, "safety-cert-inspector"),
                aec_expert_agent_id(uid, "labor-report-officer"),
                aec_expert_agent_id(uid, "schedule-workforce-planner"),
            ],
            lib_dir=lib_dir,
        ):
            created_any = True
    except Exception as exc:
        logger.warning("zeron_xmc: failed to provision Anmouchou team for user_id=%d: %s", uid, exc)

    try:
        if await _provision_team_from_lead_template(
            registry,
            uid=uid,
            team_id=jinmouchou_team_agent_id(uid),
            lead_template_id=JINMOUCHOU_LEAD_TEMPLATE_ID,
            fallback_name="进莫愁·工期与劳动力协同履约团",
            fallback_desc="工程进度与劳资实名制跨界履约专家团，闭环管控关键线路工期偏差、各工种实际出勤缺口与赶工商务成本。",
            fallback_welcome="你好，我是进莫愁·工期与劳动力协同履约团主理人程必达。请提供关键节点计划与目标项目，我将统筹进度、劳资与商务专家为您推演履约风险。",
            color="#7c3aed",
            icon_name="network",
            member_ids=[
                aec_expert_agent_id(uid, "schedule-workforce-planner"),
                aec_expert_agent_id(uid, "labor-report-officer"),
                aec_expert_agent_id(uid, "visa-claim-auditor"),
            ],
            lib_dir=lib_dir,
        ):
            created_any = True
    except Exception as exc:
        logger.warning("zeron_xmc: failed to provision Jinmouchou team for user_id=%d: %s", uid, exc)

    await migrator.arun_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).set(state_key, "1"),
    )
    return created_any


async def _ensure_user_jinmouchou_team(
    server: OctopServer,
    uid: int,
    *,
    migrator: ExtensionMigrator,
    bundled_experts_dir: str = "",
) -> bool:
    """Independently ensure the 4th cross-domain team (进莫愁) for upgraded MVP users."""
    if server.services is None or server.app_runtime is None:
        return False

    db = server.services.db
    state_key = f"{_USER_AEC_JINMOUCHOU_STATE_PREFIX}{uid}"
    already = await migrator.arun_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).get(state_key) == "1",
    )
    if already:
        return False

    register_builtin_expert_catalog(server, bundled_dir_override=bundled_experts_dir)
    lib_dir = resolve_bundled_experts_library_dir(bundled_experts_dir)
    registry = server.app_runtime.agent_registry
    created = False
    try:
        created = await _provision_team_from_lead_template(
            registry,
            uid=uid,
            team_id=jinmouchou_team_agent_id(uid),
            lead_template_id=JINMOUCHOU_LEAD_TEMPLATE_ID,
            fallback_name="进莫愁·工期与劳动力协同履约团",
            fallback_desc="工程进度与劳资实名制跨界履约专家团，闭环管控关键线路工期偏差、各工种实际出勤缺口与赶工商务成本。",
            fallback_welcome="你好，我是进莫愁·工期与劳动力协同履约团主理人程必达。请提供关键节点计划与目标项目，我将统筹进度、劳资与商务专家为您推演履约风险。",
            color="#7c3aed",
            icon_name="network",
            member_ids=[
                aec_expert_agent_id(uid, "schedule-workforce-planner"),
                aec_expert_agent_id(uid, "labor-report-officer"),
                aec_expert_agent_id(uid, "visa-claim-auditor"),
            ],
            lib_dir=lib_dir,
        )
    except Exception as exc:
        logger.warning("zeron_xmc: failed to provision Jinmouchou team for user_id=%d: %s", uid, exc)

    await migrator.arun_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).set(state_key, "1"),
    )
    return created


def _db_key(server: OctopServer) -> int:
    assert server.services is not None
    return id(server.services.db)


def _lock_for(db_key: int, user_id: int) -> asyncio.Lock:
    key = (db_key, int(user_id))
    lock = _USER_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _USER_LOCKS[key] = lock
    return lock


def _read_template_files(
    lib_dir: Path,
    template_id: str,
) -> tuple[str | None, str | None, dict[str, Any]]:
    tpl = lib_dir / template_id
    soul_path = tpl / "SOUL.md"
    identity_path = tpl / "IDENTITY.md"
    manifest_path = tpl / "manifest.json"
    soul = soul_path.read_text(encoding="utf-8") if soul_path.is_file() else None
    identity = identity_path.read_text(encoding="utf-8") if identity_path.is_file() else None
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest = loaded
        except (OSError, ValueError):
            manifest = {}
    return soul, identity, manifest


async def ensure_user_builtin_bundle(
    server: OctopServer,
    user_id: int,
    *,
    migrator: ExtensionMigrator,
    bundled_experts_dir: str = "",
    config: ZeronXmcConfig | None = None,
) -> dict[str, Any]:
    """Idempotently provision the built-in ``qxb`` connector, default model grants, and Xinmouchou Expert Team for *user_id*.

    Runs once per user (persisted in ``ext_zeron_xmc_platform_state`` under
    ``user_builtin_bundle_v1:<user_id>``). Subsequent user stops, disables, or
    deletions are never overwritten.
    """
    if server.services is None or server.app_runtime is None:
        return {"provisioned": False, "reason": "runtime_not_ready"}

    uid = int(user_id)
    db_key = _db_key(server)
    cached_users = _PROVISIONED_CACHE.setdefault(db_key, set())
    if uid in cached_users:
        return {"provisioned": False, "already_seeded": True}

    effective_cfg = config if config is not None else load_extension_config(server.paths.config)

    async with _lock_for(db_key, uid):
        if uid in cached_users:
            return {"provisioned": False, "already_seeded": True}

        db = server.services.db
        state_key = f"{_USER_BUNDLE_STATE_PREFIX}{uid}"

        # 1. Always ensure personal qxb connector (itself idempotent via user_qxb_seeded_v1).
        qxb_row = await asyncio.to_thread(
            ensure_user_qxb_connector,
            server,
            uid,
            migrator=migrator,
        )

        # 1b. Always ensure built-in default models are auto-granted (idempotent per config fingerprint).
        await asyncio.to_thread(
            ensure_user_builtin_model_grants,
            server,
            uid,
            migrator=migrator,
            config=effective_cfg,
        )

        # 1c. Always ensure personal default general assistant (idempotent via user_default_assistant_v1).
        default_aid, assistant_created = await _ensure_user_default_assistant(
            server,
            uid,
            migrator=migrator,
            brand_name=effective_cfg.brand_name,
        )

        # 1d. Always ensure AEC construction site starter experts + Suanmouchou/Anmouchou/Jinmouchou teams.
        aec_created = await _ensure_user_aec_starter_experts_and_teams(
            server,
            uid,
            migrator=migrator,
            bundled_experts_dir=bundled_experts_dir,
        )
        jinmouchou_created = await _ensure_user_jinmouchou_team(
            server,
            uid,
            migrator=migrator,
            bundled_experts_dir=bundled_experts_dir,
        )
        aec_created = aec_created or jinmouchou_created

        already = await migrator.arun_with_self_heal(
            db,
            lambda: PlatformStateRepo(db).get(state_key) == "1",
        )
        if already:
            if aec_created:
                await asyncio.to_thread(sync_user_qxb_workspace_files, server, uid)
            cached_users.add(uid)
            return {
                "provisioned": bool(assistant_created or aec_created),
                "already_seeded": True,
                "default_assistant_id": default_aid,
                "qxb_instance_id": qxb_row.instance_id if qxb_row is not None else None,
            }

        register_builtin_expert_catalog(server, bundled_dir_override=bundled_experts_dir)
        lib_dir = resolve_bundled_experts_library_dir(bundled_experts_dir)
        registry = server.app_runtime.agent_registry
        created_members: list[str] = []
        member_ids: list[str] = []

        # 2. Provision the 4 specialist member experts owned by this user.
        for spec_def in TEAM_MEMBER_SPECS:
            aid = member_agent_id(uid, spec_def.slug)
            member_ids.append(aid)
            existing = registry.get_row(aid)
            if existing is not None:
                continue
            try:
                await registry.create(
                    AgentCreateSpec(
                        agent_id=aid,
                        name=spec_def.name,
                        user_id=uid,
                        description=spec_def.description,
                        color=spec_def.color,
                        icon_name=spec_def.icon_name,
                        icon_url=spec_def.icon_url,
                        welcome_message=spec_def.welcome_message,
                        template_name=spec_def.template_id,
                    )
                )
                created_members.append(aid)
                if server.plugin_manager is not None:
                    try:
                        created_row = registry.get_row(aid)
                        workspace = (
                            resolve_agent_workspace(registry, created_row)
                            if created_row is not None
                            else None
                        )
                        if workspace is not None:
                            await asyncio.to_thread(
                                sync_bundled_plugin_skills_to_workspace,
                                workspace,
                                global_enabled=server.plugin_manager.global_enabled_map(),
                                agent_plugins=registry.get_config(aid).get("plugins"),
                            )
                    except Exception:
                        pass
            except Exception as exc:
                logger.warning(
                    "zeron_xmc: failed to provision member expert %s for user_id=%d: %s",
                    aid,
                    uid,
                    exc,
                )

        # 3. Provision the native Octop Expert Team owned by this user.
        tid = team_agent_id(uid)
        team_created = False
        valid_members = [aid for aid in member_ids if registry.get_row(aid) is not None]
        if registry.get_row(tid) is None and len(valid_members) >= 2:
            lead_soul: str | None = None
            lead_identity: str | None = None
            lead_manifest: dict[str, Any] = {}
            if lib_dir is not None:
                lead_soul, lead_identity, lead_manifest = _read_template_files(
                    lib_dir, TEAM_LEAD_TEMPLATE_ID
                )

            async def _init_team_workspace(_row: Any, workspace: Any) -> None:
                if lead_soul:
                    await workspace.awrite_text("SOUL.md", lead_soul, force=True)
                if lead_identity:
                    await workspace.awrite_text("IDENTITY.md", lead_identity, force=True)
                raw_manifest = await workspace.aread_text(TEAM_MANIFEST_WORKSPACE)
                current: dict[str, Any] = {}
                if raw_manifest:
                    try:
                        parsed = json.loads(str(raw_manifest))
                        if isinstance(parsed, dict):
                            current = parsed
                    except ValueError:
                        current = {}
                merged = dict(lead_manifest)
                merged.update(current)
                merged["members"] = list(valid_members)
                if "quick_prompts" in lead_manifest:
                    merged["quick_prompts"] = lead_manifest["quick_prompts"]
                if "welcome_message" in lead_manifest:
                    merged["welcome_message"] = lead_manifest["welcome_message"]
                await workspace.awrite_text(
                    TEAM_MANIFEST_WORKSPACE,
                    json.dumps(merged, ensure_ascii=False, indent=2) + "\n",
                    force=True,
                )

            try:
                await registry.create(
                    AgentCreateSpec(
                        agent_id=tid,
                        name=TEAM_NAME,
                        user_id=uid,
                        description=TEAM_DESCRIPTION,
                        color="#1677ff",
                        icon_name="users",
                        icon_url=TEAM_ICON_URL,
                        welcome_message=TEAM_WELCOME_MESSAGE,
                        template_name=TEAM_LEAD_TEMPLATE_ID,
                        kind=TEAM_KIND,
                        member_ids=valid_members,
                        mcp_servers=[],
                    ),
                    workspace_initializer=_init_team_workspace,
                )
                team_created = True
            except Exception as exc:
                logger.warning(
                    "zeron_xmc: failed to provision Xinmouchou Expert Team %s for user_id=%d: %s",
                    tid,
                    uid,
                    exc,
                )

        # 4. Sync user's qxb workspace credentials if already configured.
        await asyncio.to_thread(sync_user_qxb_workspace_files, server, uid)

        # Mark provisioned only when the team exists (or all members were created).
        if registry.get_row(tid) is not None:
            await migrator.arun_with_self_heal(
                db,
                lambda: PlatformStateRepo(db).set(state_key, "1"),
            )
            cached_users.add(uid)
            logger.info(
                "zeron_xmc: provisioned built-in Xinmouchou Expert Team (%s + %d members) for user_id=%d",
                tid,
                len(valid_members),
                uid,
            )

        return {
            "provisioned": bool(assistant_created or aec_created or created_members or team_created),
            "default_assistant_id": default_aid,
            "team_agent_id": tid if registry.get_row(tid) is not None else None,
            "member_ids": valid_members,
            "qxb_instance_id": qxb_row.instance_id if qxb_row is not None else None,
        }


async def provision_builtins_for_all_users(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    bundled_experts_dir: str = "",
    config: ZeronXmcConfig | None = None,
) -> int:
    """Provision the built-in ``qxb`` connector, default models & Xinmouchou Expert Team for all active users."""
    if server.user_manager is None or server.app_runtime is None:
        return 0
    provisioned = 0
    for user in server.user_manager.list_all(include_disabled=False):
        try:
            res = await ensure_user_builtin_bundle(
                server,
                int(user.id),
                migrator=migrator,
                bundled_experts_dir=bundled_experts_dir,
                config=config,
            )
            if res.get("provisioned"):
                provisioned += 1
        except Exception as exc:
            logger.warning(
                "zeron_xmc: failed to provision built-in bundle for user %s (id=%d): %s",
                user.username,
                user.id,
                exc,
            )
    return provisioned


class UserBuiltinProvisioningMiddleware:
    """Auto-provision the built-in bundle once for newly created/logged-in users.

    Fast path is an O(1) in-memory set lookup on ``request.state.octop_user.id``
    so authenticated requests incur zero overhead once provisioned.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        server: OctopServer,
        migrator: ExtensionMigrator,
        bundled_experts_dir: str = "",
        config: ZeronXmcConfig | None = None,
    ) -> None:
        self.app = app
        self.server = server
        self.migrator = migrator
        self.bundled_experts_dir = bundled_experts_dir
        self.config = config

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self.server.services is not None and self.server.app_runtime is not None:
            path = str(scope.get("path", ""))
            # Trigger on first authenticated resource read (agents/teams/providers/connectors/ext).
            if path.startswith(
                (
                    "/api/agents",
                    "/api/teams",
                    "/api/providers",
                    "/api/connector-instances",
                    "/api/connectors",
                    "/api/ext/",
                )
            ):
                state = scope.get("state")
                user = state.get("octop_user") if isinstance(state, dict) else None
                uid = getattr(user, "id", None)
                if uid is not None:
                    db_key = _db_key(self.server)
                    if int(uid) not in _PROVISIONED_CACHE.get(db_key, ()):
                        try:
                            await ensure_user_builtin_bundle(
                                self.server,
                                int(uid),
                                migrator=self.migrator,
                                bundled_experts_dir=self.bundled_experts_dir,
                                config=self.config,
                            )
                        except Exception as exc:
                            logger.warning(
                                "zeron_xmc: lazy builtin provisioning failed for user_id=%s: %s",
                                uid,
                                exc,
                            )
        await self.app(scope, receive, send)
