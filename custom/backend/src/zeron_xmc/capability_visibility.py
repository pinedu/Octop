"""Platform-wide visibility toggles for built-in Connectors and built-in Skills.

Allows ZERON 薪莫愁 to hide non-applicable upstream connectors (e.g. ``dida365``,
``tencent-ardot``, ``obsidian-cli``, ``gitea``) and OS-specific built-in skills
(e.g. macOS ``apple-notes``, ``apple-reminders``, ``findmy``, ``imessage``) from
end users while keeping them one toggle / env change away from re-enabling.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import octop.infra.agents.builtin_skills as _builtin_skills_mod
import octop.infra.connectors.catalog as _upstream_catalog
from octop.infra.agents.manager import AgentManager, skills_disabled_set
from octop.infra.connectors.catalog import ConnectorCatalogEntry
from octop.infra.server import OctopServer

from zeron_xmc.config import (
    DEFAULT_DISABLED_BUILTIN_SKILLS,
    DEFAULT_DISABLED_CONNECTOR_KINDS,
    ZeronXmcConfig,
)
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import PlatformStateRepo

logger = logging.getLogger(__name__)

_STATE_DISABLED_CONNECTORS_KEY = "capability_visibility:disabled_connectors_json"
_STATE_DISABLED_SKILLS_KEY = "capability_visibility:disabled_skills_json"

_FULL_CONNECTOR_CATALOG: tuple[ConnectorCatalogEntry, ...] | None = None
_ACTIVE_DISABLED_CONNECTORS: frozenset[str] = frozenset(DEFAULT_DISABLED_CONNECTOR_KINDS)
_ACTIVE_DISABLED_SKILLS: frozenset[str] = frozenset(DEFAULT_DISABLED_BUILTIN_SKILLS)
_SKILL_HOOKS_INSTALLED = False


def get_disabled_connector_kinds() -> frozenset[str]:
    """Return the currently hidden/disabled connector ``kind`` identifiers."""
    return _ACTIVE_DISABLED_CONNECTORS


def get_disabled_builtin_skills() -> frozenset[str]:
    """Return the currently hidden/disabled built-in skill slugs."""
    return _ACTIVE_DISABLED_SKILLS


def get_all_catalog_connector_entries() -> tuple[ConnectorCatalogEntry, ...]:
    """Return the unfiltered connector catalog snapshot (including hidden entries)."""
    if _FULL_CONNECTOR_CATALOG is not None:
        return _FULL_CONNECTOR_CATALOG
    return _upstream_catalog._CATALOG  # noqa: SLF001


def _normalize_id_set(items: Any) -> frozenset[str]:
    if not items:
        return frozenset()
    return frozenset(str(x).strip() for x in items if str(x).strip())


def apply_connector_catalog_filter(disabled_kinds: frozenset[str]) -> None:
    """Rebuild ``octop.infra.connectors.catalog._CATALOG`` excluding *disabled_kinds*."""
    global _FULL_CONNECTOR_CATALOG, _ACTIVE_DISABLED_CONNECTORS

    current = _upstream_catalog._CATALOG  # noqa: SLF001
    if _FULL_CONNECTOR_CATALOG is None:
        _FULL_CONNECTOR_CATALOG = current
    else:
        known = {e.kind for e in _FULL_CONNECTOR_CATALOG}
        extras = tuple(e for e in current if e.kind not in known)
        if extras:
            _FULL_CONNECTOR_CATALOG = (*extras, *_FULL_CONNECTOR_CATALOG)

    _ACTIVE_DISABLED_CONNECTORS = disabled_kinds
    _upstream_catalog._CATALOG = tuple(  # noqa: SLF001
        entry for entry in _FULL_CONNECTOR_CATALOG if entry.kind not in disabled_kinds
    )


def install_capability_visibility_hooks(config: ZeronXmcConfig | None = None) -> None:
    """Install idempotent in-memory hooks for connector catalog & built-in skill filtering."""
    global _SKILL_HOOKS_INSTALLED, _ACTIVE_DISABLED_SKILLS

    if config is not None:
        apply_connector_catalog_filter(_normalize_id_set(config.disabled_connector_kinds))
        _ACTIVE_DISABLED_SKILLS = _normalize_id_set(config.disabled_builtin_skills)
    else:
        apply_connector_catalog_filter(_ACTIVE_DISABLED_CONNECTORS)

    if _SKILL_HOOKS_INSTALLED:
        return

    orig_effective_disabled = _builtin_skills_mod.effective_skills_disabled
    if not getattr(orig_effective_disabled, "_zeron_visibility_wrapped", False):

        def _wrapped_effective_skills_disabled(cfg: dict[str, Any]) -> set[str]:
            base: set[str] = orig_effective_disabled(cfg)
            return base | set(_ACTIVE_DISABLED_SKILLS)

        _wrapped_effective_skills_disabled._zeron_visibility_wrapped = True  # type: ignore[attr-defined]
        _builtin_skills_mod.effective_skills_disabled = _wrapped_effective_skills_disabled

    orig_list_summaries = AgentManager.list_skill_summaries
    if not getattr(orig_list_summaries, "_zeron_visibility_wrapped", False):

        async def _wrapped_list_skill_summaries(
            self: AgentManager,
            agent_id: str,
            *,
            locale: Any = None,
        ) -> list[dict[str, Any]]:
            rows = await orig_list_summaries(self, agent_id, locale=locale)
            hidden = _ACTIVE_DISABLED_SKILLS
            if not hidden:
                return rows
            return [
                row
                for row in rows
                if str(row.get("slug") or "").strip() not in hidden
                and str(row.get("name") or "").strip() not in hidden
            ]

        _wrapped_list_skill_summaries._zeron_visibility_wrapped = True  # type: ignore[attr-defined]
        AgentManager.list_skill_summaries = _wrapped_list_skill_summaries  # type: ignore[method-assign]

    _SKILL_HOOKS_INSTALLED = True


def _hot_sync_running_agents(server: OctopServer) -> None:
    """Hot-push updated ``skills_disabled`` sets to any loaded harness agents."""
    if server.app_runtime is None or server.services is None:
        return
    registry = server.app_runtime.agent_registry
    for row in server.services.agent_repo.list_all(include_disabled=False):
        if getattr(row, "kind", None) == "team":
            continue
        try:
            cfg = registry.get_config(row.agent_id)
            registry.sync_skills_disabled(row.agent_id, skills_disabled_set(cfg))
        except Exception:
            pass


def sync_capability_visibility(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> dict[str, list[str]]:
    """Apply persisted admin visibility overrides (or config defaults) on startup."""
    global _ACTIVE_DISABLED_SKILLS

    disabled_connectors = _normalize_id_set(config.disabled_connector_kinds)
    disabled_skills = _normalize_id_set(config.disabled_builtin_skills)

    if server.services is not None:
        db = server.services.db

        def _read_overrides() -> tuple[str | None, str | None]:
            repo = PlatformStateRepo(db)
            return (
                repo.get(_STATE_DISABLED_CONNECTORS_KEY),
                repo.get(_STATE_DISABLED_SKILLS_KEY),
            )

        raw_conn, raw_skills = migrator.run_with_self_heal(db, _read_overrides)
        if raw_conn is not None:
            try:
                parsed = json.loads(raw_conn)
                if isinstance(parsed, list):
                    disabled_connectors = _normalize_id_set(parsed)
            except ValueError:
                pass
        if raw_skills is not None:
            try:
                parsed = json.loads(raw_skills)
                if isinstance(parsed, list):
                    disabled_skills = _normalize_id_set(parsed)
            except ValueError:
                pass

    install_capability_visibility_hooks()
    apply_connector_catalog_filter(disabled_connectors)
    _ACTIVE_DISABLED_SKILLS = disabled_skills
    _hot_sync_running_agents(server)

    logger.info(
        "zeron_xmc: applied capability visibility (hidden connectors=%d, hidden skills=%d)",
        len(disabled_connectors),
        len(disabled_skills),
    )
    return {
        "disabled_connector_kinds": sorted(disabled_connectors),
        "disabled_builtin_skills": sorted(disabled_skills),
    }


def update_capability_visibility(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    disabled_connector_kinds: list[str] | None = None,
    disabled_builtin_skills: list[str] | None = None,
) -> dict[str, list[str]]:
    """Persist and hot-apply updated connector / built-in skill visibility sets."""
    global _ACTIVE_DISABLED_SKILLS
    assert server.services is not None
    db = server.services.db

    next_connectors = (
        _normalize_id_set(disabled_connector_kinds)
        if disabled_connector_kinds is not None
        else _ACTIVE_DISABLED_CONNECTORS
    )
    next_skills = (
        _normalize_id_set(disabled_builtin_skills)
        if disabled_builtin_skills is not None
        else _ACTIVE_DISABLED_SKILLS
    )

    def _persist() -> None:
        repo = PlatformStateRepo(db)
        if disabled_connector_kinds is not None:
            repo.set(_STATE_DISABLED_CONNECTORS_KEY, json.dumps(sorted(next_connectors)))
        if disabled_builtin_skills is not None:
            repo.set(_STATE_DISABLED_SKILLS_KEY, json.dumps(sorted(next_skills)))

    migrator.run_with_self_heal(db, _persist)
    install_capability_visibility_hooks()
    apply_connector_catalog_filter(next_connectors)
    _ACTIVE_DISABLED_SKILLS = next_skills
    _hot_sync_running_agents(server)

    return {
        "disabled_connector_kinds": sorted(next_connectors),
        "disabled_builtin_skills": sorted(next_skills),
    }
