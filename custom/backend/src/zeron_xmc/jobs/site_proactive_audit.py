"""Event/Cron-driven proactive SHACL compliance sweep across project entity graphs."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from octop.infra.server import OctopServer

from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.ontology import SiteEntityGraphRepo, validate_site_payload_shacl

logger = logging.getLogger(__name__)

PROACTIVE_AUDIT_JOB_ID = "ext:zeron_xmc:site_proactive_audit"
DEFAULT_PROACTIVE_AUDIT_TRIGGER = "interval:3600"


def execute_proactive_site_scan_sync(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    user_id: int | None = None,
    project_id: str = "",
) -> dict[str, Any]:
    """Run closed-world SHACL compliance sweep over stored project entities."""
    if server.services is None:
        return {
            "scanned_projects": 0,
            "total_violations": 0,
            "total_warnings": 0,
            "results": [],
        }

    db = server.services.db

    def _run() -> dict[str, Any]:
        repo = SiteEntityGraphRepo(db)
        if user_id is not None and project_id.strip():
            scopes = [(int(user_id), project_id.strip())]
        elif user_id is not None:
            all_scopes = repo.list_active_entity_scopes()
            scopes = [(uid, pid) for uid, pid in all_scopes if uid == int(user_id)]
        else:
            scopes = repo.list_active_entity_scopes()

        scan_results: list[dict[str, Any]] = []
        total_v = 0
        total_w = 0

        for uid, pid in scopes:
            sub = repo.query_subgraph(user_id=uid, project_id=pid, limit=300)
            workers: list[dict[str, Any]] = []
            visa_events: list[dict[str, Any]] = []
            wage_records: list[dict[str, Any]] = []
            observations: list[dict[str, Any]] = []

            for ent in sub["entities"]:
                cls = ent["ontology_cls"]
                pl = dict(ent.get("payload") or {})
                if ent.get("fetch_status") != "success":
                    observations.append(
                        {
                            "metric_name": f"{cls}:{ent['display_name']}",
                            "fetch_status": ent.get("fetch_status"),
                            "value": pl.get("value"),
                        }
                    )
                if cls == "SiteWorker":
                    pl.setdefault("person_name", ent["display_name"])
                    pl.setdefault("worker_key", ent["canonical_key"])
                    workers.append(pl)
                elif cls == "SiteVisaEvent":
                    pl.setdefault("visa_no", ent["canonical_key"])
                    visa_events.append(pl)
                elif cls == "WageDisbursementBatch":
                    pl.setdefault("person_name", ent["display_name"])
                    wage_records.append(pl)

            report = validate_site_payload_shacl(
                {
                    "project_id": pid,
                    "observations": observations,
                    "workers": workers,
                    "wage_records": wage_records,
                    "visa_events": visa_events,
                }
            )
            audit_id = repo.record_audit(
                user_id=uid,
                project_id=pid,
                audit_kind="proactive_site_scan",
                conforms=bool(report["conforms"]),
                violation_count=int(report["violation_count"]),
                warning_count=int(report["warning_count"]),
                report=report,
            )
            total_v += int(report["violation_count"])
            total_w += int(report["warning_count"])
            scan_results.append(
                {
                    "audit_id": audit_id,
                    "project_id": pid,
                    "entity_count": sub["entity_count"],
                    "conforms": report["conforms"],
                    "violation_count": report["violation_count"],
                    "warning_count": report["warning_count"],
                    "findings": report["results"],
                }
            )

        return {
            "scanned_projects": len(scan_results),
            "total_violations": total_v,
            "total_warnings": total_w,
            "scanned_at": int(time.time()),
            "results": scan_results,
        }

    return migrator.run_with_self_heal(db, _run)


class SiteProactiveAuditJob:
    """Periodic system cron job executing proactive SHACL health sweeps."""

    def __init__(
        self,
        *,
        migrator: ExtensionMigrator,
        trigger: str = DEFAULT_PROACTIVE_AUDIT_TRIGGER,
    ) -> None:
        self._migrator = migrator
        self.trigger = trigger
        self._server: OctopServer | None = None
        self.run_count: int = 0
        self.last_run_at: int | None = None

    async def tick(self) -> None:
        self.run_count += 1
        self.last_run_at = int(time.time())
        if self._server is None or self._server.services is None:
            return
        try:
            summary = await asyncio.to_thread(
                execute_proactive_site_scan_sync,
                self._server,
                migrator=self._migrator,
            )
            if summary["scanned_projects"] > 0:
                logger.info(
                    "zeron_xmc proactive site scan: projects=%d violations=%d warnings=%d",
                    summary["scanned_projects"],
                    summary["total_violations"],
                    summary["total_warnings"],
                )
        except Exception as exc:
            logger.warning("zeron_xmc proactive site scan skipped: %s", exc)

    def register(self, server: OctopServer) -> bool:
        self._server = server
        runtime = getattr(server, "app_runtime", None)
        cron_manager = getattr(runtime, "cron_manager", None) if runtime is not None else None
        if cron_manager is None:
            return False
        cron_manager.schedule_system_job(
            PROACTIVE_AUDIT_JOB_ID,
            trigger=self.trigger,
            func=self.tick,
        )
        return True

    def unregister(self, server: OctopServer) -> None:
        runtime = getattr(server, "app_runtime", None)
        cron_manager = getattr(runtime, "cron_manager", None) if runtime is not None else None
        if cron_manager is not None:
            cron_manager.unschedule_system_job(PROACTIVE_AUDIT_JOB_ID)
        self._server = None
