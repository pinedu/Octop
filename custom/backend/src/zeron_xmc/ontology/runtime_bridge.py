"""Runtime context bridge binding live OctopServer DB to Ontology plugins & hot-reloaded certifications."""

from __future__ import annotations

import logging
import threading
from typing import Any

from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.ontology.entity_graph import SiteEntityGraphRepo
from zeron_xmc.ontology.loader import clear_runtime_trade_overrides, set_runtime_trade_overrides

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_ACTIVE_SERVER: Any | None = None
_ACTIVE_MIGRATOR: ExtensionMigrator | None = None


def register_active_ontology_runtime(
    server: Any,
    *,
    migrator: ExtensionMigrator,
) -> int:
    """Bind active server/migrator and hydrate certified OntoStudio overrides from DB."""
    global _ACTIVE_SERVER, _ACTIVE_MIGRATOR
    with _LOCK:
        _ACTIVE_SERVER = server
        _ACTIVE_MIGRATOR = migrator
    return sync_runtime_certifications(server, migrator=migrator)


def unregister_active_ontology_runtime(server: Any) -> None:
    """Release bound server on shutdown and clear process-local trade overrides."""
    global _ACTIVE_SERVER, _ACTIVE_MIGRATOR
    with _LOCK:
        if _ACTIVE_SERVER is server:
            _ACTIVE_SERVER = None
            _ACTIVE_MIGRATOR = None
    clear_runtime_trade_overrides()


def get_active_ontology_runtime() -> tuple[Any | None, ExtensionMigrator | None]:
    with _LOCK:
        return _ACTIVE_SERVER, _ACTIVE_MIGRATOR


def sync_runtime_certifications(
    server: Any,
    *,
    migrator: ExtensionMigrator,
) -> int:
    """Reload certified OntoStudio trade overrides from DB into runtime ``resolve_trade``."""
    services = getattr(server, "services", None)
    if services is None:
        return 0
    db = services.db
    try:
        certs = migrator.run_with_self_heal(
            db,
            lambda: SiteEntityGraphRepo(db).list_certifications(
                cert_kind="trade_alias_override",
                status="certified",
            ),
        )
        return set_runtime_trade_overrides(certs)
    except Exception as exc:
        logger.warning("zeron_xmc: failed to sync OntoStudio certifications: %s", exc)
        return 0
