"""Process-level heartbeat system job registered via Octop's CronManager."""

from __future__ import annotations

import logging
import time

from octop.infra.server import OctopServer

logger = logging.getLogger(__name__)

HEARTBEAT_JOB_ID = "ext:zeron_xmc:heartbeat"
DEFAULT_HEARTBEAT_TRIGGER = "interval:300"


class HeartbeatJob:
    """Example system job demonstrating clean startup registration and teardown."""

    def __init__(self, *, trigger: str = DEFAULT_HEARTBEAT_TRIGGER) -> None:
        self.trigger = trigger
        self.tick_count: int = 0
        self.last_tick_at: int | None = None

    async def tick(self) -> None:
        self.tick_count += 1
        self.last_tick_at = int(time.time())
        logger.debug(
            "zeron_xmc heartbeat tick count=%d at=%d",
            self.tick_count,
            self.last_tick_at,
        )

    def register(self, server: OctopServer) -> bool:
        runtime = getattr(server, "app_runtime", None)
        cron_manager = getattr(runtime, "cron_manager", None) if runtime is not None else None
        if cron_manager is None:
            return False
        cron_manager.schedule_system_job(
            HEARTBEAT_JOB_ID,
            trigger=self.trigger,
            func=self.tick,
        )
        return True

    def unregister(self, server: OctopServer) -> None:
        runtime = getattr(server, "app_runtime", None)
        cron_manager = getattr(runtime, "cron_manager", None) if runtime is not None else None
        if cron_manager is None:
            return
        cron_manager.unschedule_system_job(HEARTBEAT_JOB_ID)
