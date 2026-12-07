"""Strict default-deny model access control and dynamic user/group grant engine.

In ZERON 薪莫愁 strict mode:
- Administrators (``is_admin=True``) retain unrestricted access to all enabled models.
- Standard users have ZERO models by default and may only see or invoke models
  explicitly assigned to them directly (``ext_zeron_xmc_user_model_grants``) OR
  inherited through an enabled user group (upstream ``resource_group_grant`` with
  ``resource_type='model'``).
"""

from __future__ import annotations

import logging
import threading
import types
from collections.abc import AsyncIterator, Sequence
from typing import Any

from octop.infra.agents.providers.resolved import list_resolved_models as _list_resolved_models
from octop.infra.db.pool import DatabasePool
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.users import groups as _upstream_groups
from octop.infra.users.groups import RESOURCE_MODEL, GroupAccess, model_resource_key
from octop.infra.users.preferences import get_preferred_model_from_json

from zeron_xmc.db.migrate import ExtensionMigrator, is_missing_table_error
from zeron_xmc.db.repos import UserModelGrantRepo

logger = logging.getLogger(__name__)

# Active strict-mode registrations keyed by ``id(repos)`` -> ``(migrator, db)``.
# Scoped per active server instance so isolated unit tests or non-strict servers
# continue to receive untouched upstream behavior.
_HOOK_LOCK = threading.Lock()
_STRICT_REPOS: dict[int, tuple[ExtensionMigrator, DatabasePool]] = {}
_ORIGINAL_MODEL_REF_ALLOWED: Any | None = None
_HOOKS_INSTALLED = False


def normalize_model_refs(raw_refs: Sequence[str]) -> list[str]:
    """Validate and deduplicate ``provider/model`` references."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_refs:
        ref = str(raw or "").strip()
        if not ref or "/" not in ref:
            continue
        provider, _, model_id = ref.partition("/")
        if not provider.strip() or not model_id.strip():
            continue
        norm = f"{provider.strip()}/{model_id.strip()}"
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    cleaned.sort()
    return cleaned


def _direct_grants_for_user(
    db: DatabasePool,
    user_id: int,
    *,
    migrator: ExtensionMigrator | None = None,
) -> set[str]:
    def _read() -> set[str]:
        return set(UserModelGrantRepo(db).list_model_refs_for_user(user_id))

    if migrator is not None:
        return migrator.run_with_self_heal(db, _read)
    try:
        return _read()
    except Exception as exc:
        if is_missing_table_error(exc):
            return set()
        raise


def _has_direct_grant(
    db: DatabasePool,
    user_id: int,
    model_ref: str,
    *,
    migrator: ExtensionMigrator | None = None,
) -> bool:
    def _read() -> bool:
        return UserModelGrantRepo(db).has_grant(user_id, model_ref)

    if migrator is not None:
        return migrator.run_with_self_heal(db, _read)
    try:
        return _read()
    except Exception as exc:
        if is_missing_table_error(exc):
            return False
        raise


def _enabled_group_model_refs_for_user(repos: Any, user_id: int) -> set[str]:
    member_groups = repos.user_group_member_repo.group_ids_for_user(user_id)
    if not member_groups:
        return set()
    enabled_groups = {
        row.user_group_id for row in repos.user_group_repo.list_all() if row.enabled
    }
    active_user_groups = member_groups & enabled_groups
    if not active_user_groups:
        return set()
    granted_by_key = repos.resource_group_grant_repo.group_ids_by_resource(RESOURCE_MODEL)
    return {
        model_ref
        for model_ref, group_ids in granted_by_key.items()
        if group_ids & active_user_groups
    }


def strict_model_ref_allowed(
    repos: Any,
    *,
    user_id: int,
    is_admin: bool,
    model_ref: str | None,
    db: DatabasePool | None = None,
    migrator: ExtensionMigrator | None = None,
) -> bool:
    """Default-deny check for a single ``provider/model`` reference.

    Blank refs, ``auto``, and refs without ``/`` return ``True`` here so thread/pref
    clearing continues to work; actual turn execution enforces concrete allowed models.
    """
    if is_admin:
        return True
    ref = (model_ref or "").strip()
    if not ref or ref.lower() == "auto" or "/" not in ref:
        return True

    target_db = db or getattr(repos, "db", None)
    if target_db is not None and _has_direct_grant(
        target_db, user_id, ref, migrator=migrator
    ):
        return True

    granted_groups = repos.resource_group_grant_repo.group_ids(RESOURCE_MODEL, ref)
    if not granted_groups:
        return False
    enabled_groups = {
        row.user_group_id for row in repos.user_group_repo.list_all() if row.enabled
    }
    active = granted_groups & enabled_groups
    if not active:
        return False
    return bool(active & repos.user_group_member_repo.group_ids_for_user(user_id))


def allowed_model_refs_for_user(
    repos: Any,
    *,
    db: DatabasePool,
    user_id: int,
    migrator: ExtensionMigrator | None = None,
) -> set[str]:
    """Union of direct user model grants and enabled user-group model grants."""
    direct = _direct_grants_for_user(db, user_id, migrator=migrator)
    via_groups = _enabled_group_model_refs_for_user(repos, user_id)
    return direct | via_groups


def allowed_resolved_models_for_user(
    server: Any,
    *,
    user_id: int,
    is_admin: bool,
    strict: bool,
    migrator: ExtensionMigrator | None = None,
) -> list[dict[str, Any]]:
    """Return usable chat models that ``user_id`` is allowed to see and select."""
    assert server.services is not None
    models = _list_resolved_models(server.services.provider_repo.list_all())
    if is_admin:
        return models
    if not strict:
        return GroupAccess(server.services.repos).filter_rows(
            models,
            user_id=user_id,
            is_admin=False,
            resource_type=RESOURCE_MODEL,
            key_of=lambda item: model_resource_key(
                str(item["provider_name"]), str(item["model"])
            ),
            is_owner=lambda _item: False,
        )
    allowed = allowed_model_refs_for_user(
        server.services.repos,
        db=server.services.db,
        user_id=user_id,
        migrator=migrator,
    )
    if not allowed:
        return []
    return [
        item
        for item in models
        if model_resource_key(str(item["provider_name"]), str(item["model"])) in allowed
    ]


def resolve_active_model_for_user(
    server: Any,
    *,
    user_id: int,
    is_admin: bool,
    strict: bool,
    migrator: ExtensionMigrator | None = None,
) -> dict[str, str]:
    """Return an active model safe to show the caller (never leaks ungranted models)."""
    assert server.services is not None
    global_provider, global_model = server.services.settings_repo.get_active_model()
    if is_admin or not strict:
        return {"provider_name": global_provider, "model": global_model}

    allowed_models = allowed_resolved_models_for_user(
        server,
        user_id=user_id,
        is_admin=False,
        strict=True,
        migrator=migrator,
    )
    if not allowed_models:
        return {"provider_name": "", "model": ""}

    allowed_by_ref = {
        model_resource_key(str(item["provider_name"]), str(item["model"])): item
        for item in allowed_models
    }
    if global_provider and global_model:
        global_ref = model_resource_key(global_provider, global_model)
        if global_ref in allowed_by_ref:
            return {"provider_name": global_provider, "model": global_model}

    user_row = server.services.user_repo.get(user_id)
    preferred = get_preferred_model_from_json(
        user_row.preferences_json if user_row is not None else None
    )
    if preferred and preferred in allowed_by_ref:
        picked = allowed_by_ref[preferred]
        return {"provider_name": str(picked["provider_name"]), "model": str(picked["model"])}

    first = allowed_models[0]
    return {"provider_name": str(first["provider_name"]), "model": str(first["model"])}


def replace_group_model_grants(
    db: DatabasePool,
    group_id: str,
    model_refs: Sequence[str],
) -> list[str]:
    """Atomically replace all ``RESOURCE_MODEL`` grants for a single user group."""
    cleaned = normalize_model_refs(model_refs)
    with db.transaction() as conn:
        conn.execute(
            "DELETE FROM resource_group_grant WHERE resource_type = ? AND user_group_id = ?",
            (RESOURCE_MODEL, group_id),
        )
        for ref in cleaned:
            conn.execute(
                "INSERT INTO resource_group_grant(resource_type, resource_key, user_group_id) "
                "VALUES (?, ?, ?)",
                (RESOURCE_MODEL, ref, group_id),
            )
    return cleaned


def build_model_grants_overview(
    server: Any,
    *,
    migrator: ExtensionMigrator,
    strict_mode: bool,
) -> dict[str, Any]:
    """Build the admin Model Access Allocation overview payload."""
    assert server.services is not None
    db = server.services.db
    repos = server.services.repos

    resolved_models = _list_resolved_models(repos.provider_repo.list_all())
    usable_refs: set[str] = set()
    models_payload: list[dict[str, Any]] = []
    for item in resolved_models:
        ref = model_resource_key(str(item["provider_name"]), str(item["model"]))
        usable_refs.add(ref)
        models_payload.append(
            {
                "model_ref": ref,
                "provider_id": item["provider_id"],
                "provider_name": item["provider_name"],
                "provider_kind": item["provider_kind"],
                "model_id": item["model"],
                "name": item["name"],
                "input": item.get("input") or ["text"],
                "reasoning": bool(item.get("reasoning")),
                "context_window": item.get("context_window"),
            }
        )
    models_payload.sort(
        key=lambda m: (str(m["provider_name"]).lower(), str(m["name"]).lower())
    )

    direct_by_user = migrator.run_with_self_heal(
        db, lambda: UserModelGrantRepo(db).grants_by_user()
    )
    group_rows = repos.user_group_repo.list_all()
    enabled_group_ids = {g.user_group_id for g in group_rows if g.enabled}
    members_by_group = repos.user_group_member_repo.user_ids_by_group()

    groups_by_user: dict[int, list[str]] = {}
    for gid, uids in members_by_group.items():
        for uid in uids:
            groups_by_user.setdefault(int(uid), []).append(gid)

    model_grants_by_ref = repos.resource_group_grant_repo.group_ids_by_resource(RESOURCE_MODEL)
    models_by_group: dict[str, set[str]] = {}
    for ref, gids in model_grants_by_ref.items():
        for gid in gids:
            models_by_group.setdefault(gid, set()).add(ref)

    groups_payload: list[dict[str, Any]] = []
    for g in group_rows:
        member_ids = members_by_group.get(g.user_group_id, [])
        g_refs = sorted(models_by_group.get(g.user_group_id, set()))
        groups_payload.append(
            {
                "user_group_id": g.user_group_id,
                "name": g.name,
                "description": g.description,
                "enabled": bool(g.enabled),
                "member_count": len(member_ids),
                "member_user_ids": member_ids,
                "model_refs": g_refs,
                "usable_model_refs": [ref for ref in g_refs if ref in usable_refs],
            }
        )

    user_rows = repos.user_repo.list(include_disabled=True)
    users_payload: list[dict[str, Any]] = []
    for u in user_rows:
        uid = int(u.id)
        is_admin = str(u.role) == "admin"
        user_gids = sorted(groups_by_user.get(uid, []))
        direct_refs = sorted(direct_by_user.get(uid, set()))
        inherited_refs_set: set[str] = set()
        for gid in user_gids:
            if gid in enabled_group_ids:
                inherited_refs_set.update(models_by_group.get(gid, set()))
        inherited_refs = sorted(inherited_refs_set)
        if is_admin:
            effective_refs = sorted(usable_refs)
        else:
            effective_refs = sorted((set(direct_refs) | inherited_refs_set) & usable_refs)
        users_payload.append(
            {
                "id": uid,
                "username": u.username,
                "display_name": u.display_name,
                "email": u.email,
                "role": str(u.role),
                "role_name": u.role_name,
                "disabled": bool(u.disabled),
                "group_ids": user_gids,
                "direct_model_refs": direct_refs,
                "group_model_refs": inherited_refs,
                "effective_model_refs": effective_refs,
            }
        )

    return {
        "strict_mode": strict_mode,
        "models": models_payload,
        "users": users_payload,
        "groups": groups_payload,
    }


def _dispatched_model_ref_allowed(
    repos: Any,
    *,
    user_id: int,
    is_admin: bool,
    model_ref: str | None,
) -> bool:
    entry = _STRICT_REPOS.get(id(repos))
    if entry is not None:
        migrator, db = entry
        return strict_model_ref_allowed(
            repos,
            user_id=user_id,
            is_admin=is_admin,
            model_ref=model_ref,
            db=db,
            migrator=migrator,
        )
    assert _ORIGINAL_MODEL_REF_ALLOWED is not None
    return bool(
        _ORIGINAL_MODEL_REF_ALLOWED(
            repos,
            user_id=user_id,
            is_admin=is_admin,
            model_ref=model_ref,
        )
    )


def _ensure_global_dispatcher_installed() -> None:
    global _ORIGINAL_MODEL_REF_ALLOWED, _HOOKS_INSTALLED
    with _HOOK_LOCK:
        if _HOOKS_INSTALLED:
            return
        from octop.infra.agents.providers import turn_access as _turn_access

        _ORIGINAL_MODEL_REF_ALLOWED = _upstream_groups.model_ref_allowed
        _upstream_groups.model_ref_allowed = _dispatched_model_ref_allowed  # type: ignore[assignment]
        _turn_access.model_ref_allowed = _dispatched_model_ref_allowed  # type: ignore[assignment]
        _HOOKS_INSTALLED = True


def _extract_request_user_id(registry: Any, request: dict[str, Any]) -> int:
    raw = request.get("user")
    if not isinstance(raw, bool) and isinstance(raw, (int, str)):
        try:
            uid = int(raw)
            if uid > 0:
                return uid
        except (TypeError, ValueError):
            pass
    thread_id = str(request.get("thread_id") or "").strip()
    if thread_id:
        repos = getattr(registry, "_repos", None)
        thread_repo = getattr(repos, "thread_repo", None) if repos is not None else None
        if thread_repo is not None:
            row = thread_repo.get(thread_id)
            if row is not None and getattr(row, "user_id", 0):
                return int(row.user_id)
    return 0


def _extract_requested_model(request: dict[str, Any]) -> str | None:
    for candidate in (
        request.get("model"),
        (request.get("configurable") or {}).get("model")
        if isinstance(request.get("configurable"), dict)
        else None,
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def _enforce_and_pin_turn_request(
    registry: Any,
    server: Any,
    migrator: ExtensionMigrator,
    request: dict[str, Any],
) -> dict[str, Any]:
    """Block ungranted/0-model normal users and pin AUTO turns to an allowed model."""
    user_id = _extract_request_user_id(registry, request)
    if user_id <= 0 or registry._user_is_admin(user_id):
        return request

    allowed_models = allowed_resolved_models_for_user(
        server,
        user_id=user_id,
        is_admin=False,
        strict=True,
        migrator=migrator,
    )
    if not allowed_models:
        raise OctopError(
            ErrorCode.RESOURCE_NOT_ALLOWED,
            "no models assigned to this user; contact an administrator",
        )

    allowed_refs = [
        model_resource_key(str(item["provider_name"]), str(item["model"]))
        for item in allowed_models
    ]
    allowed_set = set(allowed_refs)
    requested = _extract_requested_model(request)

    if requested and requested.lower() != "auto" and "/" in requested:
        if requested not in allowed_set:
            raise OctopError(
                ErrorCode.RESOURCE_NOT_ALLOWED,
                "model is not assigned to this user",
            )
        return request

    # No explicit model (or auto): ensure harness never falls back to an ungranted global default.
    active = resolve_active_model_for_user(
        server,
        user_id=user_id,
        is_admin=False,
        strict=True,
        migrator=migrator,
    )
    chosen = (
        model_resource_key(active["provider_name"], active["model"])
        if active["provider_name"] and active["model"]
        else allowed_refs[0]
    )
    patched = dict(request)
    patched["model"] = chosen
    return patched


def register_strict_server(server: Any, *, migrator: ExtensionMigrator) -> None:
    """Enable strict default-deny model enforcement on ``server``."""
    if server.services is None or server.app_runtime is None:
        return
    _ensure_global_dispatcher_installed()
    repos = server.services.repos
    db = server.services.db
    with _HOOK_LOCK:
        _STRICT_REPOS[id(repos)] = (migrator, db)
    server._zeron_strict_repos_id = id(repos)

    registry = server.app_runtime.agent_registry
    if getattr(registry, "_zeron_strict_wrapped", False):
        return

    orig_assert_model_ref = registry._assert_model_ref
    orig_stream = registry.stream
    orig_call = registry.call

    def _strict_assert_model_ref(
        _self: Any,
        user_id: int,
        model_ref: str | None,
    ) -> None:
        if not strict_model_ref_allowed(
            _self._repos,
            user_id=user_id,
            is_admin=_self._user_is_admin(user_id),
            model_ref=model_ref,
            db=db,
            migrator=migrator,
        ):
            raise OctopError(
                ErrorCode.RESOURCE_NOT_ALLOWED,
                "model is not assigned to this user",
            )

    async def _strict_stream(
        _self: Any,
        agent_id: str,
        request: dict[str, Any],
    ) -> AsyncIterator[Any]:
        checked = _enforce_and_pin_turn_request(_self, server, migrator, request)
        async for chunk in orig_stream(agent_id, checked):
            yield chunk

    async def _strict_call(
        _self: Any,
        agent_id: str,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        checked = _enforce_and_pin_turn_request(_self, server, migrator, request)
        return await orig_call(agent_id, checked)

    registry._zeron_orig_methods = (orig_assert_model_ref, orig_stream, orig_call)
    registry._assert_model_ref = types.MethodType(_strict_assert_model_ref, registry)
    registry.stream = types.MethodType(_strict_stream, registry)
    registry.call = types.MethodType(_strict_call, registry)
    registry._zeron_strict_wrapped = True
    logger.info("zeron_xmc: strict default-deny model access enabled")


def unregister_strict_server(server: Any) -> None:
    """Remove strict model enforcement registration for ``server`` on shutdown."""
    repos_id = getattr(server, "_zeron_strict_repos_id", None)
    if repos_id is not None:
        with _HOOK_LOCK:
            _STRICT_REPOS.pop(repos_id, None)
        server._zeron_strict_repos_id = None

    runtime = getattr(server, "app_runtime", None)
    registry = getattr(runtime, "agent_registry", None) if runtime is not None else None
    if registry is not None and getattr(registry, "_zeron_strict_wrapped", False):
        orig = getattr(registry, "_zeron_orig_methods", None)
        if orig is not None:
            orig_assert, orig_stream, orig_call = orig
            registry._assert_model_ref = orig_assert
            registry.stream = orig_stream
            registry.call = orig_call
        registry._zeron_strict_wrapped = False
        registry._zeron_orig_methods = None
