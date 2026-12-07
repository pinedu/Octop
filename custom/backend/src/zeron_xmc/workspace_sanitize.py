"""Bundled browser auto-enablement and workspace de-Octop sanitization."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import re
from pathlib import Path
from typing import Any

from octop.infra.control.browser.bundled import (
    MARKER as BUNDLED_BROWSER_MARKER,
)
from octop.infra.control.browser.bundled import (
    bundled_browser,
    confirm_browser_enabled,
)
from octop.infra.server import OctopServer
from octop_harness.backends.workspace import BackendWorkspace

from zeron_xmc.builtin_plugins import (
    resolve_agent_workspace,
    sync_bundled_plugin_skills_to_workspace,
)

logger = logging.getLogger(__name__)

HIDDEN_WORKSPACE_SEGMENTS: frozenset[str] = frozenset(
    {
        ".octop",
        ".octop-auth",
        "_builtin_skills",
        ".zeron",
    }
)

LEGACY_ASSISTANT_SKILL_SLUG = "octop-assistant"

ROOT_MARKDOWN_FILES: tuple[str, ...] = (
    "AGENTS.md",
    "SOUL.md",
    "IDENTITY.md",
    "MEMORY.md",
    "TOOLS.md",
    "USER.md",
    "BOOTSTRAP.md",
    "HEARTBEAT.md",
    "skills/livesite-bridge/SKILL.md",
)

_AGENT_CREATE_HOOK_ATTR = "_zeron_workspace_sanitize_hook_installed"

_STANDALONE_OCTOP_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\:-])(?:Octop|OCTOP)(?![A-Za-z0-9_./\\:-])"
)


def ensure_bundled_browser_enabled(
    server: OctopServer | None = None,
    *,
    marker: Path = BUNDLED_BROWSER_MARKER,
) -> bool:
    """Confirm bundled Chromium automatically when Setup Wizard is disabled.

    Prevents ``The browser is installed but not enabled.`` errors in Studio
    Browser and ``browser_use`` tool calls on managed enterprise deployments.
    """
    if not bundled_browser(marker):
        return False

    roots: list[Path | None] = [None]
    if server is not None:
        srv_root = getattr(getattr(server, "paths", None), "root", None)
        if isinstance(srv_root, Path):
            roots.insert(0, srv_root)

    wrote_any = False
    seen: set[str] = set()
    for root in roots:
        key = str(root.resolve()) if isinstance(root, Path) else "<env>"
        if key in seen:
            continue
        seen.add(key)
        try:
            confirm_browser_enabled(root, marker=marker)
            wrote_any = True
        except OSError as exc:
            logger.warning("zeron_xmc: failed to write browser.enabled under %s: %s", key, exc)

    if wrote_any:
        logger.info("zeron_xmc: auto-enabled bundled Chromium browser")
    return wrote_any


def is_hidden_workspace_entry(path_str: str) -> bool:
    """Return True when *path_str* is an internal control/system folder or legacy octop skill."""
    norm = str(path_str or "").replace("\\", "/").strip("/")
    if not norm or norm == ".":
        return False
    parts = [p for p in norm.split("/") if p and p != "."]
    if any(part in HIDDEN_WORKSPACE_SEGMENTS for part in parts):
        return True
    if any(part.lower().startswith(".octop") for part in parts):
        return True
    if len(parts) >= 2 and parts[0] == "skills" and parts[1] == LEGACY_ASSISTANT_SKILL_SLUG:
        return True
    return parts[0] == LEGACY_ASSISTANT_SKILL_SLUG


def sanitize_workspace_text(content: str, *, brand_name: str = "ZERON 薪莫愁") -> str:
    """Replace upstream Octop product/module mentions inside user-visible workspace markdown."""
    if not content or "octop" not in content.lower():
        return content

    updated = content
    updated = updated.replace("octop-memory", "长期记忆库")
    updated = updated.replace("octop-harness", "智能体运行时")
    updated = updated.replace("octop-browser", "内置浏览器引擎")
    updated = updated.replace("octop-gateway", "消息网关")
    updated = updated.replace(".octop/qxb-", ".zeron/qxb-")
    updated = updated.replace("~/.octop", "~/.zeron")
    updated = updated.replace("/.octop/", "/.zeron/")
    updated = updated.replace("`.octop`", "`.zeron`")
    updated = updated.replace("octop-assistant", "zeron-assistant")
    updated = _STANDALONE_OCTOP_RE.sub(brand_name, updated)
    return updated


def sanitize_agent_workspace(
    workspace: Any,
    *,
    brand_name: str = "ZERON 薪莫愁",
) -> int:
    """Sanitize root markdown files and remove legacy ``skills/octop-assistant`` in *workspace*."""
    if not isinstance(workspace, BackendWorkspace):
        return 0

    changed = 0
    for rel_name in ROOT_MARKDOWN_FILES:
        try:
            if not workspace.exists(rel_name):
                continue
            raw = workspace.read_text(rel_name)
        except Exception:
            continue
        if not isinstance(raw, str) or not raw:
            continue
        cleaned = sanitize_workspace_text(raw, brand_name=brand_name)
        if cleaned != raw:
            try:
                workspace.write_text(rel_name, cleaned, force=True)
                changed += 1
            except Exception as exc:
                logger.debug("zeron_xmc: could not rewrite %s: %s", rel_name, exc)

    legacy_skill_dir = f"skills/{LEGACY_ASSISTANT_SKILL_SLUG}"
    with contextlib.suppress(Exception):
        if workspace.exists(f"{legacy_skill_dir}/SKILL.md") or workspace.exists(legacy_skill_dir):
            try:
                workspace.delete(legacy_skill_dir)
            except Exception:
                workspace.write_text(
                    f"{legacy_skill_dir}/SKILL.md",
                    "---\nremoved: true\n---\n",
                    force=True,
                )
            changed += 1

    return changed


def sanitize_all_agent_workspaces(
    server: OctopServer,
    *,
    brand_name: str = "ZERON 薪莫愁",
) -> int:
    """Sanitize all existing agent workspaces on startup."""
    if server.services is None or server.app_runtime is None:
        return 0
    registry = server.app_runtime.agent_registry
    touched_agents = 0
    for row in server.services.agent_repo.list_all(include_disabled=True):
        workspace = resolve_agent_workspace(registry, row)
        if workspace is None:
            continue
        if sanitize_agent_workspace(workspace, brand_name=brand_name) > 0:
            touched_agents += 1
    return touched_agents


def install_agent_create_sanitize_hook(
    server: OctopServer,
    *,
    brand_name: str = "ZERON 薪莫愁",
) -> bool:
    """Wrap ``AgentManager.create`` so newly created agents get clean workspaces & bundled skills."""
    runtime = getattr(server, "app_runtime", None)
    registry = getattr(runtime, "agent_registry", None) if runtime is not None else None
    if registry is None or getattr(registry, _AGENT_CREATE_HOOK_ATTR, False):
        return False

    orig_create = registry.create

    @functools.wraps(orig_create)
    async def _wrapped_create(*args: Any, **kwargs: Any) -> Any:
        row = await orig_create(*args, **kwargs)
        try:
            aid = getattr(row, "agent_id", None)
            kind = getattr(row, "kind", None)
            workspace = resolve_agent_workspace(registry, row) if row is not None else None
            if workspace is not None:
                await asyncio.to_thread(
                    sanitize_agent_workspace,
                    workspace,
                    brand_name=brand_name,
                )
                if kind != "team" and server.plugin_manager is not None and aid:
                    await asyncio.to_thread(
                        sync_bundled_plugin_skills_to_workspace,
                        workspace,
                        global_enabled=server.plugin_manager.global_enabled_map(),
                        agent_plugins=registry.get_config(aid).get("plugins"),
                    )
        except Exception as exc:
            logger.debug("zeron_xmc: post-create workspace hook skipped: %s", exc)
        return row

    registry.create = _wrapped_create
    setattr(registry, _AGENT_CREATE_HOOK_ATTR, True)
    return True
