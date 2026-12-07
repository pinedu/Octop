"""Server-side built-in default LLM provider seeding and per-user auto-grant.

Credentials (API key & upstream endpoint) live exclusively on the server
(environment / encrypted ``providers`` table via ``SealedProviderRepo``) and are
never exposed to frontend clients or non-admin API callers.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any

from octop.infra.server import OctopServer

from zeron_xmc.config import DEFAULT_MODEL_PROVIDER_NAME, ZeronXmcConfig
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import PlatformStateRepo, UserModelGrantRepo

logger = logging.getLogger(__name__)

_PROVIDER_STATE_PREFIX = "builtin_default_provider_v1:"
_USER_GRANT_STATE_PREFIX = "user_default_models_v1:"
_DEFAULT_CONTEXT_WINDOW = 204_800
_DEFAULT_MAX_OUTPUT_TOKENS = 16_384


def configured_builtin_models(config: ZeronXmcConfig) -> tuple[str, list[str], str]:
    """Return ``(provider_name, ordered_model_ids, primary_model_id)`` when configured."""
    base_url = config.default_model_base_url.strip()
    api_key = config.default_model_api_key.strip()
    if not base_url or not api_key:
        return "", [], ""

    provider_name = (config.default_model_provider_name or DEFAULT_MODEL_PROVIDER_NAME).strip()
    if not provider_name:
        provider_name = DEFAULT_MODEL_PROVIDER_NAME

    ordered: list[str] = []
    primary = config.default_model_id.strip()
    if primary:
        ordered.append(primary)
    for raw_id in config.default_model_ids:
        mid = str(raw_id or "").strip()
        if mid and mid not in ordered:
            ordered.append(mid)
    if not ordered:
        return "", [], ""
    if not primary:
        primary = ordered[0]
    return provider_name, ordered, primary


def builtin_model_refs(config: ZeronXmcConfig) -> list[str]:
    """Return ``provider/model`` references for all configured built-in models."""
    provider_name, model_ids, _primary = configured_builtin_models(config)
    if not provider_name or not model_ids:
        return []
    return [f"{provider_name}/{mid}" for mid in model_ids]


def _provider_fingerprint(
    *,
    provider_name: str,
    kind: str,
    base_url: str,
    api_key: str,
    primary_model_id: str,
    model_ids: list[str],
) -> str:
    payload = json.dumps(
        {
            "provider_name": provider_name,
            "kind": kind,
            "base_url": base_url,
            "api_key_sha256": hashlib.sha256(api_key.encode("utf-8")).hexdigest(),
            "primary_model_id": primary_model_id,
            "model_ids": model_ids,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _refs_fingerprint(refs: list[str]) -> str:
    return hashlib.sha256(json.dumps(sorted(refs)).encode("utf-8")).hexdigest()


def _build_model_entries(model_ids: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for mid in model_ids:
        entries.append(
            {
                "id": mid,
                "name": mid,
                "enabled": True,
                "input": ["text"],
                "context_window": _DEFAULT_CONTEXT_WINDOW,
                "max_output_tokens": _DEFAULT_MAX_OUTPUT_TOKENS,
            }
        )
    return entries


async def ensure_builtin_default_provider(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> bool:
    """Idempotently seed or refresh the server-managed built-in default model provider.

    Returns ``True`` when the provider or active model was created/updated.
    """
    if server.services is None:
        return False

    provider_name, model_ids, primary_model_id = configured_builtin_models(config)
    if not provider_name or not model_ids:
        return False

    kind = (config.default_model_provider_kind or "openai").strip() or "openai"
    base_url = config.default_model_base_url.strip().rstrip("/")
    api_key = config.default_model_api_key.strip()
    fingerprint = _provider_fingerprint(
        provider_name=provider_name,
        kind=kind,
        base_url=base_url,
        api_key=api_key,
        primary_model_id=primary_model_id,
        model_ids=model_ids,
    )
    state_key = f"{_PROVIDER_STATE_PREFIX}{provider_name}"
    db = server.services.db
    provider_repo = server.services.provider_repo
    settings_repo = server.services.settings_repo

    def _upsert() -> tuple[bool, bool]:
        state_repo = PlatformStateRepo(db)
        existing = provider_repo.get_by_name(provider_name)
        recorded_fp = state_repo.get(state_key)
        provider_changed = False
        active_changed = False

        if existing is None or recorded_fp != fingerprint:
            models_json = json.dumps(_build_model_entries(model_ids), ensure_ascii=False)
            extra_json = json.dumps(
                {
                    "default_model": primary_model_id,
                    "stream_usage": True,
                },
                ensure_ascii=False,
            )
            note = "平台内置默认模型服务（服务端托管鉴权）"
            if existing is None:
                provider_repo.create(
                    name=provider_name,
                    kind=kind,
                    base_url=base_url,
                    api_key=api_key,
                    extra_json=extra_json,
                    models_json=models_json,
                    note=note,
                )
            else:
                provider_repo.update(
                    existing.id,
                    kind=kind,
                    base_url=base_url,
                    api_key=api_key,
                    extra_json=extra_json,
                    models_json=models_json,
                    note=note,
                    enabled=True,
                )
            state_repo.set(state_key, fingerprint)
            provider_changed = True

        active_provider, active_model = settings_repo.get_active_model()
        needs_active_update = not active_provider or not active_model or (
            active_provider == provider_name
            and (
                active_model not in model_ids
                or (provider_changed and active_model != primary_model_id)
            )
        )
        if needs_active_update:
            settings_repo.set_active_model(provider_name, primary_model_id)
            active_changed = True

        return provider_changed, active_changed

    provider_changed, active_changed = await asyncio.to_thread(
        migrator.run_with_self_heal,
        db,
        _upsert,
    )

    if provider_changed or active_changed:
        logger.info(
            "zeron_xmc: configured server-managed default model provider %r "
            "(default=%s, models=%d)",
            provider_name,
            primary_model_id,
            len(model_ids),
        )
        if server.app_runtime is not None:
            try:
                await server.app_runtime.agent_registry.on_provider_changed(
                    provider_name=provider_name,
                    active_model_changed=active_changed or provider_changed,
                )
            except Exception as exc:
                logger.warning(
                    "zeron_xmc: failed to reload agents after seeding default provider %r: %s",
                    provider_name,
                    exc,
                )
        return True
    return False


def ensure_user_builtin_model_grants(
    server: OctopServer,
    user_id: int,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> list[str]:
    """Idempotently grant configured built-in models to *user_id* (additive, once per config)."""
    if not config.default_model_auto_grant or server.services is None:
        return []
    refs = builtin_model_refs(config)
    if not refs:
        return []

    uid = int(user_id)
    user_row = server.services.user_repo.get(uid)
    if user_row is not None and str(user_row.role) == "admin":
        return []

    db = server.services.db
    fingerprint = _refs_fingerprint(refs)
    state_key = f"{_USER_GRANT_STATE_PREFIX}{uid}"

    def _apply() -> list[str]:
        state_repo = PlatformStateRepo(db)
        if state_repo.get(state_key) == fingerprint:
            return []
        grant_repo = UserModelGrantRepo(db)
        grant_repo.grant_for_users([uid], refs, granted_by=None)
        state_repo.set(state_key, fingerprint)
        return list(refs)

    granted = migrator.run_with_self_heal(db, _apply)
    if granted:
        logger.info(
            "zeron_xmc: auto-granted %d built-in default model(s) to user_id=%d",
            len(granted),
            uid,
        )
    return granted
