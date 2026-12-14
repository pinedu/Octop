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

from octop.infra.crypto.sealed_repos import SealedProviderRepo
from octop.infra.server import OctopServer

from zeron_xmc.config import (
    DEFAULT_MODEL_CONTEXT_WINDOW,
    DEFAULT_MODEL_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL_PROVIDER_NAME,
    BuiltinProviderSpec,
    ZeronXmcConfig,
)
from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import PlatformStateRepo, UserModelGrantRepo

logger = logging.getLogger(__name__)

_PROVIDER_STATE_PREFIX = "builtin_default_provider_v1:"
_USER_GRANT_STATE_PREFIX = "user_default_models_v1:"
_DEFAULT_PROVIDER_NOTE = "平台内置默认模型服务（服务端托管鉴权）"
_EXTRA_PROVIDER_NOTE = "平台内置模型服务（服务端托管鉴权）"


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
    model_entries: list[dict[str, Any]] | None = None,
) -> str:
    fields: dict[str, Any] = {
        "provider_name": provider_name,
        "kind": kind,
        "base_url": base_url,
        "api_key_sha256": hashlib.sha256(api_key.encode("utf-8")).hexdigest(),
        "primary_model_id": primary_model_id,
        "model_ids": model_ids,
    }
    if model_entries is not None:
        fields["model_entries"] = model_entries
    payload = json.dumps(fields, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _refs_fingerprint(refs: list[str]) -> str:
    return hashlib.sha256(json.dumps(sorted(refs)).encode("utf-8")).hexdigest()


def _model_entry(model_id: str, *, context_window: int, max_output_tokens: int) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": model_id,
        "enabled": True,
        "input": ["text"],
        "context_window": context_window,
        "max_output_tokens": max_output_tokens,
    }


def _build_model_entries(model_ids: list[str]) -> list[dict[str, Any]]:
    return [
        _model_entry(
            mid,
            context_window=DEFAULT_MODEL_CONTEXT_WINDOW,
            max_output_tokens=DEFAULT_MODEL_MAX_OUTPUT_TOKENS,
        )
        for mid in model_ids
    ]


def _extra_provider_entries(spec: BuiltinProviderSpec) -> list[dict[str, Any]]:
    return [
        _model_entry(
            m.id,
            context_window=m.context_window,
            max_output_tokens=m.max_output_tokens,
        )
        for m in spec.models
    ]


def _upsert_provider(
    provider_repo: SealedProviderRepo,
    state_repo: PlatformStateRepo,
    *,
    name: str,
    kind: str,
    base_url: str,
    api_key: str,
    primary_model_id: str,
    model_entries: list[dict[str, Any]],
    fingerprint: str,
    note: str,
) -> bool:
    """Create or refresh one provider row when its config fingerprint changed."""
    state_key = f"{_PROVIDER_STATE_PREFIX}{name}"
    existing = provider_repo.get_by_name(name)
    if existing is not None and state_repo.get(state_key) == fingerprint:
        return False
    models_json = json.dumps(model_entries, ensure_ascii=False)
    extra_json = json.dumps(
        {
            "default_model": primary_model_id,
            "stream_usage": True,
        },
        ensure_ascii=False,
    )
    if existing is None:
        provider_repo.create(
            name=name,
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
    return True


async def ensure_builtin_default_provider(
    server: OctopServer,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> bool:
    """Idempotently seed or refresh the server-managed built-in model providers.

    Covers the default provider (``default_model_*``) and every entry in
    ``extra_model_providers``. Returns ``True`` when a provider or the active
    model was created/updated.
    """
    if server.services is None:
        return False

    provider_name, model_ids, primary_model_id = configured_builtin_models(config)
    extras = list(config.extra_model_providers)
    if (not provider_name or not model_ids) and not extras:
        return False

    db = server.services.db
    provider_repo = server.services.provider_repo
    settings_repo = server.services.settings_repo

    def _upsert() -> tuple[list[str], str]:
        state_repo = PlatformStateRepo(db)
        changed: list[str] = []
        new_active_provider = ""

        if provider_name and model_ids:
            kind = (config.default_model_provider_kind or "openai").strip() or "openai"
            base_url = config.default_model_base_url.strip().rstrip("/")
            api_key = config.default_model_api_key.strip()
            provider_changed = _upsert_provider(
                provider_repo,
                state_repo,
                name=provider_name,
                kind=kind,
                base_url=base_url,
                api_key=api_key,
                primary_model_id=primary_model_id,
                model_entries=_build_model_entries(model_ids),
                fingerprint=_provider_fingerprint(
                    provider_name=provider_name,
                    kind=kind,
                    base_url=base_url,
                    api_key=api_key,
                    primary_model_id=primary_model_id,
                    model_ids=model_ids,
                ),
                note=_DEFAULT_PROVIDER_NOTE,
            )
            if provider_changed:
                changed.append(provider_name)

            active_provider, active_model = settings_repo.get_active_model()
            needs_active_update = (
                not active_provider
                or not active_model
                or (
                    active_provider == provider_name
                    and (
                        active_model not in model_ids
                        or (provider_changed and active_model != primary_model_id)
                    )
                )
            )
            if needs_active_update:
                settings_repo.set_active_model(provider_name, primary_model_id)
                new_active_provider = provider_name

        for spec in extras:
            entries = _extra_provider_entries(spec)
            primary_id = spec.models[0].id
            if _upsert_provider(
                provider_repo,
                state_repo,
                name=spec.name,
                kind=spec.kind,
                base_url=spec.base_url,
                api_key=spec.api_key,
                primary_model_id=primary_id,
                model_entries=entries,
                fingerprint=_provider_fingerprint(
                    provider_name=spec.name,
                    kind=spec.kind,
                    base_url=spec.base_url,
                    api_key=spec.api_key,
                    primary_model_id=primary_id,
                    model_ids=[m.id for m in spec.models],
                    model_entries=entries,
                ),
                note=_EXTRA_PROVIDER_NOTE,
            ):
                changed.append(spec.name)

        if extras:
            active_provider, active_model = settings_repo.get_active_model()
            if not active_provider or not active_model:
                settings_repo.set_active_model(extras[0].name, extras[0].models[0].id)
                new_active_provider = extras[0].name

        return changed, new_active_provider

    changed, new_active_provider = await asyncio.to_thread(
        migrator.run_with_self_heal,
        db,
        _upsert,
    )
    if not changed and not new_active_provider:
        return False

    logger.info(
        "zeron_xmc: configured server-managed built-in model providers %r (active provider set: %r)",
        changed,
        new_active_provider or None,
    )
    if server.app_runtime is not None:
        for idx, name in enumerate(changed or [new_active_provider]):
            try:
                await server.app_runtime.agent_registry.on_provider_changed(
                    provider_name=name,
                    active_model_changed=bool(new_active_provider) and idx == 0,
                )
            except Exception as exc:
                logger.warning(
                    "zeron_xmc: failed to reload agents after seeding built-in provider %r: %s",
                    name,
                    exc,
                )
    return True


def ensure_user_builtin_model_grants(
    server: OctopServer,
    user_id: int,
    *,
    migrator: ExtensionMigrator,
    config: ZeronXmcConfig,
) -> list[str]:
    """Idempotently grant configured built-in models to *user_id* (additive, once per config).

    The default provider and each extra provider are tracked separately, so adding
    a new provider never re-grants default models an admin revoked earlier.
    """
    if not config.default_model_auto_grant or server.services is None:
        return []

    uid = int(user_id)
    groups: list[tuple[str, list[str]]] = []
    default_refs = builtin_model_refs(config)
    if default_refs:
        groups.append((f"{_USER_GRANT_STATE_PREFIX}{uid}", default_refs))
    for spec in config.extra_model_providers:
        groups.append(
            (
                f"{_USER_GRANT_STATE_PREFIX}{uid}:{spec.name}",
                [f"{spec.name}/{m.id}" for m in spec.models],
            )
        )
    if not groups:
        return []

    user_row = server.services.user_repo.get(uid)
    if user_row is not None and str(user_row.role) == "admin":
        return []

    db = server.services.db

    def _apply() -> list[str]:
        state_repo = PlatformStateRepo(db)
        grant_repo = UserModelGrantRepo(db)
        granted: list[str] = []
        for state_key, refs in groups:
            fingerprint = _refs_fingerprint(refs)
            if state_repo.get(state_key) == fingerprint:
                continue
            grant_repo.grant_for_users([uid], refs, granted_by=None)
            state_repo.set(state_key, fingerprint)
            granted.extend(refs)
        return granted

    granted = migrator.run_with_self_heal(db, _apply)
    if granted:
        logger.info(
            "zeron_xmc: auto-granted %d built-in model(s) to user_id=%d",
            len(granted),
            uid,
        )
    return granted
