"""Expert teams — create, list, update roster."""

from __future__ import annotations

import logging
from typing import Any, cast

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from octop.api.common.agent import assert_agent_owner
from octop.api.deps import current_user, get_server
from octop.infra.agents.manager import AgentCreateSpec
from octop.infra.agents.teams import (
    TEAM_KIND,
    TEAM_TEMPLATE_NAME,
    TEMPLATE_DIR,
    is_team_agent,
    team_icon_url,
)
from octop.infra.agents.teams.composer import (
    ComposeUnavailable,
    compose,
    compose_ai,
)
from octop.infra.agents.teams.templates import TEMPLATES
from octop.infra.errors import ErrorCode, OctopError

logger = logging.getLogger(__name__)

router = APIRouter()


class TeamCreateBody(BaseModel):
    name: str
    description: str | None = None
    default_model: str | None = None
    color: str | None = None
    icon_name: str | None = None
    icon_url: str | None = None
    welcome_message: str | None = None
    member_ids: list[str] = Field(default_factory=list)
    agent_id: str | None = Field(
        default=None,
        max_length=64,
        description="Optional custom agent id; auto-generated when omitted",
    )
    config: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Harness config. ``workspace_dir`` is kept only when ``backend`` is "
            "local_shell or filesystem rooted at the filesystem root."
        ),
    )


class TeamPatchBody(BaseModel):
    name: str | None = None
    description: str | None = None
    default_model: str | None = None
    color: str | None = None
    icon_name: str | None = None
    icon_url: str | None = None
    welcome_message: str | None = None
    member_ids: list[str] | None = None


def _teams(server: Any) -> Any:
    assert server.app_runtime is not None
    return server.app_runtime.agent_registry.teams


def _require_owned_team(server: Any, user: Any, team_id: str) -> Any:
    assert server.app_runtime is not None
    row = server.app_runtime.agent_registry.get_row(team_id)
    if row is None or not is_team_agent(row):
        raise OctopError(ErrorCode.TEAM_NOT_FOUND, f"team {team_id!r} not found")
    assert_agent_owner(row, user)
    return row


@router.get("/teams", summary="List my expert teams")
async def list_teams(
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], _teams(server).list_for_user(user.id))


@router.post("/teams", summary="Create an expert team")
async def create_team(
    body: TeamCreateBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    teams = _teams(server)
    member_ids = teams.validate_member_ids(user, body.member_ids)
    assert server.app_runtime is not None
    from octop.infra.agents.workspace.dir import apply_explicit_workspace_dir  # noqa: PLC0415

    config = dict(body.config)
    raw_workspace = config.pop("workspace_dir", None)
    apply_explicit_workspace_dir(
        config,
        raw_workspace if isinstance(raw_workspace, str) else None,
    )
    spec = AgentCreateSpec(
        name=body.name.strip(),
        agent_id=(body.agent_id or "").strip() or None,
        user_id=user.id,
        description=body.description,
        default_model=body.default_model,
        color=body.color,
        icon_name=body.icon_name or "users",
        icon_url=team_icon_url(body.icon_url),
        welcome_message=body.welcome_message,
        template_name=TEAM_TEMPLATE_NAME,
        kind=TEAM_KIND,
        config=config,
        member_ids=member_ids,
        mcp_servers=[],
    )
    row = await server.app_runtime.agent_registry.create(spec)
    return cast(
        dict[str, Any],
        teams.team_payload(server.app_runtime.agent_registry.get_row(row.agent_id) or row),
    )


@router.get("/teams/template", summary="Preview default team workspace files")
async def team_template_files(
    _user: Any = Depends(current_user),
) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    if TEMPLATE_DIR.is_dir():
        for path in sorted(TEMPLATE_DIR.iterdir()):
            if path.is_file() and path.suffix.lower() == ".md" and not path.name.startswith("."):
                files.append(
                    {
                        "name": path.name,
                        "content": path.read_text(encoding="utf-8"),
                    }
                )
    return files


def _chat_model(server: Any, agent_id: str) -> Any:
    """Resolve the lead's configured model through the shared factory."""
    registry = server.app_runtime.agent_registry
    row = registry.get_row(agent_id)
    ref = (getattr(row, "default_model", "") or "").strip()
    if not ref:
        return None
    harness = getattr(registry, "_harness_manager", None) or getattr(
        registry, "harness_manager", None
    )
    shared = getattr(harness, "shared_factory", None)
    getter = getattr(shared, "get", None)
    if callable(getter):
        return getter(ref)
    agent = registry.get_agent(agent_id)
    factory = getattr(agent, "model_factory", None)
    getter = getattr(factory, "get", None)
    return getter(ref) if callable(getter) else None


class ComposeBody(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    agent_id: str | None = Field(
        default=None,
        description="Lead whose model composes the team; omit to use the keyword table.",
    )


@router.post("/teams/compose", summary="Suggest a team from one sentence")
async def compose_team(
    body: ComposeBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    """A draft, not a team. Nothing is created until the caller confirms."""
    catalog = server.expert_catalog
    if catalog is None:
        raise OctopError(ErrorCode.INTERNAL_ERROR, "expert catalog unavailable")
    if body.agent_id:
        try:
            llm = _chat_model(server, body.agent_id)
            if llm is None:
                raise ComposeUnavailable("lead has no default model")
            return await compose_ai(body.text, catalog, llm)
        except ComposeUnavailable:
            logger.info("ai compose unavailable, using the keyword table")
        except Exception:
            logger.warning("ai compose failed, using the keyword table", exc_info=True)
    return compose(body.text, catalog)


@router.get("/teams/templates", summary="List ready-made team templates")
async def list_team_templates(
    user: Any = Depends(current_user),
) -> dict[str, Any]:
    """Template cards for the zero-decision path. Summoning one calls the
    ordinary team create endpoint; no new entity type is introduced."""
    return {"templates": [template.to_api() for template in TEMPLATES]}


@router.get("/teams/{team_id}", summary="Get an expert team")
async def get_team(
    team_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    row = _require_owned_team(server, user, team_id)
    return cast(dict[str, Any], _teams(server).team_payload(row))


@router.patch("/teams/{team_id}", summary="Update an expert team")
async def patch_team(
    team_id: str,
    body: TeamPatchBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _require_owned_team(server, user, team_id)
    teams = _teams(server)
    assert server.app_runtime is not None
    roster_changed = False
    if body.member_ids is not None:
        next_ids = teams.validate_member_ids(user, body.member_ids)
        teams.assert_roster_writable(team_id, next_ids)
        teams.replace_members(team_id, next_ids)
        roster_changed = True
    updates: dict[str, Any] = {}
    if body.name is not None:
        updates["name"] = body.name.strip()
    if body.description is not None:
        updates["description"] = body.description
    if body.default_model is not None:
        updates["default_model"] = body.default_model
    if body.color is not None:
        updates["color"] = body.color
    if body.icon_name is not None:
        updates["icon_name"] = body.icon_name
    if "icon_url" in body.model_fields_set:
        updates["icon_url"] = team_icon_url(body.icon_url)
    if body.welcome_message is not None:
        updates["welcome_message"] = body.welcome_message
    if updates:
        await server.app_runtime.agent_registry.update(team_id, **updates)
    if roster_changed:
        await server.app_runtime.agent_registry.reload(team_id)
    row = server.app_runtime.agent_registry.get_row(team_id)
    if row is None:
        raise OctopError(ErrorCode.TEAM_NOT_FOUND, f"team {team_id!r} not found")
    return cast(dict[str, Any], teams.team_payload(row))


@router.delete("/teams/{team_id}", status_code=204, summary="Delete an expert team")
async def delete_team(
    team_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> None:
    _require_owned_team(server, user, team_id)
    assert server.app_runtime is not None
    await server.app_runtime.agent_registry.delete(team_id)
