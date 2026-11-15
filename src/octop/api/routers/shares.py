"""Conversation share REST APIs."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from octop.api.deps import (
    current_user,
    extract_raw_token,
    get_server,
    resolve_user_from_token,
)
from octop.infra.db.repos._base import now_ts
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.sharing.repo import ConversationShareRow
from octop.infra.sharing.snapshot import build_share_document

router = APIRouter()

# A long thread is mostly tool/assistant rows, not user turns. In a real
# 552-row session the split is 38 human / 241 ai / 273 tool, so a 100-row cap
# only reached the most recent ~7 user turns. The real capacity bound lives in
# snapshot.py (byte budget); this is only a generous abuse guard.
_MAX_SELECTED = 5000
_LIST_LIMIT = 50
_USERS_LIMIT = 20
_PREVIEW_LIMIT = 120
_AI_ROLES = ("ai", "assistant")
_TAG_RE = re.compile(r"<[^>]+>")


class CreateShareBody(BaseModel):
    thread_id: str
    agent_id: str
    anchor_message_id: str = ""
    anchor_seq: int | None = None
    selected_seqs: list[int] = Field(default_factory=list)
    title: str | None = None
    is_public: bool = False
    allowed_user_ids: list[int] = Field(default_factory=list)
    include_process: bool = False


class PatchShareBody(BaseModel):
    is_public: bool | None = None
    allowed_user_ids: list[int] | None = None


def _bad_selection(reason: str) -> OctopError:
    return OctopError(ErrorCode.FORBIDDEN, reason, status=400, details={"reason": reason})


def _int_list(raw: str) -> list[int]:
    try:
        return [int(item) for item in json.loads(raw)]
    except Exception:
        return []


def _require_thread_owner(server: Any, thread_id: str, user: Any) -> Any:
    """Ownership gate mirroring chat history._require_thread."""
    row = server.app_runtime.gateway.thread_registry.get_thread(thread_id)
    if row is None:
        raise OctopError(ErrorCode.NOT_FOUND, "thread not found")
    if int(row.user_id) != int(user.id):
        raise OctopError(ErrorCode.FORBIDDEN, "thread not owned by user")
    return row


def _load_rows(server: Any, thread_id: str) -> list[Any]:
    repo = server.services.thread_message_repo
    return repo.range_rows(thread_id, -1, repo.head(thread_id))


def _anchor_row(rows: list[Any], message_id: str, anchor_seq: int | None = None) -> Any | None:
    if anchor_seq is not None and anchor_seq > 0:
        for row in rows:
            if int(row.seq) == int(anchor_seq):
                return row
    if message_id:
        for row in rows:
            if str(row.message_id or "") == message_id:
                return row
    return None


def _wire_data(row: Any) -> dict[str, Any]:
    try:
        wire = json.loads(row.message_json)
    except Exception:
        return {}
    if not isinstance(wire, dict):
        return {}
    data = wire.get("data")
    return data if isinstance(data, dict) else wire


def _preview(row: Any, data: dict[str, Any]) -> str:
    content = data.get("content")
    parts: list[str] = []
    if isinstance(content, str):
        parts.append(content)
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text") or block.get("thinking") or ""
                if isinstance(text, str):
                    parts.append(text)
    text = " ".join(parts)
    text = _TAG_RE.sub(" ", text)
    text = " ".join(text.split())
    return text[:_PREVIEW_LIMIT]


def _has_tool_activity(row: Any, data: dict[str, Any]) -> bool:
    if str(row.role) == "tool":
        return True
    return bool(data.get("tool_calls"))


def _avatar_url(server: Any, user_id: int) -> str | None:
    from octop.infra.users.profile_avatar import profile_avatar_url

    return profile_avatar_url(
        server.services.avatars("user"),
        str(user_id),
        f"/api/users/{user_id}/avatar",
    )


def _share_summary(row: ConversationShareRow, request: Request) -> dict[str, Any]:
    # Historical rows may still carry an allowlist while public; never
    # surface it as though the link were restricted.
    allowed_user_ids = [] if row.is_public else _int_list(row.allowed_user_ids_json)
    return {
        "share_id": row.share_id,
        "url": f"{request.base_url}share/{row.share_id}",
        "thread_id": row.thread_id,
        "agent_id": row.agent_id,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "anchor_message_id": row.anchor_message_id,
        "anchor_seq": row.anchor_seq,
        "selected_seqs": _int_list(row.selected_seqs_json),
        "title": row.title,
        "is_public": bool(row.is_public),
        "allowed_user_ids": allowed_user_ids,
        "revoked_at": row.revoked_at,
        "message_count": row.message_count,
        "process_event_count": row.process_event_count,
        "content_sha256": row.content_sha256,
    }


def _optional_user(request: Request, server: Any) -> Any | None:
    """Resolve an access token only when the caller supplied one."""
    raw = extract_raw_token(
        authorization=request.headers.get("authorization"),
        access_token=request.query_params.get("access_token")
        or request.query_params.get("token"),
    )
    if not raw:
        return None
    try:
        return resolve_user_from_token(server, raw)
    except Exception:
        return None


@router.get("/shares/candidates")
async def get_candidates(
    thread_id: str = Query(...),
    anchor_message_id: str = Query(""),
    anchor_seq: int | None = Query(None),
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _require_thread_owner(server, thread_id, user)
    rows = _load_rows(server, thread_id)
    anchor = _anchor_row(rows, anchor_message_id, anchor_seq)
    if anchor is None:
        raise OctopError(ErrorCode.NOT_FOUND, "anchor message not found")
    if str(anchor.role) not in _AI_ROLES:
        raise _bad_selection("anchor must be an ai message")
    anchor_seq = int(anchor.seq)
    candidates: list[dict[str, Any]] = []
    for row in rows:
        seq = int(row.seq)
        if seq > anchor_seq:
            continue
        data = _wire_data(row)
        candidates.append(
            {
                "seq": seq,
                "message_id": str(row.message_id or ""),
                "role": str(row.role),
                "preview": _preview(row, data),
                "timestamp": int(row.created_at),
                "has_process": _has_tool_activity(row, data),
            }
        )
    total_prefix = len(candidates)
    truncated = total_prefix > _MAX_SELECTED
    if truncated:
        candidates = candidates[-_MAX_SELECTED:]
    return {
        "anchor_seq": anchor_seq,
        "candidates": candidates,
        "max_selected": _MAX_SELECTED,
        "total_prefix": total_prefix,
        "truncated": truncated,
    }


@router.get("/shares/users")
async def search_users(
    q: str = Query(""),
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    needle = (q or "").strip().lower()
    out: list[dict[str, Any]] = []
    for row in server.user_manager.list_all(include_disabled=False):
        username = str(row.username or "")
        display_name = str(row.display_name or "")
        if needle and needle not in username.lower() and needle not in display_name.lower():
            continue
        out.append(
            {
                "id": int(row.id),
                "username": username,
                "display_name": row.display_name,
                "avatar_url": _avatar_url(server, int(row.id)),
            }
        )
        if len(out) >= _USERS_LIMIT:
            break
    return {"users": out}


@router.post("/shares")
async def create_share(
    body: CreateShareBody,
    request: Request,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> JSONResponse:
    thread_row = _require_thread_owner(server, body.thread_id, user)
    rows = _load_rows(server, body.thread_id)
    anchor = _anchor_row(rows, body.anchor_message_id, body.anchor_seq)
    if anchor is None:
        raise OctopError(ErrorCode.NOT_FOUND, "anchor message not found")
    if str(anchor.role) not in _AI_ROLES:
        raise _bad_selection("anchor must be an ai message")
    anchor_seq = int(anchor.seq)
    anchor_message_id = body.anchor_message_id or str(anchor.message_id or "")

    selected = list(dict.fromkeys(int(seq) for seq in body.selected_seqs))
    if not selected:
        raise _bad_selection("at least one message must be selected")
    if len(selected) > _MAX_SELECTED:
        raise _bad_selection(f"at most {_MAX_SELECTED} messages may be selected")
    for seq in selected:
        if seq < 0 or seq > anchor_seq:
            raise _bad_selection("selected seq outside prefix boundary")

    events = list(server.services.trajectory_event_repo.iter_for_export(body.thread_id))
    created_at = now_ts()
    agent_id = body.agent_id or str(thread_row.agent_id)
    agent_row = server.app_runtime.agent_registry.get_row(agent_id)
    agent_name = str(getattr(agent_row, "name", "") or "") if agent_row is not None else ""
    title = body.title if body.title is not None else str(thread_row.title or "")

    document = build_share_document(
        rows=rows,
        events=events,
        selected_seqs=selected,
        anchor_seq=anchor_seq,
        anchor_message_id=anchor_message_id,
        thread_id=body.thread_id,
        title=title,
        agent_id=agent_id,
        agent_name=agent_name,
        created_at=created_at,
        include_process=body.include_process,
    )
    document_json = json.dumps(document, ensure_ascii=False)
    content_sha256 = hashlib.sha256(document_json.encode("utf-8")).hexdigest()
    share_id = secrets.token_urlsafe(24)

    is_public = 1 if body.is_public else 0
    # A public snapshot is open to anyone holding the link, so an allowlist
    # would only be stale metadata. Never persist one for public shares.
    allowed_user_ids_json = (
        "[]" if is_public else json.dumps([int(uid) for uid in body.allowed_user_ids])
    )

    repo = server.services.conversation_share_repo
    repo.create(
        ConversationShareRow(
            share_id=share_id,
            thread_id=body.thread_id,
            agent_id=agent_id,
            created_by=int(user.id),
            created_at=created_at,
            anchor_message_id=anchor_message_id,
            anchor_seq=anchor_seq,
            selected_seqs_json=json.dumps(selected),
            title=title,
            is_public=is_public,
            allowed_user_ids_json=allowed_user_ids_json,
            revoked_at=None,
            document_json=document_json,
            content_sha256=content_sha256,
            message_count=int(document["stats"]["message_count"]),
            process_event_count=int(document["stats"]["process_event_count"]),
        )
    )
    created = repo.get(share_id)
    return JSONResponse(status_code=201, content=_share_summary(created, request))


@router.get("/shares")
async def list_shares(
    request: Request,
    thread_id: str = Query(...),
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _require_thread_owner(server, thread_id, user)
    rows = server.services.conversation_share_repo.list_for_thread(thread_id, _LIST_LIMIT)
    return {"shares": [_share_summary(row, request) for row in rows]}


@router.patch("/shares/{share_id}")
async def patch_share(
    share_id: str,
    body: PatchShareBody,
    request: Request,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    repo = server.services.conversation_share_repo
    row = repo.get(share_id)
    if row is None:
        raise OctopError(ErrorCode.NOT_FOUND, "share not found")
    if int(row.created_by) != int(user.id):
        raise OctopError(ErrorCode.FORBIDDEN, "share not owned by user")
    is_public = int(bool(body.is_public)) if body.is_public is not None else int(row.is_public)
    if is_public:
        # Turning a share public drops the allowlist, including any stale
        # list left behind by older clients.
        allowed = "[]"
    elif body.allowed_user_ids is not None:
        allowed = json.dumps([int(uid) for uid in body.allowed_user_ids])
    else:
        allowed = row.allowed_user_ids_json
    repo.set_visibility(share_id, is_public=is_public, allowed_user_ids_json=allowed)
    return _share_summary(repo.get(share_id), request)


@router.post("/shares/{share_id}/revoke")
async def revoke_share(
    share_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    repo = server.services.conversation_share_repo
    row = repo.get(share_id)
    if row is None:
        raise OctopError(ErrorCode.NOT_FOUND, "share not found")
    if int(row.created_by) != int(user.id):
        raise OctopError(ErrorCode.FORBIDDEN, "share not owned by user")
    repo.revoke(share_id, now_ts())
    return {"ok": True}


@router.get("/public/shares/{token}")
async def get_public_share(
    token: str,
    request: Request,
    server: Any = Depends(get_server),
) -> Response:
    row = server.services.conversation_share_repo.get(token)
    if row is None:
        raise OctopError(ErrorCode.NOT_FOUND, "share not found")
    if row.revoked_at is not None:
        raise OctopError(ErrorCode.NOT_FOUND, "share has been revoked", status=410)
    if not row.is_public:
        viewer = _optional_user(request, server)
        allowed = _int_list(row.allowed_user_ids_json)
        if viewer is None or (
            int(viewer.id) not in allowed and int(viewer.id) != int(row.created_by)
        ):
            raise OctopError(ErrorCode.NOT_FOUND, "share not found")
    return Response(
        content=row.document_json,
        media_type="application/json",
        headers={"Cache-Control": "no-store, private"},
    )
