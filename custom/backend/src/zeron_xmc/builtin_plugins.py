"""Built-in ToolPlane skill plugin seeding and workspace skill sync.

Copies the 5 bundled ToolPlane plugins (``daily-report-builder``,
``face-circle``, ``month-report-builder``, ``wage-pay-judge``,
``weekly-report-builder``) into Octop's ``plugins_dir`` with default-on
semantics while strictly respecting administrator global disable toggles and
per-agent plugin/skill toggles.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from octop.infra.agents.plugins.plugin_tool_defaults import agent_plugin_enabled
from octop.infra.db.repos.control_files import ControlFileRepo
from octop.infra.server import OctopServer
from octop_harness.backends.workspace import BackendWorkspace
from octop_harness.plugins import PluginRegistry

logger = logging.getLogger(__name__)

BUNDLED_TOOLPLANE_PLUGIN_IDS: tuple[str, ...] = (
    "daily-report-builder",
    "face-circle",
    "month-report-builder",
    "site-visa-claim-audit",
    "wage-pay-judge",
    "weekly-report-builder",
)

BUNDLED_TOOL_PLUGIN_IDS: tuple[str, ...] = (
    "zeron-ontology-mcp",
)

ALL_BUNDLED_PLUGIN_IDS: tuple[str, ...] = (
    *BUNDLED_TOOLPLANE_PLUGIN_IDS,
    *BUNDLED_TOOL_PLUGIN_IDS,
)

_BUNDLE_HASH_MARKER = ".zeron-bundle-sha256"
_DEFAULT_CONTAINER_PLUGINS_DIR = Path("/opt/zeron-xmc/bundled-plugins")


def _repo_custom_plugins_dir() -> Path | None:
    """Resolve ``<repo>/custom/plugins`` when running from a source checkout."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "custom" / "plugins"
        if candidate.is_dir():
            return candidate
        # Inside custom/backend/src/zeron_xmc -> parents[2] is custom/
        if parent.name == "custom" and (parent / "plugins").is_dir():
            return parent / "plugins"
    return None


def resolve_bundled_plugins_dir(explicit: str = "") -> Path | None:
    """Locate the bundled ToolPlane plugins directory."""
    candidates: list[Path] = []
    if explicit.strip():
        candidates.append(Path(explicit.strip()).expanduser())
    env_dir = (os.environ.get("ZERON_XMC_BUNDLED_PLUGINS_DIR") or "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.append(_DEFAULT_CONTAINER_PLUGINS_DIR)
    repo_dir = _repo_custom_plugins_dir()
    if repo_dir is not None:
        candidates.append(repo_dir)
    for path in candidates:
        if path.is_dir():
            return path
    return None


def _directory_fingerprint(directory: Path) -> str:
    digest = hashlib.sha256()
    for file_path in sorted(directory.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(directory)
        if any(part in {"__pycache__", ".git", ".pytest_cache"} for part in rel.parts):
            continue
        if rel.name == _BUNDLE_HASH_MARKER:
            continue
        digest.update(rel.as_posix().encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def _copy_plugin_tree(src: Path, dest: Path, fingerprint: str) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(
        src,
        dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
    )
    (dest / _BUNDLE_HASH_MARKER).write_text(fingerprint + "\n", encoding="utf-8")


def seed_builtin_toolplane_plugins(
    server: OctopServer,
    *,
    bundled_dir_override: str = "",
) -> list[str]:
    """Install or refresh the 5 built-in ToolPlane plugins into ``server.paths.plugins_dir``.

    - First-time install copies the full plugin directory; Octop defaults every
      installed plugin to **enabled** globally and per agent.
    - Subsequent boots only refresh a plugin when the bundled fingerprint changed,
      preserving any admin ``enabled: false`` toggle stored in ``config.json``.
    - Reloads ``server.plugin_manager`` so all enabled plugins are immediately
      active in ``PluginRegistry``.
    """
    bundled_root = resolve_bundled_plugins_dir(bundled_dir_override)
    if bundled_root is None:
        logger.warning("zeron_xmc: bundled plugins directory not found; skipping plugin seed")
        return []

    plugins_dir = server.paths.plugins_dir
    plugins_dir.mkdir(parents=True, exist_ok=True)
    mgr = server.plugin_manager
    control_files = getattr(mgr, "_control_files", None) if mgr is not None else None
    if mgr is not None:
        try:
            mgr._ensure_plugin_cache()
        except Exception as exc:
            logger.warning("zeron_xmc: failed to warm plugin cache before seed: %s", exc)

    updated: list[str] = []

    for plugin_id in ALL_BUNDLED_PLUGIN_IDS:
        src = bundled_root / plugin_id
        if not src.is_dir() or not (src / "plugin.yaml").is_file():
            logger.warning("zeron_xmc: bundled plugin %r missing under %s", plugin_id, bundled_root)
            continue
        fingerprint = _directory_fingerprint(src)
        dest = plugins_dir / plugin_id
        marker = dest / _BUNDLE_HASH_MARKER
        current_marker = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        changed_on_disk = not (dest.is_dir() and current_marker == fingerprint)
        if changed_on_disk:
            _copy_plugin_tree(src, dest, fingerprint)
            updated.append(plugin_id)
            logger.info("zeron_xmc: seeded built-in plugin %s -> %s", plugin_id, dest)

        if mgr is not None and control_files is not None:
            try:
                if changed_on_disk or not control_files.has_owner(ControlFileRepo.PLUGIN, plugin_id):
                    mgr._persist_plugin_tree(plugin_id)
                    logger.info("zeron_xmc: persisted built-in plugin %s to control plane", plugin_id)
            except Exception as exc:
                logger.warning(
                    "zeron_xmc: failed to persist built-in plugin %s to control plane: %s",
                    plugin_id,
                    exc,
                )

    if mgr is not None:
        try:
            # Ensure newly seeded plugins are loaded into PluginRegistry (respecting global toggles).
            mgr.load_installed(install_deps=False)
        except Exception as exc:
            logger.warning("zeron_xmc: failed to load installed plugins after seed: %s", exc)

    return updated


def sync_bundled_plugin_skills_to_workspace(
    workspace: Any,
    *,
    global_enabled: dict[str, bool],
    agent_plugins: object = None,
) -> list[str]:
    """Copy or refresh enabled built-in plugin skills into one agent workspace.

    Upstream ``PluginManager.sync_skills_to_workspace`` skips a skill when
    ``skills/<slug>/SKILL.md`` already exists; this helper additionally updates
    previously-bundled skills whenever their fingerprint changes while keeping
    per-plugin global and per-agent disable switches respected.
    """
    if not isinstance(workspace, BackendWorkspace):
        return []

    synced: list[str] = []
    for plugin in PluginRegistry().list_plugins():
        pid = plugin.manifest.id
        if pid not in BUNDLED_TOOLPLANE_PLUGIN_IDS:
            continue
        if global_enabled.get(pid) is False:
            continue
        if not agent_plugin_enabled(agent_plugins, pid):
            continue
        if plugin.skills_dir is None or not plugin.skills_dir.is_dir():
            continue

        for skill_dir in sorted(plugin.skills_dir.iterdir(), key=lambda p: p.name):
            if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
                continue
            dest = f"skills/{skill_dir.name}"
            fingerprint = _directory_fingerprint(skill_dir)
            marker_rel = f"{dest}/{_BUNDLE_HASH_MARKER}"
            existing_marker = (workspace.read_text(marker_rel) or "").strip()
            if existing_marker == fingerprint and workspace.exists(f"{dest}/SKILL.md"):
                continue

            pairs: list[tuple[str, bytes]] = []
            for path in sorted(skill_dir.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(skill_dir)
                if any(part in {"__pycache__", ".git", ".pytest_cache"} for part in rel.parts):
                    continue
                pairs.append((f"{dest}/{rel.as_posix()}", path.read_bytes()))
            pairs.append((marker_rel, (fingerprint + "\n").encode("utf-8")))
            workspace.upload_many(pairs)
            synced.append(skill_dir.name)
    return synced


def resolve_agent_workspace(registry: Any, row: Any) -> Any | None:
    """Resolve ``BackendWorkspace`` for *row* even when the agent is not running yet."""
    try:
        agent = registry.get_agent(row.agent_id)
        ws = getattr(agent, "workspace", None)
        if isinstance(ws, BackendWorkspace):
            return ws
    except Exception:
        pass
    builder = getattr(registry, "_backend_workspace_for_row", None)
    if callable(builder):
        try:
            ws = builder(row)
            if isinstance(ws, BackendWorkspace):
                return ws
        except Exception:
            pass
    return None


def sync_builtin_plugins_to_all_agents(server: OctopServer) -> int:
    """Sync enabled bundled plugin skills into every active non-team agent workspace."""
    if server.app_runtime is None or server.plugin_manager is None or server.services is None:
        return 0
    registry = server.app_runtime.agent_registry
    global_enabled = server.plugin_manager.global_enabled_map()
    count = 0
    for row in server.services.agent_repo.list_all(include_disabled=False):
        if getattr(row, "kind", None) == "team":
            continue
        workspace = resolve_agent_workspace(registry, row)
        if workspace is None:
            continue
        agent_plugins = registry.get_config(row.agent_id).get("plugins")
        synced = sync_bundled_plugin_skills_to_workspace(
            workspace,
            global_enabled=global_enabled,
            agent_plugins=agent_plugins,
        )
        if synced:
            count += 1
    return count
