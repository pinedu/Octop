"""Built-in Xinmouchou Data Platform (``qxb``) MCP Streamable HTTP connector.

Zero-upstream-edit integration:
1. Registers the ``qxb`` connector entry in ``octop.infra.connectors.catalog``
   (``auth_kind="personal_token"``, ``mcp_mode="remote"``,
   ``remote_transport="streamable_http"``) targeting ``https://xbmcp.gshbzw.com/mcp``.
2. Wraps ``octop.infra.connectors.builder._build_remote_spec`` and
   ``validate_create_credentials`` to inject ``Authorization: Bearer <token>``
   and ``Accept: application/json, text/event-stream`` cleanly per user.
3. Provisions an active, default-open personal ``qxb`` connector row once per
   user (awaiting first-time Bearer token input), strictly isolated per user.
4. Persists the user's Bearer token encrypted in Octop's ``connectors`` table
   and mirrors it ONLY into that user's own agent workspaces
   (``.octop/qxb-mcp.json`` and ``.octop/qxb-user-auth.json``, mode 0600) so
   bundled report/judge skills and ``livesite-bridge`` reuse it seamlessly.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import httpx
import octop.infra.connectors.builder as _upstream_builder
import octop.infra.connectors.catalog as _upstream_catalog
from octop.infra.connectors.catalog import ConnectorCatalogEntry, LocalizedText
from octop.infra.connectors.default_open import build_instance_config_json, read_default_open
from octop.infra.connectors.probe import probe_streamable_http_mcp
from octop.infra.connectors.service import ConnectorService
from octop.infra.db.repos.connectors import ConnectorRepo, ConnectorRow
from octop.infra.server import OctopServer
from octop.infra.utils.ulid import new_ulid
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from zeron_xmc.db.migrate import ExtensionMigrator
from zeron_xmc.db.repos import PlatformStateRepo
from zeron_xmc.errors import ZeronXmcError

logger = logging.getLogger(__name__)

QXB_CONNECTOR_KIND = "qxb"
DEFAULT_QXB_MCP_URL = "https://xbmcp.gshbzw.com/mcp"
QXB_DISPLAY_NAME = "薪莫愁数据平台"
QXB_DESCRIPTION_ZH = (
    "薪莫愁平台标准 MCP Streamable HTTP 连接器（一用户一令牌、互相隔离），"
    "为薪莫愁专家团及劳资日报/周报/月报/超欠付插件提供实时数据能力。"
)
QXB_DESCRIPTION_EN = (
    "Built-in Xinmouchou MCP Streamable HTTP connector with per-user Bearer token isolation."
)

_CONNECTOR_MUTATION_RE = re.compile(r"^/api/connector-instances(?:/[^/]+)?$")
_BEARER_PREFIX_RE = re.compile(r"^Bearer\s+", re.IGNORECASE)
_HOOKS_INSTALLED = False


def qxb_mcp_url() -> str:
    """Resolve the configured ``qxb`` MCP Streamable HTTP endpoint."""
    raw = (os.environ.get("ZERON_XMC_QXB_MCP_URL") or "").strip()
    return raw or DEFAULT_QXB_MCP_URL


def normalize_qxb_token(raw: str) -> str:
    """Strip whitespace and optional leading ``Bearer `` prefix; reject control chars."""
    cleaned = _BEARER_PREFIX_RE.sub("", str(raw or "").strip()).strip()
    if any(ch in cleaned for ch in "\r\n\x00"):
        raise ValueError("接入令牌不能包含换行符或控制字符")
    return cleaned


def mask_qxb_token(token: str) -> str:
    """Return a non-sensitive masked preview of a Bearer token."""
    clean = token.strip()
    if not clean:
        return ""
    if len(clean) <= 10:
        return f"{clean[:2]}***{clean[-2:]}"
    return f"{clean[:6]}...{clean[-4:]}"


def _build_qxb_catalog_entry() -> ConnectorCatalogEntry:
    url = qxb_mcp_url()
    return ConnectorCatalogEntry(
        kind=QXB_CONNECTOR_KIND,
        name=LocalizedText(en="Xinmouchou Data Platform", zh=QXB_DISPLAY_NAME),
        description=LocalizedText(en=QXB_DESCRIPTION_EN, zh=QXB_DESCRIPTION_ZH),
        auth_kind="personal_token",
        doc_url=url,
        icon=QXB_CONNECTOR_KIND,
        color="#1677ff",
        phase="available",
        mcp_mode="remote",
        category="professional",
        auth_hint=LocalizedText(
            en=(
                "Enter your personal Bearer token (e.g. qat_...). Each user's token is "
                "strictly isolated and encrypted in your personal workspace."
            ),
            zh=(
                "首次使用请输入您的个人接入令牌（Authorization: Bearer <令牌>，形如 qat_...）。"
                "一用户一令牌、互相隔离，保存后自动加密持久化到您的个人环境中。"
            ),
        ),
        mcp_url=url,
        remote_transport="streamable_http",
    )


def install_qxb_connector_hooks() -> None:
    """Idempotently register the built-in ``qxb`` connector into Octop's catalog & builder."""
    global _HOOKS_INSTALLED

    # 1. Prepend catalog entry if absent (featured first in Connectors catalog).
    existing = _upstream_catalog._CATALOG
    if not any(entry.kind == QXB_CONNECTOR_KIND for entry in existing):
        _upstream_catalog._CATALOG = (_build_qxb_catalog_entry(), *existing)

    if _HOOKS_INSTALLED:
        return

    # 2. Wrap _build_remote_spec for kind == "qxb".
    orig_build_remote = _upstream_builder._build_remote_spec
    if not getattr(orig_build_remote, "_zeron_qxb_wrapped", False):

        def _wrapped_build_remote(
            entry: ConnectorCatalogEntry,
            creds: dict[str, Any],
        ) -> dict[str, Any]:
            if entry.kind == QXB_CONNECTOR_KIND:
                token = normalize_qxb_token(
                    str(creds.get("token") or creds.get("access_token") or "")
                )
                return {
                    "transport": "http",
                    "url": qxb_mcp_url(),
                    "headers": {
                        "Accept": "application/json, text/event-stream",
                        "Authorization": f"Bearer {token}",
                    },
                }
            return orig_build_remote(entry, creds)

        _wrapped_build_remote._zeron_qxb_wrapped = True  # type: ignore[attr-defined]
        _upstream_builder._build_remote_spec = _wrapped_build_remote

    # 3. Wrap validate_create_credentials on builder AND any module that imported it by name.
    orig_validate = _upstream_builder.validate_create_credentials
    if not getattr(orig_validate, "_zeron_qxb_wrapped", False):

        def _wrapped_validate(kind: str, credentials: dict[str, Any]) -> dict[str, Any]:
            if kind == QXB_CONNECTOR_KIND:
                raw = str(
                    credentials.get("token")
                    or credentials.get("access_token")
                    or credentials.get("api_key")
                    or ""
                )
                token = normalize_qxb_token(raw)
                if not token:
                    raise ValueError("token is required")
                return {"token": token}
            return orig_validate(kind, credentials)

        _wrapped_validate._zeron_qxb_wrapped = True  # type: ignore[attr-defined]
        _upstream_builder.validate_create_credentials = _wrapped_validate
        for mod_name in ("octop.infra.connectors.probe", "octop.api.routers.connectors"):
            mod = __import__(mod_name, fromlist=["validate_create_credentials"])
            if hasattr(mod, "validate_create_credentials"):
                mod.validate_create_credentials = _wrapped_validate

    _HOOKS_INSTALLED = True
    logger.info("zeron_xmc: registered built-in qxb MCP connector (%s)", qxb_mcp_url())


def _connector_service(server: OctopServer) -> ConnectorService:
    assert server.services is not None
    return ConnectorService(
        repo=server.services.connector_repo,
        secret_repo=server.services.secret_repo,
        settings_repo=server.services.settings_repo,
        config=server.services.config,
    )


def ensure_user_qxb_connector(
    server: OctopServer,
    user_id: int,
    *,
    migrator: ExtensionMigrator,
) -> ConnectorRow | None:
    """Provision a personal default-open ``qxb`` connector once per user.

    Tracked in ``ext_zeron_xmc_platform_state`` under ``user_qxb_seeded_v1:<uid>``
    so if a user later deletes or disables their connector, restart/login never
    forces it back on.
    """
    if server.services is None:
        return None

    install_qxb_connector_hooks()
    db = server.services.db
    repo = server.services.connector_repo
    state_key = f"user_qxb_seeded_v1:{int(user_id)}"

    def _provision() -> ConnectorRow | None:
        state_repo = PlatformStateRepo(db)
        existing = repo.get_by_user_kind(int(user_id), QXB_CONNECTOR_KIND)
        if existing is not None:
            if state_repo.get(state_key) != "1":
                state_repo.set(state_key, "1")
            return existing
        if state_repo.get(state_key) == "1":
            return None

        instance_id = new_ulid()
        mcp_name = _upstream_builder.mcp_server_name(QXB_CONNECTOR_KIND, instance_id)
        cfg_json = build_instance_config_json(
            kind=QXB_CONNECTOR_KIND,
            default_open=True,
            description=QXB_DESCRIPTION_ZH,
        )
        repo.create(
            instance_id=instance_id,
            user_id=int(user_id),
            kind=QXB_CONNECTOR_KIND,
            display_name=QXB_DISPLAY_NAME,
            mcp_server_name=mcp_name,
            config_json=cfg_json,
            shared=False,
        )
        state_repo.set(state_key, "1")
        logger.info(
            "zeron_xmc: provisioned built-in qxb connector %s for user_id=%d",
            instance_id,
            user_id,
        )
        return repo.get(instance_id)

    return migrator.run_with_self_heal(db, _provision)


def _write_private_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


def _sync_qxb_files_into_workspace(workspace_dir: Path, token: str | None) -> None:
    """Write or remove ``.zeron/qxb-mcp.json`` (plus legacy ``.octop/`` compat) and auth JSON."""
    target_dirs = (workspace_dir / ".zeron", workspace_dir / ".octop")

    if token:
        mcp_payload = {
            "mcpServers": {
                "qxb": {
                    "url": qxb_mcp_url(),
                    "headers": {"Authorization": f"Bearer {token}"},
                }
            }
        }
        existing_auth: dict[str, Any] = {}
        for d in target_dirs:
            auth_candidate = d / "qxb-user-auth.json"
            if auth_candidate.is_file():
                try:
                    loaded = json.loads(auth_candidate.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        existing_auth = loaded
                        break
                except (OSError, ValueError):
                    pass
        existing_auth["userMcpToken"] = token
        existing_auth.setdefault("authorizedProjects", [])
        meta = existing_auth.get("metadata")
        if not isinstance(meta, dict):
            meta = {}
        meta["source"] = "zeron_qxb_connector"
        existing_auth["metadata"] = meta

        for d in target_dirs:
            _write_private_json(d / "qxb-mcp.json", mcp_payload)
            _write_private_json(d / "qxb-user-auth.json", existing_auth)
    else:
        for d in target_dirs:
            for fname in ("qxb-mcp.json", "qxb-user-auth.json"):
                fp = d / fname
                if fp.is_file():
                    fp.unlink(missing_ok=True)


def _agent_workspace_dir(server: OctopServer, agent_id: str) -> Path | None:
    runtime = server.app_runtime
    if runtime is not None:
        try:
            agent = runtime.agent_registry.get_agent(agent_id)
            root_dir = getattr(getattr(agent, "workspace", None), "root_dir", None)
            if root_dir:
                return Path(str(root_dir))
        except Exception:
            pass
        try:
            resolved = runtime.agent_registry.resolve_workspace_dir(
                agent_id, persist_if_missing=False
            )
            if resolved:
                path = Path(str(resolved))
                if path.is_dir():
                    return path
        except Exception:
            pass
    candidate = server.paths.agent_workspace(agent_id)
    if candidate.is_dir():
        return candidate
    return None


def sync_user_qxb_workspace_files(server: OctopServer, user_id: int) -> int:
    """Mirror *user_id*'s own ``qxb`` Bearer token ONLY into *user_id*'s agent workspaces.

    When the user's connector is missing, disabled, or has no token, stale
    ``.octop/qxb-mcp.json`` / ``.octop/qxb-user-auth.json`` files are removed.
    """
    if server.services is None:
        return 0
    svc = _connector_service(server)
    row = server.services.connector_repo.get_by_user_kind(int(user_id), QXB_CONNECTOR_KIND)
    token: str | None = None
    if row is not None and row.status == "active" and row.has_credentials:
        creds = svc.decrypt(row.instance_id)
        candidate = normalize_qxb_token(
            str(creds.get("token") or creds.get("access_token") or "")
        )
        if candidate:
            token = candidate

    synced = 0
    for agent_row in server.services.agent_repo.list_by_user(int(user_id), include_disabled=True):
        if getattr(agent_row, "kind", None) == "team":
            continue
        ws_dir = _agent_workspace_dir(server, agent_row.agent_id)
        if ws_dir is None:
            continue
        try:
            _sync_qxb_files_into_workspace(ws_dir, token)
            synced += 1
        except OSError as exc:
            logger.warning(
                "zeron_xmc: failed to sync qxb workspace credentials for agent=%s user=%d: %s",
                agent_row.agent_id,
                user_id,
                exc,
            )
    return synced


async def probe_qxb_endpoint_health() -> dict[str, Any]:
    """Unauthenticated health probe: expects HTTP 401 + ``WWW-Authenticate: Bearer``."""
    url = qxb_mcp_url()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0), follow_redirects=False) as client:
            resp = await client.post(
                url,
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                headers={"Accept": "application/json, text/event-stream"},
            )
    except httpx.HTTPError as exc:
        return {"ok": False, "endpoint": url, "error": str(exc)}
    www_auth = resp.headers.get("www-authenticate", "")
    healthy = resp.status_code == 401 and "bearer" in www_auth.lower()
    return {
        "ok": healthy,
        "endpoint": url,
        "status_code": resp.status_code,
        "bearer_challenge": "bearer" in www_auth.lower(),
    }


def get_user_qxb_status(server: OctopServer, user_id: int) -> dict[str, Any]:
    """Return non-sensitive ``qxb`` connector status for *user_id*."""
    url = qxb_mcp_url()
    if server.services is None:
        return {
            "kind": QXB_CONNECTOR_KIND,
            "display_name": QXB_DISPLAY_NAME,
            "endpoint": url,
            "exists": False,
            "configured": False,
            "status": "disabled",
            "default_open": False,
            "instance_id": None,
            "mcp_server_name": None,
            "token_masked": "",
        }
    repo = server.services.connector_repo
    row = repo.get_by_user_kind(int(user_id), QXB_CONNECTOR_KIND)
    if row is None:
        return {
            "kind": QXB_CONNECTOR_KIND,
            "display_name": QXB_DISPLAY_NAME,
            "endpoint": url,
            "exists": False,
            "configured": False,
            "status": "disabled",
            "default_open": False,
            "instance_id": None,
            "mcp_server_name": None,
            "token_masked": "",
        }
    cfg = ConnectorRepo.parse_config_json(row)
    masked = ""
    if row.has_credentials:
        creds = _connector_service(server).decrypt(row.instance_id)
        raw_tok = str(creds.get("token") or creds.get("access_token") or "").strip()
        if raw_tok:
            masked = mask_qxb_token(raw_tok)
    return {
        "kind": QXB_CONNECTOR_KIND,
        "display_name": row.display_name,
        "endpoint": url,
        "exists": True,
        "configured": bool(row.has_credentials and masked),
        "status": row.status,
        "default_open": read_default_open(cfg),
        "instance_id": row.instance_id,
        "mcp_server_name": row.mcp_server_name,
        "token_masked": masked,
    }


async def save_user_qxb_token(
    server: OctopServer,
    user_id: int,
    raw_token: str,
    *,
    verify: bool = True,
    default_open: bool = True,
    migrator: ExtensionMigrator,
) -> dict[str, Any]:
    """Validate, encrypt, persist, and workspace-sync *user_id*'s personal ``qxb`` token."""
    if server.services is None:
        raise ZeronXmcError(
            code="SERVICE_UNAVAILABLE",
            status=503,
            message_zh="平台服务尚未就绪，请稍后重试。",
            message_en="Platform services are not ready.",
        )

    install_qxb_connector_hooks()
    try:
        token = normalize_qxb_token(raw_token)
    except ValueError as exc:
        raise ZeronXmcError(
            code="QXB_INVALID_TOKEN",
            status=400,
            message_zh=str(exc),
            message_en=str(exc),
        ) from exc

    if not token:
        raise ZeronXmcError(
            code="QXB_TOKEN_REQUIRED",
            status=400,
            message_zh="请输入您的个人接入令牌。",
            message_en="Personal Bearer token is required.",
        )

    probe_result: dict[str, Any] | None = None
    if verify:
        probe_result = await probe_streamable_http_mcp(
            qxb_mcp_url(),
            {
                "Accept": "application/json, text/event-stream",
                "Authorization": f"Bearer {token}",
            },
            kind=QXB_CONNECTOR_KIND,
        )
        if not probe_result.get("ok"):
            err_type = str(probe_result.get("error_type") or "connection")
            err_msg = str(probe_result.get("error") or "连接校验失败")
            if err_type == "auth":
                raise ZeronXmcError(
                    code="QXB_TOKEN_UNAUTHORIZED",
                    status=400,
                    message_zh=f"令牌验证未通过（401/403）：{err_msg}，请核对您的个人令牌。",
                    message_en=f"Token authorization failed: {err_msg}",
                    details=probe_result,
                )
            raise ZeronXmcError(
                code="QXB_CONNECT_FAILED",
                status=502,
                message_zh=f"连接薪莫愁数据平台失败：{err_msg}",
                message_en=f"Failed to connect to Xinmouchou MCP endpoint: {err_msg}",
                details=probe_result,
            )

    repo = server.services.connector_repo
    svc = _connector_service(server)
    existing = repo.get_by_user_kind(int(user_id), QXB_CONNECTOR_KIND)
    cfg_json = build_instance_config_json(
        kind=QXB_CONNECTOR_KIND,
        default_open=default_open,
        description=QXB_DESCRIPTION_ZH,
    )
    if existing is None:
        instance_id = new_ulid()
        mcp_name = _upstream_builder.mcp_server_name(QXB_CONNECTOR_KIND, instance_id)
        repo.create(
            instance_id=instance_id,
            user_id=int(user_id),
            kind=QXB_CONNECTOR_KIND,
            display_name=QXB_DISPLAY_NAME,
            mcp_server_name=mcp_name,
            config_json=cfg_json,
            shared=False,
        )
    else:
        instance_id = existing.instance_id
        repo.update_status(instance_id, "active")
        repo.update_config_json(instance_id, cfg_json)

    svc.encrypt_and_store(instance_id=instance_id, payload={"token": token})

    # Record state key so bootstrap knows this user has already been provisioned.
    db = server.services.db
    migrator.run_with_self_heal(
        db,
        lambda: PlatformStateRepo(db).set(f"user_qxb_seeded_v1:{int(user_id)}", "1"),
    )

    synced_workspaces = await asyncio.to_thread(sync_user_qxb_workspace_files, server, int(user_id))
    if server.app_runtime is not None:
        try:
            await server.app_runtime.agent_registry.reload_connectors_for_user(int(user_id))
        except Exception as exc:
            logger.warning(
                "zeron_xmc: failed to reload connectors for user_id=%d after saving qxb token: %s",
                user_id,
                exc,
            )

    status = get_user_qxb_status(server, int(user_id))
    status["synced_workspaces"] = synced_workspaces
    if probe_result is not None:
        status["tool_count"] = int(probe_result.get("tool_count") or 0)
    return status


class QxbConnectorSyncMiddleware:
    """Keep per-user ``.octop/qxb-mcp.json`` synced when users edit ``/api/connectors/instances``."""

    def __init__(self, app: ASGIApp, *, server: OctopServer) -> None:
        self.app = app
        self.server = server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "")).upper()
        path = str(scope.get("path", ""))
        if method not in {"POST", "PATCH", "DELETE"} or not _CONNECTOR_MUTATION_RE.fullmatch(path):
            await self.app(scope, receive, send)
            return

        status_code = 500

        async def _capture(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
            await send(message)

        await self.app(scope, receive, _capture)
        if 200 <= status_code < 300 and self.server.services is not None:
            # Resolve authenticated user from request.state.octop_user set by jwt_auth middleware.
            state = scope.get("state")
            user = state.get("octop_user") if isinstance(state, dict) else None
            uid = getattr(user, "id", None)
            if uid is not None:
                await asyncio.to_thread(sync_user_qxb_workspace_files, self.server, int(uid))
