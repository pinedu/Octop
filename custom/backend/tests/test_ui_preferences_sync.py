"""End-to-end tests for cross-device UI preference cloud roaming sync."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from tests.support.app import octop_client

from zeron_xmc.ui_preferences import (
    MAX_UI_PREF_VALUE_LEN,
    is_allowed_ui_pref_key,
    merge_ui_preferences,
)


async def _login_header(
    client: httpx.AsyncClient,
    username: str,
    password: str,
) -> dict[str, str]:
    resp = await client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, f"login failed for {username}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_ui_pref_allowlist_and_merge_semantics() -> None:
    """Allowlist blocks tokens/unsafe keys while supporting merges and null deletions."""
    assert is_allowed_ui_pref_key("appearance") is True
    assert is_allowed_ui_pref_key("pinned-experts") is True
    assert is_allowed_ui_pref_key("hidden-shared-experts") is True
    assert is_allowed_ui_pref_key("octop:chat-knowledge:agent_main-01") is True
    assert is_allowed_ui_pref_key("octop:chat-connectors:agent_main-01") is True

    # Sensitive & malformed keys must be rejected.
    assert is_allowed_ui_pref_key("auth_token") is False
    assert is_allowed_ui_pref_key("octop:wizard-token") is False
    assert is_allowed_ui_pref_key("octop:chat-knowledge:../etc/passwd") is False
    assert is_allowed_ui_pref_key("octop:chat-knowledge:") is False
    assert is_allowed_ui_pref_key("random-unknown-key") is False

    merged, ignored = merge_ui_preferences(
        {"appearance": '{"preference":"light"}', "octop:layout-mode": "classic"},
        {
            "appearance": '{"preference":"dark"}',
            "octop:layout-mode": None,
            "auth_token": "should-never-persist",
        },
    )
    assert merged == {"appearance": '{"preference":"dark"}'}
    assert ignored == ["auth_token"]

    with pytest.raises(ValueError, match="exceeds"):
        merge_ui_preferences({}, {"appearance": "x" * (MAX_UI_PREF_VALUE_LEN + 1)})


@pytest.mark.asyncio
async def test_ui_preferences_cross_device_sync_and_user_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preferences saved on Device A sync cleanly to Device B and stay isolated per user."""
    monkeypatch.setenv("OCTOP_HOME", str(tmp_path))
    monkeypatch.setenv("ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD", "ZeronAdmin2026!")

    async with octop_client(tmp_path) as (client, server):
        assert server.services is not None
        admin_headers = await _login_header(client, "admin", "ZeronAdmin2026!")

        # Unauthenticated calls must be rejected.
        assert (await client.get("/api/ext/ui-preferences")).status_code == 401
        assert (
            await client.patch("/api/ext/ui-preferences", json={"updates": {}})
        ).status_code == 401

        # Create two normal users: alice and bob.
        for uname, pwd in (("alice", "AliceUser2026!"), ("bob", "BobUser2026!")):
            res = await client.post(
                "/api/users",
                headers=admin_headers,
                json={"username": uname, "password": pwd, "role": "user"},
            )
            assert res.status_code == 201, res.text

        alice_headers = await _login_header(client, "alice", "AliceUser2026!")
        bob_headers = await _login_header(client, "bob", "BobUser2026!")

        # Fresh user has empty items and updated_at=None (so frontend knows it can seed).
        initial = await client.get("/api/ext/ui-preferences", headers=alice_headers)
        assert initial.status_code == 200
        assert initial.json()["items"] == {}
        assert initial.json()["updated_at"] is None

        # Device A: Alice sets dark theme, pins an expert, hides a shared expert,
        # chooses per-expert knowledge bases & connectors, and sets minimal layout.
        appearance = json.dumps(
            {"preference": "dark", "palette": "indigo", "customColor": "#1677ff"}
        )
        patch_a = await client.patch(
            "/api/ext/ui-preferences",
            headers=alice_headers,
            json={
                "updates": {
                    "appearance": appearance,
                    "pinned-experts": '["expert-hr","expert-fin"]',
                    "hidden-shared-experts": '["expert-legacy"]',
                    "expert-sort": "newest",
                    "octop:active-agent": "expert-hr",
                    "octop:layout-mode": "minimal",
                    "octop:chat-knowledge:expert-hr": '["kb-payroll-1"]',
                    "octop:chat-connectors:expert-hr": '["weknora"]',
                    "octop:knowledge-bases-docs-view": "table",
                    "auth_token": "secret-jwt-must-be-ignored",
                }
            },
        )
        assert patch_a.status_code == 200, patch_a.text
        body_a = patch_a.json()
        assert body_a["ignored_keys"] == ["auth_token"]
        assert "auth_token" not in body_a["items"]
        assert isinstance(body_a["updated_at"], int)

        # Device B (fresh login for Alice): receives every synced preference intact!
        alice_device_b = await _login_header(client, "alice", "AliceUser2026!")
        fetched_b = await client.get("/api/ext/ui-preferences", headers=alice_device_b)
        assert fetched_b.status_code == 200
        items_b = fetched_b.json()["items"]
        assert items_b == {
            "appearance": appearance,
            "expert-sort": "newest",
            "hidden-shared-experts": '["expert-legacy"]',
            "octop:active-agent": "expert-hr",
            "octop:chat-connectors:expert-hr": '["weknora"]',
            "octop:chat-knowledge:expert-hr": '["kb-payroll-1"]',
            "octop:knowledge-bases-docs-view": "table",
            "octop:layout-mode": "minimal",
            "pinned-experts": '["expert-hr","expert-fin"]',
        }

        # Device B deletes hidden-shared-experts and updates layout -> Device A sees exact diff.
        patch_b = await client.patch(
            "/api/ext/ui-preferences",
            headers=alice_device_b,
            json={
                "updates": {
                    "hidden-shared-experts": None,
                    "octop:layout-mode": "classic",
                }
            },
        )
        assert patch_b.status_code == 200
        assert "hidden-shared-experts" not in patch_b.json()["items"]
        assert patch_b.json()["items"]["octop:layout-mode"] == "classic"
        assert patch_b.json()["items"]["appearance"] == appearance

        # User isolation: Bob sees zero of Alice's preferences.
        bob_prefs = await client.get("/api/ext/ui-preferences", headers=bob_headers)
        assert bob_prefs.status_code == 200
        assert bob_prefs.json()["items"] == {}
        assert bob_prefs.json()["updated_at"] is None

        # Oversized value returns 4xx cleanly.
        too_big = await client.patch(
            "/api/ext/ui-preferences",
            headers=alice_headers,
            json={"updates": {"appearance": "a" * (MAX_UI_PREF_VALUE_LEN + 10)}},
        )
        assert too_big.status_code == 400
