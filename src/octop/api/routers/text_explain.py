"""Explain a selection with the user's own model.

The dashboard opens this when the reader picks "Explain" over a selection.
It is separate from ``/text/assist`` because the model comes from the user's
own preference — the model they picked for explaining — and not from the
caller's request.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from octop.api.deps import current_user, get_server
from octop.api.routers.connectors import _connector_service
from octop.infra.connectors.gateway.protocol import handle_mcp_request
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.text_assist import require_host_models, run_text_assist
from octop.infra.users.preferences import (
    get_explain_connector_from_json,
    get_explain_model_from_json,
    get_explain_reasoning_from_json,
)
from octop.infra.utils.locale import resolve_request_locale

router = APIRouter()

EXPLAIN_KIND = "text.explain"

# The connector route asks the connector for a tool of this name.
CONNECTOR_TOOL = "explain_text"


class ExplainBody(BaseModel):
    text: str = Field(description="The selected text to explain.")
    model: str | None = Field(
        default=None,
        description="Model ref override. Omit to use the user's explain model.",
    )


class ExplainResponse(BaseModel):
    text: str
    model: str | None = Field(
        default=None,
        description="The model that answered, when one is known.",
    )
    source: str = Field(
        default="model",
        description="Which explain source answered: `model` or `connector`.",
    )


@router.post("/text/explain", summary="Explain selected text", response_model=ExplainResponse)
async def explain_text(
    body: ExplainBody,
    request: Request,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> ExplainResponse:
    """Explain a selection with the source this user picked for explaining.

    The source comes from the user's preference, and the two sources are
    exclusive: a model from the pool, or a connector. A connector answers
    with its own account, so the reader's choice — not the server's — decides
    who is charged.
    """
    draft = (body.text or "").strip()
    if not draft:
        raise OctopError(ErrorCode.SLASH_BAD_ARGS, "text is required")

    row = server.services.user_repo.get(user.id)
    raw = row.preferences_json if row else None
    saved_model = get_explain_model_from_json(raw)
    saved_connector = get_explain_connector_from_json(raw)
    explain_reasoning = get_explain_reasoning_from_json(raw)

    # A model in the request overrides the saved choice for this call only.
    model = (body.model or "").strip() or saved_model
    connector = None if model else saved_connector

    if model:
        registry = server.app_runtime.agent_registry
        if not registry.providers.is_model_ref_usable(model):
            raise OctopError(
                ErrorCode.SLASH_BAD_ARGS,
                "explain_model must reference an enabled model",
            )
        if not registry.model_ref_allowed_for_user(user.id, model):
            raise OctopError(
                ErrorCode.RESOURCE_NOT_ALLOWED,
                "resource is not visible to this user",
            )
        answer = await run_text_assist(
            models=require_host_models(server),
            kind=EXPLAIN_KIND,
            text=draft,
            locale=resolve_request_locale(request),
            default_model=model,
            reasoning_capability=registry.providers.get_model_reasoning_capability(model),
            reasoning_mode="disabled" if explain_reasoning == "off" else "enabled",
            reasoning_effort=None if explain_reasoning == "off" else "low",
        )
        return ExplainResponse(text=answer, model=model, source="model")

    if connector:
        answer = await _explain_with_connector(server, user, connector, draft)
        return ExplainResponse(text=answer, model=None, source="connector")

    # Nothing picked: let the harness route, the way an ordinary turn does.
    answer = await run_text_assist(
        models=require_host_models(server),
        kind=EXPLAIN_KIND,
        text=draft,
        locale=resolve_request_locale(request),
        default_model=None,
    )
    return ExplainResponse(text=answer, model=None, source="model")


async def _explain_with_connector(
    server: Any,
    user: Any,
    kind: str,
    text: str,
) -> str:
    """Answer with the user's own connector instance."""
    repo = server.services.repos.connector_repo
    inst = repo.get_by_user_kind(user.id, kind)
    if inst is None:
        raise OctopError(
            ErrorCode.CONNECTOR_NOT_FOUND,
            f"no {kind} instance for this user",
        )
    if inst.status != "active":
        raise OctopError(
            ErrorCode.CONNECTOR_DISABLED,
            f"the {kind} connector is not enabled",
        )

    svc = _connector_service(server)
    creds = await svc.ensure_fresh_credentials(inst.instance_id, inst.kind)
    if not creds:
        raise OctopError(ErrorCode.CONNECTOR_INVALID_CREDENTIALS, "missing credentials")

    response = handle_mcp_request(
        kind=inst.kind,
        creds=creds,
        body={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": CONNECTOR_TOOL, "arguments": {"text": text}},
        },
    )
    result = response.get("result") if isinstance(response, dict) else None
    if not isinstance(result, dict):
        raise OctopError(ErrorCode.INTERNAL_ERROR, "connector call failed")
    if result.get("isError"):
        message = "connector call failed"
        content = result.get("content")
        if isinstance(content, list) and content:
            first = content[0]
            if isinstance(first, dict) and first.get("text"):
                message = str(first["text"])
        raise OctopError(ErrorCode.INTERNAL_ERROR, message)
    content = result.get("content") or []
    if content and isinstance(content[0], dict):
        return str(content[0].get("text") or "")
    return ""
