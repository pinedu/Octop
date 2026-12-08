"""Offline AEC Construction Site Expert Market overrides for `/api/experts` & `/api/experts/hub`.

Replaces upstream cloud market (`octop.cloud` / `SkillHub`) and upstream IT ops templates
(`ops-engineer`, `tencent-cvm-ops`) with ZERON's built-in 12 AEC construction site experts,
supporting 3D filtering across:
  - Business Domain (`scene` / `domain`)
  - Construction Lifecycle Stage (`stage`)
  - Stakeholder Perspective (`perspective`: `owner` | `contractor`)
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from octop.api.common.agent import apply_agent_audience
from octop.api.common.agent_runtime import persisted_agent_settings
from octop.api.common.validators import assert_user_backend_root_dirs
from octop.api.deps import current_user, get_server
from octop.api.routers import experts as _upstream_experts
from octop.infra.agents.experts.catalog import build_create_spec_from_expert
from octop.infra.agents.workspace.dir import apply_explicit_workspace_dir
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.history.trajectory.settings import apply_enable_trajectory
from octop.infra.server import OctopServer
from octop.infra.utils.locale import resolve_user_locale

from zeron_xmc.aec_experts_catalog import (
    AEC_DOMAINS,
    AEC_EXPERT_CATALOG,
    AEC_EXPERTS_BY_SLUG,
    AEC_PERSPECTIVES,
    AEC_STAGES,
    AecExpertMeta,
    build_expert_soul_markdown,
)
from zeron_xmc.builtin_plugins import (
    resolve_agent_workspace,
    sync_bundled_plugin_skills_to_workspace,
)
from zeron_xmc.builtin_provisioning import register_builtin_expert_catalog
from zeron_xmc.config import ZeronXmcConfig
from zeron_xmc.qxb_connector import sync_user_qxb_workspace_files


def _hub_item_from_aec_meta(
    meta: AecExpertMeta,
    *,
    include_content: bool = False,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": meta.slug,
        "slug": meta.slug,
        "label": {"zh": meta.label_zh, "en": meta.label_en},
        "description": {"zh": meta.description_zh, "en": meta.description_en},
        "scene": meta.domain,
        "sub_scene": ",".join(meta.stages),
        "icon_url": None,
        "icon_name": meta.icon_name,
        "color": meta.color,
        "skill_slugs": list(meta.skill_slugs),
        "skill_count": len(meta.skill_slugs),
        "source": "zeron-aec-hub",
        "featured": meta.featured,
        "task_examples": {
            "zh": list(meta.task_examples_zh),
            "en": list(meta.task_examples_en),
        },
        "welcome_message": {
            "zh": meta.welcome_zh,
            "en": meta.welcome_en,
        },
        "quick_prompts": list(meta.quick_prompts),
        "aec_metadata": {
            "domain": meta.domain,
            "stages": list(meta.stages),
            "perspectives": list(meta.perspectives),
            "ontology_classes": list(meta.ontology_classes),
            "shacl_shapes": list(meta.shacl_shapes),
            "required_connectors": list(meta.required_connectors),
            "certified_standard": meta.certified_standard,
        },
    }
    if include_content:
        children_yaml = "\n".join(f"  - {sk}" for sk in meta.skill_slugs)
        children_block = f"children:\n{children_yaml}\n" if children_yaml else ""
        frontmatter = (
            "---\n"
            f"display_name: {meta.label_zh}\n"
            "version: 1.0.0\n"
            f"package_type: {meta.certified_standard}\n"
            f"{children_block}"
            "---\n\n"
        )
        soul_zh = frontmatter + build_expert_soul_markdown(meta)
        item["content"] = {"zh": soul_zh, "en": soul_zh}
    return item


def _matches_aec_filters(
    meta: AecExpertMeta,
    *,
    q: str,
    scene: str,
    stage: str,
    perspective: str,
) -> bool:
    clean_scene = scene.strip().lower()
    if clean_scene and meta.domain.lower() != clean_scene:
        return False

    clean_stage = stage.strip().lower()
    if clean_stage and clean_stage not in {s.lower() for s in meta.stages}:
        return False

    clean_persp = perspective.strip().lower()
    if clean_persp and clean_persp not in {p.lower() for p in meta.perspectives}:
        return False

    needle = q.strip().lower()
    if not needle:
        return True

    haystack = " ".join(
        [
            meta.slug,
            meta.label_zh,
            meta.label_en,
            meta.description_zh,
            meta.description_en,
            meta.certified_standard,
            *meta.ontology_classes,
            *meta.shacl_shapes,
            *meta.skill_slugs,
            *meta.task_examples_zh,
            *meta.task_examples_en,
        ]
    ).lower()
    return needle in haystack


def build_aec_experts_override_router(*, config: ZeronXmcConfig) -> APIRouter:
    """Build router overriding `/api/experts` and `/api/experts/hub*`."""
    router = APIRouter(tags=["experts"])

    @router.get("/experts", summary="List built-in AEC construction site expert templates")
    async def list_aec_experts(
        _: Annotated[Any, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> list[dict[str, Any]]:
        register_builtin_expert_catalog(server, bundled_dir_override=config.bundled_experts_dir)
        catalog = server.expert_catalog
        if catalog is None:
            return []
        out: list[dict[str, Any]] = []
        for meta in AEC_EXPERT_CATALOG:
            expert = catalog.get(meta.slug)
            if expert is None:
                continue
            row = _upstream_experts._summary_dict(expert.summary)
            row["aec_metadata"] = {
                "domain": meta.domain,
                "stages": list(meta.stages),
                "perspectives": list(meta.perspectives),
                "ontology_classes": list(meta.ontology_classes),
                "shacl_shapes": list(meta.shacl_shapes),
                "required_connectors": list(meta.required_connectors),
                "certified_standard": meta.certified_standard,
            }
            out.append(row)
        return out

    @router.get(
        "/experts/hub",
        summary="List built-in AEC construction site expert market cards (3D filterable, offline)",
    )
    async def list_aec_expert_hub(
        _: Annotated[Any, Depends(current_user)],
        q: str = Query(default="", max_length=200),
        scene: str = Query(default="", max_length=64),
        stage: str = Query(default="", max_length=64),
        perspective: str = Query(default="", max_length=64),
    ) -> dict[str, Any]:
        matched = [
            _hub_item_from_aec_meta(meta, include_content=False)
            for meta in AEC_EXPERT_CATALOG
            if _matches_aec_filters(
                meta,
                q=q,
                scene=scene,
                stage=stage,
                perspective=perspective,
            )
        ]
        return {
            "items": matched,
            "scenes": [d["id"] for d in AEC_DOMAINS],
            "taxonomy": {
                "domains": list(AEC_DOMAINS),
                "stages": list(AEC_STAGES),
                "perspectives": list(AEC_PERSPECTIVES),
            },
        }

    @router.get(
        "/experts/hub/{slug}",
        summary="Get built-in AEC construction site expert market detail",
    )
    async def get_aec_expert_hub_item(
        slug: str,
        _: Annotated[Any, Depends(current_user)],
    ) -> dict[str, Any]:
        meta = AEC_EXPERTS_BY_SLUG.get(slug.strip())
        if meta is None:
            raise OctopError(ErrorCode.NOT_FOUND, f"AEC expert {slug!r} not found")
        return _hub_item_from_aec_meta(meta, include_content=True)

    @router.post(
        "/experts/hub/{slug}/install",
        status_code=201,
        summary="Create an agent from a built-in AEC construction site expert card (offline)",
    )
    async def install_aec_expert_hub_item(
        slug: str,
        body: _upstream_experts.FromExpertBody,
        user: Annotated[Any, Depends(current_user)],
        server: Annotated[OctopServer, Depends(get_server)],
    ) -> dict[str, Any]:
        clean_slug = slug.strip()
        meta = AEC_EXPERTS_BY_SLUG.get(clean_slug)
        if meta is None:
            raise OctopError(ErrorCode.NOT_FOUND, f"AEC expert {clean_slug!r} not found")

        register_builtin_expert_catalog(server, bundled_dir_override=config.bundled_experts_dir)
        catalog = server.expert_catalog
        expert = None if catalog is None else catalog.get(clean_slug)
        if expert is None:
            raise OctopError(ErrorCode.NOT_FOUND, f"AEC expert template {clean_slug!r} not found")

        assert server.app_runtime is not None
        assert server.services is not None
        assert_user_backend_root_dirs(
            user,
            body.backend,
            policy_repo=server.services.user_policy_repo,
        )
        package_ids = (
            server.app_runtime.agent_registry.validate_skill_package_ids(body.skill_package_ids)
            if body.skill_package_ids is not None
            else None
        )
        if package_ids:
            server.app_runtime.agent_registry.assert_backend_supports_skill_packages(body.backend)
        kb_ids, servers = _upstream_experts._validated_session_defaults(
            server.app_runtime.agent_registry,
            user.id,
            knowledge_base_ids=body.knowledge_base_ids,
            mcp_servers=body.mcp_servers,
        )

        config_extra: dict[str, Any] = {}
        if body.providers:
            config_extra["providers"] = list(body.providers)
        if body.backend:
            config_extra["backend"] = body.backend
        apply_explicit_workspace_dir(config_extra, body.workspace_dir)
        apply_enable_trajectory(config_extra, body.enable_trajectory)
        if body.conversation_mode:
            config_extra["conversation_mode"] = body.conversation_mode

        locale = resolve_user_locale(
            user_repo=server.services.user_repo,
            user_id=user.id,
        )
        effective_welcome = (body.welcome_message or "").strip() or (
            meta.welcome_zh if locale == "zh" else meta.welcome_en
        )
        spec = build_create_spec_from_expert(
            expert_id=clean_slug,
            expert=expert,
            user_id=user.id,
            name=body.name,
            description=body.description,
            locale=locale,
            default_model=body.default_model,
            config_extra=config_extra or None,
            runtime_config=persisted_agent_settings(body, exclude_unset=True),
            agent_id=body.agent_id,
            color=body.color or meta.color,
            welcome_message=effective_welcome,
            skill_package_ids=package_ids,
            knowledge_base_ids=kb_ids,
            mcp_servers=servers,
        )

        patch, copies, report = _upstream_experts._composer_apply(body, user=user, server=server)
        if body.visibility is not None:
            from octop.infra.users.groups import GroupAccess  # noqa: PLC0415

            GroupAccess(server.services.repos).validate_visibility(body.visibility, body.group_ids)

        row = await server.app_runtime.agent_registry.create(
            spec,
            defer_bootstrap=True,
            workspace_initializer=_upstream_experts._composer_initializer(
                patch,
                copies,
                report,
                quick_prompts=_upstream_experts._quick_prompts_from_body(body),
            ),
        )
        if body.visibility is not None:
            row = await apply_agent_audience(
                server,
                row.agent_id,
                visibility=body.visibility,
                group_ids=body.group_ids,
                shared=None,
            )

        # Sync bundled ToolPlane skills & caller's isolated qxb credentials into the new workspace.
        if server.plugin_manager is not None:
            ws = resolve_agent_workspace(server.app_runtime.agent_registry, row)
            if ws is not None:
                await asyncio.to_thread(
                    sync_bundled_plugin_skills_to_workspace,
                    ws,
                    global_enabled=server.plugin_manager.global_enabled_map(),
                    agent_plugins=server.app_runtime.agent_registry.get_config(row.agent_id).get(
                        "plugins"
                    ),
                )
        await asyncio.to_thread(sync_user_qxb_workspace_files, server, int(user.id))

        return {
            "id": row.id,
            "agent_id": row.agent_id,
            "user_id": row.user_id,
            "name": row.name,
            "description": row.description,
            "default_model": row.default_model,
            "state": row.last_state or "unknown",
            "expert_id": clean_slug,
            "icon_name": row.icon_name or meta.icon_name,
            "icon_url": row.icon_url,
            "color": row.color or meta.color,
            "market": {
                "source": "zeron-aec-hub",
                "kind": "aec-ontology-expert",
                "slug": clean_slug,
                "welcome_enrichment": "succeeded",
            },
            "bootstrap_pending": not server.app_runtime.agent_registry.is_bootstrapped(
                row.agent_id
            ),
            **report.as_api_fields(),
        }

    return router
