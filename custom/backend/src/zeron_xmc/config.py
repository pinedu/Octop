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
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

CONFIG_NAMESPACE = "zeron_xmc"

DEFAULT_BRAND_NAME = "ZERON 薪莫愁"
DEFAULT_BRAND_SHORT_NAME = "ZERON"
DEFAULT_PRIMARY_COLOR = "#1677ff"
DEFAULT_DISABLE_SELF_UPDATE = True

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


@dataclass(frozen=True)
class ZeronXmcConfig:
    """Resolved runtime configuration for ``zeron_xmc``."""

    brand_name: str = DEFAULT_BRAND_NAME
    brand_short_name: str = DEFAULT_BRAND_SHORT_NAME
    primary_color: str = DEFAULT_PRIMARY_COLOR
    disable_self_update: bool = DEFAULT_DISABLE_SELF_UPDATE
    extra_cors_origins: tuple[str, ...] = ()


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

    return ZeronXmcConfig(
        brand_name=brand_name,
        brand_short_name=brand_short_name,
        primary_color=primary_color,
        disable_self_update=disable_self_update,
        extra_cors_origins=extra_cors_origins,
    )
