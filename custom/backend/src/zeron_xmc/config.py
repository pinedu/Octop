"""Layered configuration for the ZERON 薪莫愁 extension.

Precedence (highest to lowest):
1. ``ZERON_XMC_*`` process environment variables
2. ``~/.octop/config.json["zeron_xmc"]`` (or ``$OCTOP_HOME/config.json``)
3. Built-in defaults for ZERON 薪莫愁
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

CONFIG_NAMESPACE = "zeron_xmc"

DEFAULT_BRAND_NAME = "ZERON 薪莫愁"
DEFAULT_BRAND_SHORT_NAME = "ZERON"
DEFAULT_PRIMARY_COLOR = "#1677ff"
DEFAULT_DISABLE_SELF_UPDATE = True
DEFAULT_DISABLE_SETUP_WIZARD = True
DEFAULT_STRICT_MODEL_ACCESS = True
DEFAULT_MINIMAL_USER_PERMISSIONS = True
DEFAULT_BOOTSTRAP_ADMIN_USERNAME = "admin"
DEFAULT_BOOTSTRAP_ADMIN_DISPLAY_NAME = "平台管理员"
DEFAULT_BOOTSTRAP_ADMIN_LOCALE = "zh"
DEFAULT_AUTO_ENABLE_KNOWLEDGE = True
DEFAULT_KNOWLEDGE_EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5"
DEFAULT_BUNDLED_EMBEDDING_DIR = ""
DEFAULT_BUNDLED_PLUGINS_DIR = ""
DEFAULT_BUNDLED_EXPERTS_DIR = ""
DEFAULT_MODEL_PROVIDER_NAME = "zeron-default"
DEFAULT_MODEL_PROVIDER_KIND = "openai"
DEFAULT_MODEL_AUTO_GRANT = True
DEFAULT_MODEL_CONTEXT_WINDOW = 204_800
DEFAULT_MODEL_MAX_OUTPUT_TOKENS = 16_384
DEFAULT_DESKTOP_GITHUB_REPO = "pinedu/Octop"
DEFAULT_DESKTOP_TAG_PREFIX = "fork-v"
DEFAULT_DESKTOP_METADATA_TTL = 300
DEFAULT_DESKTOP_GITHUB_API_BASE = "https://api.github.com"

# Default hidden upstream connectors (C05 tencent-ardot, C11 dida365, C16 obsidian-cli, C23 gitea)
DEFAULT_DISABLED_CONNECTOR_KINDS: tuple[str, ...] = (
    "tencent-ardot",
    "dida365",
    "obsidian-cli",
    "gitea",
)

# Default hidden upstream built-in skills (K. Apple macOS exclusive suite)
DEFAULT_DISABLED_BUILTIN_SKILLS: tuple[str, ...] = (
    "apple-notes",
    "apple-reminders",
    "findmy",
    "imessage",
)

# Minimal default permission keys for standard business users (Chat is always ungated):
# Experts, Automation (Cron Tasks), Skills & Agent Plugins (to toggle built-in
# capabilities on/off), Knowledge Bases, and Connectors. Admins can grant
# additional permissions per role/user.
MINIMAL_USER_ROLE_PERMISSIONS: tuple[str, ...] = (
    "experts",
    "tasks",
    "skills",
    "agent_plugins",
    "knowledge_bases",
    "connector_enabled",
    "connector_builtin",
    "connector_custom",
)

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


@dataclass(frozen=True)
class BuiltinModelSpec:
    """One chat model served by a server-managed built-in provider."""

    id: str
    context_window: int = DEFAULT_MODEL_CONTEXT_WINDOW
    max_output_tokens: int = DEFAULT_MODEL_MAX_OUTPUT_TOKENS


@dataclass(frozen=True)
class BuiltinProviderSpec:
    """An additional server-managed built-in provider (own endpoint and API key)."""

    name: str
    base_url: str
    api_key: str = field(repr=False)
    models: tuple[BuiltinModelSpec, ...]
    kind: str = DEFAULT_MODEL_PROVIDER_KIND


@dataclass(frozen=True)
class ZeronXmcConfig:
    """Resolved runtime configuration for ``zeron_xmc``."""

    brand_name: str = DEFAULT_BRAND_NAME
    brand_short_name: str = DEFAULT_BRAND_SHORT_NAME
    primary_color: str = DEFAULT_PRIMARY_COLOR
    disable_self_update: bool = DEFAULT_DISABLE_SELF_UPDATE
    extra_cors_origins: tuple[str, ...] = ()
    disable_setup_wizard: bool = DEFAULT_DISABLE_SETUP_WIZARD
    strict_model_access: bool = DEFAULT_STRICT_MODEL_ACCESS
    minimal_user_permissions: bool = DEFAULT_MINIMAL_USER_PERMISSIONS
    bootstrap_admin_username: str = DEFAULT_BOOTSTRAP_ADMIN_USERNAME
    bootstrap_admin_password: str = ""
    bootstrap_admin_display_name: str = DEFAULT_BOOTSTRAP_ADMIN_DISPLAY_NAME
    bootstrap_admin_email: str = ""
    bootstrap_admin_locale: str = DEFAULT_BOOTSTRAP_ADMIN_LOCALE
    auto_enable_knowledge: bool = DEFAULT_AUTO_ENABLE_KNOWLEDGE
    knowledge_embedding_model: str = DEFAULT_KNOWLEDGE_EMBEDDING_MODEL
    bundled_embedding_dir: str = DEFAULT_BUNDLED_EMBEDDING_DIR
    bundled_plugins_dir: str = DEFAULT_BUNDLED_PLUGINS_DIR
    bundled_experts_dir: str = DEFAULT_BUNDLED_EXPERTS_DIR
    default_model_provider_name: str = DEFAULT_MODEL_PROVIDER_NAME
    default_model_provider_kind: str = DEFAULT_MODEL_PROVIDER_KIND
    default_model_base_url: str = ""
    default_model_api_key: str = field(default="", repr=False)
    default_model_id: str = ""
    default_model_ids: tuple[str, ...] = ()
    default_model_auto_grant: bool = DEFAULT_MODEL_AUTO_GRANT
    extra_model_providers: tuple[BuiltinProviderSpec, ...] = ()
    disabled_connector_kinds: tuple[str, ...] = DEFAULT_DISABLED_CONNECTOR_KINDS
    disabled_builtin_skills: tuple[str, ...] = DEFAULT_DISABLED_BUILTIN_SKILLS
    desktop_github_repo: str = DEFAULT_DESKTOP_GITHUB_REPO
    desktop_github_token: str = field(default="", repr=False)
    desktop_tag_prefix: str = DEFAULT_DESKTOP_TAG_PREFIX
    desktop_cache_dir: str = ""
    desktop_metadata_ttl: int = DEFAULT_DESKTOP_METADATA_TTL
    desktop_github_api_base: str = DEFAULT_DESKTOP_GITHUB_API_BASE


def _default_config_path() -> Path:
    octop_home = (os.environ.get("OCTOP_HOME") or "").strip()
    root = Path(octop_home).expanduser() if octop_home else Path.home() / ".octop"
    return root / "config.json"


def _read_config_section(config_path: Path) -> dict[str, Any]:
    if not config_path.is_file():
        return {}
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("zeron_xmc: failed to read %s (%s); using defaults", config_path, exc)
        return {}
    if not isinstance(raw, dict):
        return {}
    section = raw.get(CONFIG_NAMESPACE)
    return section if isinstance(section, dict) else {}


def _parse_bool(value: Any, *, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in _TRUE_VALUES:
            return True
        if norm in _FALSE_VALUES:
            return False
    return default


def _parse_origins(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",") if part.strip()]
        return tuple(dict.fromkeys(items))
    if isinstance(value, (list, tuple, set)):
        items = [str(part).strip() for part in value if str(part).strip()]
        return tuple(dict.fromkeys(items))
    return ()


def _non_empty_str(value: Any, *, fallback: str) -> str:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            return stripped
    return fallback


def _optional_str(value: Any, *, fallback: str = "") -> str:
    if isinstance(value, str):
        return value.strip()
    return fallback


def _parse_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        if isinstance(value, bool):
            return default
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_extra_model_providers(
    value: Any,
    *,
    reserved_name: str,
) -> tuple[BuiltinProviderSpec, ...]:
    """Parse ``extra_model_providers`` (a list, or a JSON string of one from env)."""
    if isinstance(value, str):
        if not value.strip():
            return ()
        try:
            value = json.loads(value)
        except ValueError as exc:
            logger.warning("zeron_xmc: invalid extra_model_providers JSON (%s); ignoring", exc)
            return ()
    if not isinstance(value, list):
        return ()

    specs: list[BuiltinProviderSpec] = []
    seen_names = {reserved_name}
    for raw in value:
        if not isinstance(raw, dict):
            continue
        name = _optional_str(raw.get("name"))
        base_url = _optional_str(raw.get("base_url")).rstrip("/")
        api_key = _optional_str(raw.get("api_key"))
        raw_models = raw.get("models")
        models: list[BuiltinModelSpec] = []
        for raw_model in raw_models if isinstance(raw_models, list) else []:
            if isinstance(raw_model, str):
                raw_model = {"id": raw_model}
            if not isinstance(raw_model, dict):
                continue
            model_id = _optional_str(raw_model.get("id"))
            if not model_id or any(m.id == model_id for m in models):
                continue
            models.append(
                BuiltinModelSpec(
                    id=model_id,
                    context_window=_parse_int(
                        raw_model.get("context_window"),
                        default=DEFAULT_MODEL_CONTEXT_WINDOW,
                        minimum=1024,
                        maximum=100_000_000,
                    ),
                    max_output_tokens=_parse_int(
                        raw_model.get("max_output_tokens"),
                        default=DEFAULT_MODEL_MAX_OUTPUT_TOKENS,
                        minimum=256,
                        maximum=10_000_000,
                    ),
                )
            )
        if not name or not base_url or not api_key or not models or name in seen_names:
            logger.warning(
                "zeron_xmc: skipping invalid or duplicate extra model provider %r",
                name,
            )
            continue
        seen_names.add(name)
        specs.append(
            BuiltinProviderSpec(
                name=name,
                kind=_non_empty_str(raw.get("kind"), fallback=DEFAULT_MODEL_PROVIDER_KIND),
                base_url=base_url,
                api_key=api_key,
                models=tuple(models),
            )
        )
    return tuple(specs)


def load_extension_config(config_path: Path | None = None) -> ZeronXmcConfig:
    """Load ZERON 薪莫愁 extension configuration with env overrides."""
    target_path = config_path if config_path is not None else _default_config_path()
    section = _read_config_section(target_path)

    brand_name = _non_empty_str(section.get("brand_name"), fallback=DEFAULT_BRAND_NAME)
    brand_short_name = _non_empty_str(
        section.get("brand_short_name"),
        fallback=DEFAULT_BRAND_SHORT_NAME,
    )
    primary_color = _non_empty_str(section.get("primary_color"), fallback=DEFAULT_PRIMARY_COLOR)
    disable_self_update = _parse_bool(
        section.get("disable_self_update"),
        default=DEFAULT_DISABLE_SELF_UPDATE,
    )
    extra_cors_origins = _parse_origins(section.get("extra_cors_origins"))
    disable_setup_wizard = _parse_bool(
        section.get("disable_setup_wizard"),
        default=DEFAULT_DISABLE_SETUP_WIZARD,
    )
    strict_model_access = _parse_bool(
        section.get("strict_model_access"),
        default=DEFAULT_STRICT_MODEL_ACCESS,
    )
    minimal_user_permissions = _parse_bool(
        section.get("minimal_user_permissions"),
        default=DEFAULT_MINIMAL_USER_PERMISSIONS,
    )
    bootstrap_admin_username = _non_empty_str(
        section.get("bootstrap_admin_username"),
        fallback=DEFAULT_BOOTSTRAP_ADMIN_USERNAME,
    )
    bootstrap_admin_password = _optional_str(section.get("bootstrap_admin_password"))
    bootstrap_admin_display_name = _non_empty_str(
        section.get("bootstrap_admin_display_name"),
        fallback=DEFAULT_BOOTSTRAP_ADMIN_DISPLAY_NAME,
    )
    bootstrap_admin_email = _optional_str(section.get("bootstrap_admin_email"))
    bootstrap_admin_locale = _non_empty_str(
        section.get("bootstrap_admin_locale"),
        fallback=DEFAULT_BOOTSTRAP_ADMIN_LOCALE,
    )
    auto_enable_knowledge = _parse_bool(
        section.get("auto_enable_knowledge"),
        default=DEFAULT_AUTO_ENABLE_KNOWLEDGE,
    )
    knowledge_embedding_model = _non_empty_str(
        section.get("knowledge_embedding_model"),
        fallback=DEFAULT_KNOWLEDGE_EMBEDDING_MODEL,
    )
    bundled_embedding_dir = _optional_str(
        section.get("bundled_embedding_dir"),
        fallback=DEFAULT_BUNDLED_EMBEDDING_DIR,
    )
    bundled_plugins_dir = _optional_str(
        section.get("bundled_plugins_dir"),
        fallback=DEFAULT_BUNDLED_PLUGINS_DIR,
    )
    bundled_experts_dir = _optional_str(
        section.get("bundled_experts_dir"),
        fallback=DEFAULT_BUNDLED_EXPERTS_DIR,
    )
    default_model_provider_name = _non_empty_str(
        section.get("default_model_provider_name"),
        fallback=DEFAULT_MODEL_PROVIDER_NAME,
    )
    default_model_provider_kind = _non_empty_str(
        section.get("default_model_provider_kind"),
        fallback=DEFAULT_MODEL_PROVIDER_KIND,
    )
    default_model_base_url = _optional_str(section.get("default_model_base_url"))
    default_model_api_key = _optional_str(section.get("default_model_api_key"))
    default_model_id = _optional_str(section.get("default_model_id"))
    default_model_ids = _parse_origins(section.get("default_model_ids"))
    default_model_auto_grant = _parse_bool(
        section.get("default_model_auto_grant"),
        default=DEFAULT_MODEL_AUTO_GRANT,
    )
    disabled_connector_kinds = (
        _parse_origins(section.get("disabled_connector_kinds"))
        if "disabled_connector_kinds" in section
        else DEFAULT_DISABLED_CONNECTOR_KINDS
    )
    disabled_builtin_skills = (
        _parse_origins(section.get("disabled_builtin_skills"))
        if "disabled_builtin_skills" in section
        else DEFAULT_DISABLED_BUILTIN_SKILLS
    )
    desktop_github_repo = _optional_str(
        section.get("desktop_github_repo"),
        fallback=DEFAULT_DESKTOP_GITHUB_REPO,
    )
    desktop_github_token = _optional_str(section.get("desktop_github_token"))
    desktop_tag_prefix = _non_empty_str(
        section.get("desktop_tag_prefix"),
        fallback=DEFAULT_DESKTOP_TAG_PREFIX,
    )
    desktop_cache_dir = _optional_str(section.get("desktop_cache_dir"))
    desktop_metadata_ttl = _parse_int(
        section.get("desktop_metadata_ttl"),
        default=DEFAULT_DESKTOP_METADATA_TTL,
        minimum=30,
        maximum=86400,
    )
    desktop_github_api_base = _non_empty_str(
        section.get("desktop_github_api_base"),
        fallback=DEFAULT_DESKTOP_GITHUB_API_BASE,
    ).rstrip("/")

    env_brand = os.environ.get("ZERON_XMC_BRAND_NAME")
    if env_brand is not None and env_brand.strip():
        brand_name = env_brand.strip()

    env_short = os.environ.get("ZERON_XMC_BRAND_SHORT_NAME")
    if env_short is not None and env_short.strip():
        brand_short_name = env_short.strip()

    env_color = os.environ.get("ZERON_XMC_PRIMARY_COLOR")
    if env_color is not None and env_color.strip():
        primary_color = env_color.strip()

    env_disable_update = os.environ.get("ZERON_XMC_DISABLE_SELF_UPDATE")
    if env_disable_update is not None and env_disable_update.strip():
        disable_self_update = _parse_bool(env_disable_update, default=disable_self_update)

    env_cors = os.environ.get("ZERON_XMC_EXTRA_CORS_ORIGINS")
    if env_cors is not None:
        extra_cors_origins = _parse_origins(env_cors)

    env_disable_setup = os.environ.get("ZERON_XMC_DISABLE_SETUP_WIZARD")
    if env_disable_setup is not None and env_disable_setup.strip():
        disable_setup_wizard = _parse_bool(env_disable_setup, default=disable_setup_wizard)

    env_strict_models = os.environ.get("ZERON_XMC_STRICT_MODEL_ACCESS")
    if env_strict_models is not None and env_strict_models.strip():
        strict_model_access = _parse_bool(env_strict_models, default=strict_model_access)

    env_minimal_perms = os.environ.get("ZERON_XMC_MINIMAL_USER_PERMISSIONS")
    if env_minimal_perms is not None and env_minimal_perms.strip():
        minimal_user_permissions = _parse_bool(
            env_minimal_perms,
            default=minimal_user_permissions,
        )

    env_admin_user = os.environ.get("ZERON_XMC_BOOTSTRAP_ADMIN_USERNAME")
    if env_admin_user is not None and env_admin_user.strip():
        bootstrap_admin_username = env_admin_user.strip()

    env_admin_pass = os.environ.get("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD")
    if env_admin_pass is not None and env_admin_pass.strip():
        bootstrap_admin_password = env_admin_pass.strip()

    env_admin_display = os.environ.get("ZERON_XMC_BOOTSTRAP_ADMIN_DISPLAY_NAME")
    if env_admin_display is not None and env_admin_display.strip():
        bootstrap_admin_display_name = env_admin_display.strip()

    env_admin_email = os.environ.get("ZERON_XMC_BOOTSTRAP_ADMIN_EMAIL")
    if env_admin_email is not None:
        bootstrap_admin_email = env_admin_email.strip()

    env_admin_locale = os.environ.get("ZERON_XMC_BOOTSTRAP_ADMIN_LOCALE")
    if env_admin_locale is not None and env_admin_locale.strip():
        bootstrap_admin_locale = env_admin_locale.strip()

    env_auto_kb = os.environ.get("ZERON_XMC_AUTO_ENABLE_KNOWLEDGE")
    if env_auto_kb is not None and env_auto_kb.strip():
        auto_enable_knowledge = _parse_bool(env_auto_kb, default=auto_enable_knowledge)

    env_kb_model = os.environ.get("ZERON_XMC_KNOWLEDGE_EMBEDDING_MODEL")
    if env_kb_model is not None and env_kb_model.strip():
        knowledge_embedding_model = env_kb_model.strip()

    env_bundled_dir = os.environ.get("ZERON_XMC_BUNDLED_EMBEDDING_DIR")
    if env_bundled_dir is not None:
        bundled_embedding_dir = env_bundled_dir.strip()

    env_plugins_dir = os.environ.get("ZERON_XMC_BUNDLED_PLUGINS_DIR")
    if env_plugins_dir is not None:
        bundled_plugins_dir = env_plugins_dir.strip()

    env_experts_dir = os.environ.get("ZERON_XMC_BUNDLED_EXPERTS_DIR")
    if env_experts_dir is not None:
        bundled_experts_dir = env_experts_dir.strip()

    env_dm_provider = os.environ.get("ZERON_XMC_DEFAULT_MODEL_PROVIDER_NAME")
    if env_dm_provider is not None and env_dm_provider.strip():
        default_model_provider_name = env_dm_provider.strip()

    env_dm_kind = os.environ.get("ZERON_XMC_DEFAULT_MODEL_PROVIDER_KIND")
    if env_dm_kind is not None and env_dm_kind.strip():
        default_model_provider_kind = env_dm_kind.strip()

    env_dm_base_url = os.environ.get("ZERON_XMC_DEFAULT_MODEL_BASE_URL")
    if env_dm_base_url is not None:
        default_model_base_url = env_dm_base_url.strip()

    env_dm_api_key = os.environ.get("ZERON_XMC_DEFAULT_MODEL_API_KEY")
    if env_dm_api_key is not None:
        default_model_api_key = env_dm_api_key.strip()

    env_dm_id = os.environ.get("ZERON_XMC_DEFAULT_MODEL_ID")
    if env_dm_id is not None:
        default_model_id = env_dm_id.strip()

    env_dm_ids = os.environ.get("ZERON_XMC_DEFAULT_MODEL_IDS")
    if env_dm_ids is not None:
        default_model_ids = _parse_origins(env_dm_ids)

    env_dm_auto_grant = os.environ.get("ZERON_XMC_DEFAULT_MODEL_AUTO_GRANT")
    if env_dm_auto_grant is not None and env_dm_auto_grant.strip():
        default_model_auto_grant = _parse_bool(
            env_dm_auto_grant,
            default=default_model_auto_grant,
        )

    extra_model_providers_raw: Any = section.get("extra_model_providers")
    env_extra_providers = os.environ.get("ZERON_XMC_EXTRA_MODEL_PROVIDERS")
    if env_extra_providers is not None:
        extra_model_providers_raw = env_extra_providers
    extra_model_providers = _parse_extra_model_providers(
        extra_model_providers_raw,
        reserved_name=default_model_provider_name,
    )

    env_disabled_conns = os.environ.get("ZERON_XMC_DISABLED_CONNECTOR_KINDS")
    if env_disabled_conns is not None:
        disabled_connector_kinds = (
            ()
            if env_disabled_conns.strip().lower() == "none"
            else _parse_origins(env_disabled_conns)
        )

    env_disabled_skills = os.environ.get("ZERON_XMC_DISABLED_BUILTIN_SKILLS")
    if env_disabled_skills is not None:
        disabled_builtin_skills = (
            ()
            if env_disabled_skills.strip().lower() == "none"
            else _parse_origins(env_disabled_skills)
        )

    env_desktop_repo = os.environ.get("ZERON_XMC_DESKTOP_GITHUB_REPO")
    if env_desktop_repo is not None:
        desktop_github_repo = env_desktop_repo.strip()

    env_desktop_token = os.environ.get("ZERON_XMC_DESKTOP_GITHUB_TOKEN")
    if env_desktop_token is not None:
        desktop_github_token = env_desktop_token.strip()

    env_desktop_prefix = os.environ.get("ZERON_XMC_DESKTOP_TAG_PREFIX")
    if env_desktop_prefix is not None and env_desktop_prefix.strip():
        desktop_tag_prefix = env_desktop_prefix.strip()

    env_desktop_cache = os.environ.get("ZERON_XMC_DESKTOP_CACHE_DIR")
    if env_desktop_cache is not None:
        desktop_cache_dir = env_desktop_cache.strip()

    env_desktop_ttl = os.environ.get("ZERON_XMC_DESKTOP_METADATA_TTL")
    if env_desktop_ttl is not None and env_desktop_ttl.strip():
        desktop_metadata_ttl = _parse_int(
            env_desktop_ttl,
            default=desktop_metadata_ttl,
            minimum=30,
            maximum=86400,
        )

    env_desktop_api_base = os.environ.get("ZERON_XMC_DESKTOP_GITHUB_API_BASE")
    if env_desktop_api_base is not None and env_desktop_api_base.strip():
        desktop_github_api_base = env_desktop_api_base.strip().rstrip("/")

    return ZeronXmcConfig(
        brand_name=brand_name,
        brand_short_name=brand_short_name,
        primary_color=primary_color,
        disable_self_update=disable_self_update,
        extra_cors_origins=extra_cors_origins,
        disable_setup_wizard=disable_setup_wizard,
        strict_model_access=strict_model_access,
        minimal_user_permissions=minimal_user_permissions,
        bootstrap_admin_username=bootstrap_admin_username,
        bootstrap_admin_password=bootstrap_admin_password,
        bootstrap_admin_display_name=bootstrap_admin_display_name,
        bootstrap_admin_email=bootstrap_admin_email,
        bootstrap_admin_locale=bootstrap_admin_locale,
        auto_enable_knowledge=auto_enable_knowledge,
        knowledge_embedding_model=knowledge_embedding_model,
        bundled_embedding_dir=bundled_embedding_dir,
        bundled_plugins_dir=bundled_plugins_dir,
        bundled_experts_dir=bundled_experts_dir,
        default_model_provider_name=default_model_provider_name,
        default_model_provider_kind=default_model_provider_kind,
        default_model_base_url=default_model_base_url,
        default_model_api_key=default_model_api_key,
        default_model_id=default_model_id,
        default_model_ids=default_model_ids,
        default_model_auto_grant=default_model_auto_grant,
        extra_model_providers=extra_model_providers,
        disabled_connector_kinds=disabled_connector_kinds,
        disabled_builtin_skills=disabled_builtin_skills,
        desktop_github_repo=desktop_github_repo,
        desktop_github_token=desktop_github_token,
        desktop_tag_prefix=desktop_tag_prefix,
        desktop_cache_dir=desktop_cache_dir,
        desktop_metadata_ttl=desktop_metadata_ttl,
        desktop_github_api_base=desktop_github_api_base,
    )
