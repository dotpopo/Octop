"""How the verdict book hooks into the room.

The book is pure logic (``test_verdict_book``); this file covers the wiring that
makes the room quieter: a member reply must not trigger a host wrap-up while a
round is still collecting, and the patch must leave every other reply alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from langchain_core.messages import AIMessage

from octop.infra.agents.teams.team_manager import _patch_inbox_wrapup
from octop.infra.agents.teams.verdict import VerdictBook

ROOM = "thr_room"


@dataclass
class _Msg:
    target_agent_id: str = "member-a"
    source_agent_id: str = "host"
    source_thread_id: str = ROOM
    user_id: int = 3
    message: str = "看看这个架构"
    id: str = "job-1"
    metadata: dict[str, Any] = field(default_factory=dict)


class _Processor:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, str | None, str | None]] = []

    def compose_followup(self, msg: _Msg, *, result_text: str | None, error_text: str | None) -> str:
        self.calls.append((msg, result_text, error_text))
        return "host follow-up"


class _Inbox:
    def __init__(self) -> None:
        self._processor = _Processor()

    async def _synthesize_reply(self, msg: _Msg, result_text: str | None, error_text: str | None) -> str | None:
        return "legacy"


@pytest.fixture
def streamed() -> list[dict[str, Any]]:
    return []


def _install(inbox: _Inbox, book: VerdictBook | None, streamed: list[dict[str, Any]]) -> None:
    async def stream_followup(request: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        streamed.append(request)
        return {"messages": [AIMessage(content="host wrap-up")], "stream_text": "host wrap-up"}

    _patch_inbox_wrapup(
        inbox,
        stream_followup=stream_followup,
        is_team=lambda agent_id: True,
        verdict=book,
    )


@pytest.mark.asyncio
async def test_a_tracked_room_holds_the_host_reply(streamed: list[dict[str, Any]]) -> None:
    book = VerdictBook()
    book.note_dispatch(ROOM, member_id="member-a", name="A", task="评审", user_id=3, host_id="host")
    book.note_dispatch(ROOM, member_id="member-b", name="B", task="评审", user_id=3, host_id="host")
    inbox = _Inbox()
    _install(inbox, book, streamed)
    msg = _Msg()
    reply = await inbox._synthesize_reply(msg, "第一份意见", None)
    assert reply == ""
    assert msg.metadata["octop_team_hold"] is True
    assert inbox._processor.calls == []
    assert streamed == []


@pytest.mark.asyncio
async def test_an_untracked_room_still_gets_a_wrap_up(streamed: list[dict[str, Any]]) -> None:
    inbox = _Inbox()
    _install(inbox, VerdictBook(), streamed)
    msg = _Msg()
    reply = await inbox._synthesize_reply(msg, "第一份意见", None)
    assert reply == "host wrap-up"
    assert len(inbox._processor.calls) == 1
    assert "octop_team_hold" not in msg.metadata
    assert len(streamed) == 1


@pytest.mark.asyncio
async def test_the_patch_is_opt_in(streamed: list[dict[str, Any]]) -> None:
    """Without a book the patch keeps the legacy reply path untouched."""
    inbox = _Inbox()
    _install(inbox, None, streamed)
    msg = _Msg()
    assert await inbox._synthesize_reply(msg, "意见", None) == "host wrap-up"
    assert streamed and "octop_team_hold" not in msg.metadata
