"""Expert teams — create, list, update roster."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, AsyncIterator, cast

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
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
from octop.infra.db.repos.user_team_template import (
    DraftInvalid,
    UserTeamTemplateRepo,
)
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


def _host_model(server: Any) -> Any:
    """The instance's default model, used when the lead has none of its own."""
    registry = getattr(server.app_runtime, "agent_registry", None)
    factory = getattr(registry, "host_models", None)
    getter = getattr(factory, "get", None)
    if not callable(getter):
        return None
    try:
        return getter("auto")
    except Exception:
        logger.warning("smart compose: no default model", exc_info=True)
        return None


class ComposeBody(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    agent_id: str | None = Field(
        default=None,
        description="Lead whose model composes the team; omit to use the keyword table.",
    )
    # "intent": the keyword table, milliseconds. "smart": search the whole
    # library and let the model choose — slower, and the user asks for it.
    mode: str = Field(default="intent", pattern="^(intent|smart)$")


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
    if body.mode == "smart":
        return await _compose_smart(body, server)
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


async def _compose_smart(body: ComposeBody, server: Any) -> dict[str, Any]:
    """The smart path: search the whole library, then let the model choose.

    It needs a model. The lead's own model is the right one, but the lead
    often has none — most experts do not pick a default — and then the
    instance's default model does the job. Only when the instance has no
    usable model at all does the caller get the keyword draft instead of an
    error: the user asked for a team, and a slower team still beats no team.
    """
    from octop.infra.agents.teams.smart_composer import compose_from_library

    llm = None
    if body.agent_id:
        try:
            llm = _chat_model(server, body.agent_id)
        except Exception:
            logger.warning("smart compose: no model for lead", exc_info=True)
    if llm is None:
        llm = _host_model(server)
    if llm is None:
        logger.info("smart compose unavailable, using the keyword table")
        return compose(body.text, server.expert_catalog)
    try:
        return await compose_from_library(body.text, server.services.db, llm)
    except Exception:
        logger.warning("smart compose failed, using the keyword table", exc_info=True)
        return compose(body.text, server.expert_catalog)


_COMPOSE_CACHE_TTL_S = 600.0
_COMPOSE_CACHE_MAX = 64
_compose_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


def _cache_key(agent_id: str, text: str) -> tuple[str, str]:
    return (agent_id, " ".join((text or "").split()).lower())


def _cache_get(agent_id: str, text: str) -> dict[str, Any] | None:
    entry = _compose_cache.get(_cache_key(agent_id, text))
    if entry is None:
        return None
    stamp, draft = entry
    if time.time() - stamp > _COMPOSE_CACHE_TTL_S:
        _compose_cache.pop(_cache_key(agent_id, text), None)
        return None
    return draft


def _cache_put(agent_id: str, text: str, draft: dict[str, Any]) -> None:
    if len(_compose_cache) >= _COMPOSE_CACHE_MAX:
        oldest = min(_compose_cache, key=lambda key: _compose_cache[key][0])
        _compose_cache.pop(oldest, None)
    _compose_cache[_cache_key(agent_id, text)] = (time.time(), draft)


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _compose_frames(body: ComposeBody, server: Any) -> AsyncIterator[str]:
    """Rules first, model second.

    The keyword draft arrives in milliseconds, so the card is usable while the
    lead's model is still thinking. When the refined draft lands it replaces
    the placeholder — the caller only swaps if the user has not edited it.

    The smart mode is different: it searches the library and waits for the
    model, so there is nothing useful to show first. It sends a "searching"
    frame so the caller can say what is happening instead of looking stuck.
    """
    catalog = server.expert_catalog
    if catalog is None:
        yield _sse("error", {"message": "expert catalog unavailable"})
        return
    if body.mode == "smart":
        yield _sse("searching", {"mode": "smart"})
        draft = await _compose_smart(body, server)
        yield _sse("draft", draft)
        yield _sse("done", {"refined": True})
        return
    draft = compose(body.text, catalog)
    yield _sse("draft", draft)
    if not body.agent_id:
        yield _sse("done", {})
        return
    cached = _cache_get(body.agent_id, body.text)
    if cached is not None:
        yield _sse("refined", cached)
        yield _sse("done", {})
        return
    try:
        llm = _chat_model(server, body.agent_id)
        if llm is None:
            raise ComposeUnavailable("lead has no default model")
        refined = await compose_ai(body.text, catalog, llm)
    except ComposeUnavailable:
        yield _sse("done", {"refined": False, "reason": "model unavailable"})
        return
    except Exception:
        logger.warning("ai compose failed during stream", exc_info=True)
        yield _sse("done", {"refined": False, "reason": "model failed"})
        return
    _cache_put(body.agent_id, body.text, refined)
    yield _sse("refined", refined)
    yield _sse("done", {"refined": True})


@router.post("/teams/compose/stream", summary="Suggest a team, rules first then model")
async def compose_team_stream(
    body: ComposeBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> StreamingResponse:
    return StreamingResponse(
        _compose_frames(body, server),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/teams/templates", summary="List ready-made team templates")
async def list_team_templates(
    user: Any = Depends(current_user),
) -> dict[str, Any]:
    """Template cards for the zero-decision path. Summoning one calls the
    ordinary team create endpoint; no new entity type is introduced."""
    return {"templates": [template.to_api() for template in TEMPLATES]}


class DraftRoleBody(BaseModel):
    slug: str = Field(min_length=1, max_length=64)
    label: str = Field(default="", max_length=40)
    duty: str = Field(default="", max_length=80)
    handoff: str = Field(default="", max_length=80)
    why: str = Field(default="", max_length=120)
    handoff_to: str = Field(default="", max_length=64)


class SaveDraftBody(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    reason: str = Field(default="", max_length=160)
    roles: list[DraftRoleBody] = Field(min_length=2, max_length=6)


def _draft_repo(server: Any) -> UserTeamTemplateRepo:
    return UserTeamTemplateRepo(server.services.db)


@router.get("/teams/my-templates", summary="List my saved team drafts")
async def list_my_team_templates(
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    return {"templates": [draft.to_api() for draft in _draft_repo(server).list_for_user(user.id)]}


@router.post("/teams/my-templates", status_code=201, summary="Save a team draft")
async def save_my_team_template(
    body: SaveDraftBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    """Saving the same name twice replaces the earlier draft.

    Roles are validated against the catalog first: a saved template pointing at
    an id that does not exist would only fail later, at summon time, when the
    user has already forgotten which draft it came from.
    """
    catalog = server.expert_catalog
    if catalog is None:
        raise OctopError(ErrorCode.INTERNAL_ERROR, "expert catalog unavailable")
    known = {summary.id for summary in catalog.list_summaries()}
    unknown = [role.slug for role in body.roles if role.slug not in known]
    if unknown:
        raise OctopError(
            ErrorCode.TEAM_DRAFT_INVALID,
            f"unknown expert ids: {', '.join(sorted(set(unknown)))}",
        )
    try:
        saved = _draft_repo(server).save(
            user.id,
            name=body.name,
            reason=body.reason,
            roles=[role.model_dump() for role in body.roles],
        )
    except DraftInvalid as exc:
        raise OctopError(ErrorCode.TEAM_DRAFT_INVALID, str(exc)) from exc
    return saved.to_api()


@router.delete("/teams/my-templates/{template_id}", status_code=204, summary="Delete a saved draft")
async def delete_my_team_template(
    template_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> None:
    if not _draft_repo(server).delete(user.id, template_id):
        raise OctopError(ErrorCode.NOT_FOUND, f"team draft {template_id!r} not found")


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
