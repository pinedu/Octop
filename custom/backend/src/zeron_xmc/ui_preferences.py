"""Allowlist validation and normalization for cross-device UI preferences.

Only non-sensitive UI/UX preference keys are accepted by ``/api/ext/ui-preferences``.
Authentication tokens, wizard tokens, and arbitrary unknown keys are rejected so
the roaming store can never leak credentials or grow unbounded.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

MAX_UI_PREF_KEYS = 128
MAX_UI_PREF_VALUE_LEN = 16_384
MAX_UI_PREF_TOTAL_LEN = 65_536

_SUFFIX_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

# Canonical cloud keys (user-scoped localStorage keys like theme:user:<id> are
# mapped to user-independent names by the frontend before syncing).
EXACT_UI_PREF_KEYS: frozenset[str] = frozenset(
    {
        "appearance",
        "hidden-shared-experts",
        "pinned-experts",
        "expert-sort",
        "octop:active-agent",
        "octop:layout-mode",
        "octop:sidebar-minimal-pane-v2",
        "octop:sidebar:collapsed",
        "octop:sidebar-nav-groups",
        "octop:minimal-agent-folders-collapsed",
        "octop:chat-sidebar:open",
        "octop:chat-sidebar:width",
        "octop:chat-dock:mode",
        "octop:chat-dock:size",
        "octop:collapse-thinking",
        "octop:collapse-thinking:team",
        "octop:experts-view",
        "octop:knowledge-bases-docs-view",
        "octop:knowledge-bases:list-collapsed",
        "octop:knowledge-bases:doc-tree-collapsed",
        "octop:skill-packages:list-collapsed",
        "octop:admin-agents-view",
        "octop:workspace-drawer-tree-collapsed",
        "octop:skill-drawer-tree-collapsed",
        "octop:remote-browser:ai-agent",
        "octop:remote-browser:ai-thread",
        "octop:terminal-ai-thread:ops-engineer:v1",
        "octop:terminal-ai-layout-v2",
        "terminal-theme",
        "octop.customMcp.probeOnSave",
        "zeron:project-sidebar:mode",
        "zeron:project-folders-collapsed",
        "zeron:studio-dock:split",
    }
)

# Per-expert parameterized prefixes (e.g. octop:chat-knowledge:<agent_id>).
PREFIX_UI_PREF_KEYS: tuple[str, ...] = (
    "octop:chat-knowledge:",
    "octop:chat-connectors:",
)


def is_allowed_ui_pref_key(key: str) -> bool:
    """Return True iff *key* is on the safe non-sensitive UI preference allowlist."""
    if not isinstance(key, str) or not key or len(key) > 200:
        return False
    if key in EXACT_UI_PREF_KEYS:
        return True
    for prefix in PREFIX_UI_PREF_KEYS:
        if key.startswith(prefix):
            suffix = key[len(prefix) :]
            return bool(_SUFFIX_RE.fullmatch(suffix))
    return False


def merge_ui_preferences(
    existing: Mapping[str, str],
    updates: Mapping[str, str | None],
) -> tuple[dict[str, str], list[str]]:
    """Merge allowlisted *updates* into *existing*, removing keys whose value is ``None``.

    Returns ``(merged_items, ignored_keys)``. Raises ``ValueError`` when a valid key's
    value exceeds size bounds or the resulting map exceeds key/total-size quotas.
    """
    merged: dict[str, str] = {
        str(k): str(v)
        for k, v in existing.items()
        if is_allowed_ui_pref_key(str(k)) and isinstance(v, str)
    }
    ignored: list[str] = []

    for raw_key, raw_value in updates.items():
        key = str(raw_key)
        if not is_allowed_ui_pref_key(key):
            ignored.append(key)
            continue
        if raw_value is None:
            merged.pop(key, None)
            continue
        if not isinstance(raw_value, str):
            raise ValueError(f"preference value for {key!r} must be a string or null")
        if len(raw_value) > MAX_UI_PREF_VALUE_LEN:
            raise ValueError(
                f"preference value for {key!r} exceeds {MAX_UI_PREF_VALUE_LEN} characters"
            )
        merged[key] = raw_value

    if len(merged) > MAX_UI_PREF_KEYS:
        raise ValueError(f"at most {MAX_UI_PREF_KEYS} UI preferences can be stored per user")
    total_chars = sum(len(k) + len(v) for k, v in merged.items())
    if total_chars > MAX_UI_PREF_TOTAL_LEN:
        raise ValueError(
            f"total UI preference payload exceeds {MAX_UI_PREF_TOTAL_LEN} characters"
        )
    return dict(sorted(merged.items())), sorted(set(ignored))
