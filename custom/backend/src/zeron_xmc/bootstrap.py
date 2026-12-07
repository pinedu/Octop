"""Zero-wizard platform bootstrap: silent DB bind, minimal user role, ops admin provisioning."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from octop.config import DatabaseConfig
from octop.infra.agents.experts.default_agent import (
    SETUP_DEFAULT_AGENT_ID,
    bootstrap_first_expert,
)
from octop.infra.db.rebind import persist_database_config
from octop.infra.db.repos.user_roles import (
    ADMIN_USER_ROLE_ID,
    SEEDED_USER_ROLE_ID,
    UserRoleRepo,
)
from octop.infra.errors import OctopError
from octop.infra.server import OctopServer
from octop.infra.setup.completion import mark_setup_wizard_completed
from octop.infra.users.identity import Role
from octop.infra.utils.locale import normalize_locale

from zeron_xmc.builtin_models import ensure_builtin_default_provider
from zeron_xmc.builtin_plugins import (
    seed_builtin_toolplane_plugins,
    sync_builtin_plugins_to_all_agents,
)
from zeron_xmc.builtin_provisioning import (
    provision_builtins_for_all_users,
    register_builtin_expert_catalog,
)
from zeron_xmc.capability_visibility import (
    install_capability_visibility_hooks,
    sync_capability_visibility,
)
from zeron_xmc.config import (
    MINIMAL_USER_ROLE_PERMISSIONS,
    ZeronXmcConfig,
    load_extension_config,
)
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import AuditEventRepo, PlatformStateRepo
from zeron_xmc.knowledge_bootstrap import ensure_default_knowledge_base
from zeron_xmc.qxb_connector import install_qxb_connector_hooks
from zeron_xmc.workspace_sanitize import (
    ensure_bundled_browser_enabled,
    install_agent_create_sanitize_hook,
    sanitize_all_agent_workspaces,
)

logger = logging.getLogger(__name__)

_MINIMAL_ROLE_STATE_KEY = "minimal_user_role_v1_applied"
_MINIMAL_ROLE_V2_STATE_KEY = "minimal_user_role_v2_plugin_toggles_applied"
_MINIMAL_ROLE_V3_STATE_KEY = "minimal_user_role_v3_tasks_applied"
_V2_ADDED_PERMISSIONS: tuple[str, ...] = ("skills", "agent_plugins")
_V3_ADDED_PERMISSIONS: tuple[str, ...] = ("tasks",)


async def ensure_database_bound(server: OctopServer, *, config: ZeronXmcConfig) -> bool:
    """Silently bind default SQLite when ``disable_setup_wizard`` is active and DB was deferred.

    Returns ``True`` if this call performed the bind, ``False`` if already bound or skipped.
    """
    if not config.disable_setup_wizard or server.database_bound:
        return False
    persist_database_config(server.paths.config, DatabaseConfig())
    await server.bind_control_plane()
    logger.info("zeron_xmc: silently bound default SQLite control-plane database")
    return True


def ensure_minimal_user_role_template(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> bool:
    """Tighten the built-in ``user`` role template once to minimal business permissions.

    Only runs once per database (tracked in ``ext_zeron_xmc_platform_state``) so an
    administrator's subsequent edits to the role template are never overwritten on restart.
    """
    if not config.minimal_user_permissions or server.services is None:
        return False

    db = server.services.db

    def _apply() -> bool:
        state_repo = PlatformStateRepo(db)
        changed = False
        role_repo = UserRoleRepo(db)
        if state_repo.get(_MINIMAL_ROLE_STATE_KEY) != "1":
            seeded = role_repo.get(SEEDED_USER_ROLE_ID)
            if seeded is not None:
                role_repo.update(
                    SEEDED_USER_ROLE_ID,
                    permissions=list(MINIMAL_USER_ROLE_PERMISSIONS),
                )
                logger.info(
                    "zeron_xmc: tightened default 'user' role template to minimal business permissions: %s",
                    ",".join(MINIMAL_USER_ROLE_PERMISSIONS),
                )
            state_repo.set(_MINIMAL_ROLE_STATE_KEY, "1")
            state_repo.set(_MINIMAL_ROLE_V2_STATE_KEY, "1")
            state_repo.set(_MINIMAL_ROLE_V3_STATE_KEY, "1")
            changed = True
        else:
            if state_repo.get(_MINIMAL_ROLE_V2_STATE_KEY) != "1":
                # Additive one-time upgrade for pre-existing deployments so standard users
                # can toggle built-in plugins & skills on/off while preserving admin edits.
                seeded = role_repo.get(SEEDED_USER_ROLE_ID)
                if seeded is not None:
                    merged = list(dict.fromkeys([*seeded.permissions, *_V2_ADDED_PERMISSIONS]))
                    role_repo.update(SEEDED_USER_ROLE_ID, permissions=merged)
                if server.services is not None:
                    for row in server.services.user_repo.list(include_disabled=True):
                        if str(row.role) == "admin":
                            continue
                        merged_user = list(
                            dict.fromkeys([*row.permissions, *_V2_ADDED_PERMISSIONS])
                        )
                        if merged_user != list(row.permissions):
                            server.services.user_repo.set_permissions(int(row.id), merged_user)
                state_repo.set(_MINIMAL_ROLE_V2_STATE_KEY, "1")
                logger.info(
                    "zeron_xmc: granted built-in plugin/skill toggle permissions (%s) to standard users",
                    ",".join(_V2_ADDED_PERMISSIONS),
                )
                changed = True

            if state_repo.get(_MINIMAL_ROLE_V3_STATE_KEY) != "1":
                # Additive one-time upgrade granting Automation / Scheduled Tasks (`tasks`)
                # to the default user role template and existing standard users.
                seeded = role_repo.get(SEEDED_USER_ROLE_ID)
                if seeded is not None:
                    merged = list(dict.fromkeys([*seeded.permissions, *_V3_ADDED_PERMISSIONS]))
                    role_repo.update(SEEDED_USER_ROLE_ID, permissions=merged)
                if server.services is not None:
                    for row in server.services.user_repo.list(include_disabled=True):
                        if str(row.role) == "admin":
                            continue
                        merged_user = list(
                            dict.fromkeys([*row.permissions, *_V3_ADDED_PERMISSIONS])
                        )
                        if merged_user != list(row.permissions):
                            server.services.user_repo.set_permissions(int(row.id), merged_user)
                state_repo.set(_MINIMAL_ROLE_V3_STATE_KEY, "1")
                logger.info(
                    "zeron_xmc: granted automation/tasks permissions (%s) to standard users",
                    ",".join(_V3_ADDED_PERMISSIONS),
                )
                changed = True
        return changed

    return migrator.run_with_self_heal(db, _apply)


async def ensure_bootstrap_admin(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> bool:
    """Create the initial admin account from ops config when zero users exist.

    Returns ``True`` when an admin account was created during this call.
    """
    if not config.disable_setup_wizard:
        return False
    if server.services is None or server.user_manager is None:
        return False
    if server.user_manager.count() > 0:
        return False

    password = config.bootstrap_admin_password.strip()
    if not password:
        logger.warning(
            "zeron_xmc: setup wizard is disabled and no users exist yet; "
            "set ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD (or run `python -m zeron_xmc.bootstrap`) "
            "to provision the initial administrator account."
        )
        return False

    username = config.bootstrap_admin_username.strip() or "admin"
    display_name = config.bootstrap_admin_display_name.strip() or "平台管理员"
    email = config.bootstrap_admin_email.strip() or None
    locale = normalize_locale(config.bootstrap_admin_locale)

    admin_role = UserRoleRepo(server.services.db).get(ADMIN_USER_ROLE_ID)
    try:
        user = await server.user_manager.create(
            username=username,
            password=password,
            role=Role.ADMIN,
            display_name=display_name,
            email=email,
            locale=locale,
            role_name=admin_role.user_role_name if admin_role is not None else "管理员",
        )
    except OctopError as exc:
        logger.error(
            "zeron_xmc: failed to bootstrap initial admin %r (%s: %s). "
            "Ensure password meets policy (>=8 chars, letters + digits, not a common password).",
            username,
            exc.code.value,
            exc.message,
        )
        return False

    try:
        await bootstrap_first_expert(
            server,
            user_id=user.id,
            locale=locale,
            agent_id=SETUP_DEFAULT_AGENT_ID,
        )
    except Exception as exc:
        logger.warning("zeron_xmc: could not create default agent for bootstrap admin: %s", exc)

    mark_setup_wizard_completed(server.services.settings_repo, server.wizard_tokens)
    db = server.services.db
    await migrator.arun_with_self_heal(
        db,
        lambda: AuditEventRepo(db).record(
            actor_user_id=int(user.id),
            actor_username=user.username,
            event_type="ext.bootstrap.admin_created",
            target=f"user:{user.id}",
            payload={"username": user.username, "source": "ops_bootstrap"},
        ),
    )
    logger.info("zeron_xmc: provisioned initial administrator account %r", user.username)
    return True


async def bootstrap_platform_state(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> None:
    """Run idempotent startup provisioning once control-plane DB is bound."""
    install_qxb_connector_hooks()
    install_capability_visibility_hooks(config)
    await asyncio.to_thread(ensure_bundled_browser_enabled, server)
    install_agent_create_sanitize_hook(server, brand_name=config.brand_name)
    await asyncio.to_thread(
        seed_builtin_toolplane_plugins,
        server,
        bundled_dir_override=config.bundled_plugins_dir,
    )
    await asyncio.to_thread(
        register_builtin_expert_catalog,
        server,
        bundled_dir_override=config.bundled_experts_dir,
    )
    if server.services is None:
        return
    await migrator.aensure_migrated(server.services.db)
    await asyncio.to_thread(
        sync_capability_visibility,
        server,
        migrator=migrator,
        config=config,
    )
    await asyncio.to_thread(
        ensure_minimal_user_role_template,
        server,
        migrator=migrator,
        config=config,
    )
    await asyncio.to_thread(
        ensure_default_knowledge_base,
        server,
        migrator=migrator,
        config=config,
    )
    await ensure_bootstrap_admin(server, migrator=migrator, config=config)
    await ensure_builtin_default_provider(server, migrator=migrator, config=config)
    await provision_builtins_for_all_users(
        server,
        migrator=migrator,
        bundled_experts_dir=config.bundled_experts_dir,
        config=config,
    )
    await asyncio.to_thread(sync_builtin_plugins_to_all_agents, server)
    await asyncio.to_thread(
        sanitize_all_agent_workspaces,
        server,
        brand_name=config.brand_name,
    )


async def _run_cli(args: argparse.Namespace) -> int:
    server = OctopServer()
    await server.start(serve_background=False)
    try:
        base_cfg = load_extension_config(server.paths.config)
        cfg = ZeronXmcConfig(
            brand_name=base_cfg.brand_name,
            brand_short_name=base_cfg.brand_short_name,
            primary_color=base_cfg.primary_color,
            disable_self_update=base_cfg.disable_self_update,
            extra_cors_origins=base_cfg.extra_cors_origins,
            disable_setup_wizard=True,
            strict_model_access=base_cfg.strict_model_access,
            minimal_user_permissions=base_cfg.minimal_user_permissions,
            bootstrap_admin_username=args.username or base_cfg.bootstrap_admin_username,
            bootstrap_admin_password=args.password or base_cfg.bootstrap_admin_password,
            bootstrap_admin_display_name=args.display_name or base_cfg.bootstrap_admin_display_name,
            bootstrap_admin_email=args.email if args.email is not None else base_cfg.bootstrap_admin_email,
            bootstrap_admin_locale=args.locale or base_cfg.bootstrap_admin_locale,
            auto_enable_knowledge=base_cfg.auto_enable_knowledge,
            knowledge_embedding_model=base_cfg.knowledge_embedding_model,
            bundled_embedding_dir=base_cfg.bundled_embedding_dir,
        )
        await ensure_database_bound(server, config=cfg)
        migrator = ExtensionMigrator()
        await bootstrap_platform_state(server, migrator=migrator, config=cfg)
        if server.user_manager is None or server.user_manager.count() == 0:
            print(
                "Error: no administrator was created. Provide --password or set "
                "ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD (>=8 chars, letters + digits).",
                file=sys.stderr,
            )
            return 1
        print(f"OK: control-plane ready ({server.user_manager.count()} user(s) present).")
        return 0
    finally:
        await server.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m zeron_xmc.bootstrap",
        description="Provision database & initial administrator for ZERON 薪莫愁.",
    )
    parser.add_argument("--username", default=None, help="Initial admin username (default: admin)")
    parser.add_argument("--password", default=None, help="Initial admin password")
    parser.add_argument("--display-name", default=None, help="Display name")
    parser.add_argument("--email", default=None, help="Optional email address")
    parser.add_argument("--locale", default=None, help="UI locale (zh|en)")
    args = parser.parse_args(argv)
    return asyncio.run(_run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
