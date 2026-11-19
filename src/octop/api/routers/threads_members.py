"""Conversation roster: which experts stand in this thread.

GET    /api/threads/{thread_id}/members
POST   /api/threads/{thread_id}/members            summon one expert (idempotent)
PATCH  /api/threads/{thread_id}/members/{agent_id} pin / unpin
DELETE /api/threads/{thread_id}/members/{agent_id} stand down (soft remove)

The roster is a control-plane table only. It never owns turn state: a turn is
still produced by the existing gateway path, and an empty roster behaves
exactly like the build without this feature.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from octop.api.deps import current_user, get_server
from octop.infra.db.repos.thread_members import RosterFull, ThreadMemberRepo
from octop.infra.db.repos.thread_room_plan import RoomPlanRepo
from octop.infra.db.repos.thread_room_state import MODE_DISPATCH, MODES, RoomStateRepo
from octop.infra.errors import ErrorCode, OctopError

router = APIRouter()

ROSTER_MAX = 10


class SummonBody(BaseModel):
    agent_id: str = Field(min_length=1)
    source: str = "user"
    role: str = "member"


class PinBody(BaseModel):
    pinned: bool


class BatchBody(BaseModel):
    agent_ids: list[str] = Field(min_length=1, max_length=ROSTER_MAX)
    # The team template's dispatch order and handoffs, stored with the room so
    # the agent works the team the way the template means it. Ids, not names:
    # a member can be renamed after the summon.
    plan: dict[str, Any] | None = None
    template_id: str = ""
    # The member who chairs the room. Empty means the first in the order.
    leader_agent_id: str = ""


class RoomStateBody(BaseModel):
    mode: str | None = None
    ack_team: bool = False


def _db(server: Any) -> Any:
    return server.services.db


def _repo(server: Any) -> ThreadMemberRepo:
    return ThreadMemberRepo(_db(server))


def _thread_row(server: Any, thread_id: str, user: Any) -> Any:
    row = server.services.repos.thread_repo.get(thread_id)
    if row is None:
        raise OctopError(ErrorCode.NOT_FOUND, "thread not found")
    if getattr(user, "role", "") != "admin" and int(row.user_id) != int(user.id):
        raise OctopError(ErrorCode.FORBIDDEN, "thread belongs to another user")
    return row


def _assert_agent_usable(server: Any, agent_id: str, user: Any) -> Any:
    row = server.services.repos.agent_repo.get(agent_id)
    if row is None or not getattr(row, "enabled", True):
        raise OctopError(ErrorCode.AGENT_NOT_FOUND, "agent not found")
    if getattr(user, "role", "") == "admin":
        return row
    if int(getattr(row, "user_id", 0)) == int(user.id):
        return row
    if getattr(row, "is_shared", False):
        return row
    raise OctopError(ErrorCode.FORBIDDEN, "agent is not shared with this user")


@router.get("/threads/{thread_id}/members", summary="List the conversation roster")
async def list_members(
    thread_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _thread_row(server, thread_id, user)
    members = _repo(server).list_for_thread(thread_id)
    return {
        "thread_id": thread_id,
        "max": ROSTER_MAX,
        "members": [m.to_api() for m in members],
    }


@router.post("/threads/{thread_id}/members", summary="Summon an expert into the thread")
async def summon_member(
    thread_id: str,
    body: SummonBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _thread_row(server, thread_id, user)
    _assert_agent_usable(server, body.agent_id, user)
    try:
        member, already = _repo(server).summon(
            thread_id,
            body.agent_id,
            source=body.source,
            role=body.role,
            added_by=int(user.id),
            max_active=ROSTER_MAX,
        )
    except RosterFull as exc:
        raise OctopError(
            ErrorCode.THREAD_ROSTER_FULL,
            f"a thread holds at most {exc.limit} experts",
        ) from exc
    return {"member": member.to_api(), "already": already}


@router.get("/threads/{thread_id}/room-state", summary="Room mode for a thread")
async def get_room_state(
    thread_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _thread_row(server, thread_id, user)
    return RoomStateRepo(_db(server)).get(thread_id).to_api()


@router.put("/threads/{thread_id}/room-state", summary="Switch room mode")
async def put_room_state(
    thread_id: str,
    body: RoomStateBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    """A room answers with one host verdict; ``dispatch`` is the only mode."""
    _thread_row(server, thread_id, user)
    repo = RoomStateRepo(_db(server))
    state = repo.get(thread_id)
    if body.mode is not None:
        # ``discussion`` is stored in the table but nothing drives it: the host
        # decides who speaks. Accepting it would save a setting with no effect.
        if body.mode != MODE_DISPATCH:
            raise OctopError(ErrorCode.MODE_UNKNOWN, body.mode)
        state = repo.set_mode(thread_id, body.mode)
    if body.ack_team:
        state = repo.ack_team(thread_id)
    return state.to_api()


@router.post(
    "/threads/{thread_id}/members:batch",
    summary="Summon several experts at once",
)
async def summon_batch(
    thread_id: str,
    body: BatchBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    """Per-id outcome, so one bad expert does not sink the rest."""
    _thread_row(server, thread_id, user)
    repo = _repo(server)
    added: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for agent_id in body.agent_ids:
        try:
            _assert_agent_usable(server, agent_id, user)
            member, already = repo.summon(
                thread_id,
                agent_id,
                source="user",
                added_by=int(user.id),
                max_active=ROSTER_MAX,
            )
        except RosterFull:
            failed.append({"id": agent_id, "code": ErrorCode.THREAD_ROSTER_FULL.value})
            continue
        except OctopError as exc:
            failed.append({"id": agent_id, "code": exc.code.value})
            continue
        (skipped if already else added).append(member.to_api())
    if body.plan:
        RoomPlanRepo(_db(server)).set_plan(
            thread_id,
            template_id=body.template_id or "",
            plan=body.plan,
            leader_agent_id=body.leader_agent_id,
        )
    return {"added": added, "skipped": skipped, "failed": failed}


@router.patch(
    "/threads/{thread_id}/members/{agent_id}",
    summary="Pin or unpin a roster member",
)
async def pin_member(
    thread_id: str,
    agent_id: str,
    body: PinBody,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    _thread_row(server, thread_id, user)
    updated = _repo(server).set_pinned(thread_id, agent_id, body.pinned)
    if not updated:
        raise OctopError(ErrorCode.NOT_FOUND, "member not active in this thread")
    member = _repo(server).get(thread_id, agent_id)
    assert member is not None
    return {"member": member.to_api()}


@router.delete(
    "/threads/{thread_id}/members/{agent_id}",
    status_code=204,
    summary="Stand an expert down",
)
async def remove_member(
    thread_id: str,
    agent_id: str,
    user: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> None:
    _thread_row(server, thread_id, user)
    _repo(server).remove(thread_id, agent_id)
