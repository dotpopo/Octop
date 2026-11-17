"""How the verdict book hooks into the room.

The book is pure logic (``test_verdict_book``); this file covers the wiring that
makes the room quieter and the verdict honest: a member reply must not trigger a
host wrap-up while a round is still collecting, and the answer recorded for the
round must be the *member's* output — not the host synthesis that a verdict
round suppresses.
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
        self.calls: list[str] = []

    def compose_followup(self, msg: _Msg, *, result_text: str | None, error_text: str | None) -> str:
        self.calls.append("compose")
        return "host follow-up"


class _Inbox:
    def __init__(self) -> None:
        self._processor = _Processor()

    async def _synthesize_reply(
        self, msg: _Msg, result_text: str | None, error_text: str | None
    ) -> str | None:
        return "legacy"


def _install(
    inbox: _Inbox,
    book: VerdictBook | None,
    streamed: list[dict[str, Any]],
    recorded: list[tuple[str, str, str]],
) -> None:
    async def stream_followup(request: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        streamed.append(request)
        return {"messages": [AIMessage(content="host wrap-up")], "stream_text": "host wrap-up"}

    def hold_member(room: str, member_id: str, answer: str) -> bool:
        if book is None or not book.tracks(room):
            return False
        recorded.append((room, member_id, answer))
        book.note_answer(room, member_id, answer)
        return True

    _patch_inbox_wrapup(
        inbox,
        stream_followup=stream_followup,
        is_team=lambda agent_id: True,
        hold_member=hold_member,
    )


def _dispatch(book: VerdictBook, *members: str) -> None:
    for member in members:
        book.note_dispatch(
            ROOM, member_id=member, name=member, task="评审", user_id=3, host_id="host"
        )


@pytest.mark.asyncio
async def test_a_tracked_room_holds_the_host_reply() -> None:
    book = VerdictBook()
    _dispatch(book, "member-a", "member-b")
    inbox = _Inbox()
    recorded: list[tuple[str, str, str]] = []
    streamed: list[dict[str, Any]] = []
    _install(inbox, book, streamed, recorded)

    msg = _Msg()
    reply = await inbox._synthesize_reply(msg, "第一份意见", None)

    assert reply == ""
    assert msg.metadata["octop_team_hold"] is True
    assert inbox._processor.calls == []
    assert streamed == []
    # The member's own output is what the round keeps — not an empty synthesis.
    assert recorded == [(ROOM, "member-a", "第一份意见")]
    assert book.ready(ROOM) is False


@pytest.mark.asyncio
async def test_the_last_answer_completes_the_round() -> None:
    book = VerdictBook()
    _dispatch(book, "member-a", "member-b")
    inbox = _Inbox()
    recorded: list[tuple[str, str, str]] = []
    streamed: list[dict[str, Any]] = []
    _install(inbox, book, streamed, recorded)

    await inbox._synthesize_reply(_Msg(target_agent_id="member-a"), "第一份意见", None)
    await inbox._synthesize_reply(_Msg(target_agent_id="member-b"), None, "boom")

    assert book.ready(ROOM) is True
    prompt = book.build_prompt(ROOM)
    assert prompt is not None
    assert "第一份意见" in prompt
    assert "boom" in prompt


@pytest.mark.asyncio
async def test_a_failed_member_is_recorded_with_its_reason() -> None:
    book = VerdictBook()
    _dispatch(book, "member-a")
    inbox = _Inbox()
    recorded: list[tuple[str, str, str]] = []
    streamed: list[dict[str, Any]] = []
    _install(inbox, book, streamed, recorded)

    await inbox._synthesize_reply(_Msg(), None, "RuntimeError: model timeout")

    assert recorded == [(ROOM, "member-a", "（该成员本轮失败：RuntimeError: model timeout）")]
    prompt = book.build_prompt(ROOM)
    assert prompt is not None
    # The verdict is told what is missing instead of being left to guess.
    assert "RuntimeError: model timeout" in prompt
    assert "仍然要用已有的" in prompt


@pytest.mark.asyncio
async def test_an_untracked_room_still_gets_a_wrap_up() -> None:
    inbox = _Inbox()
    recorded: list[tuple[str, str, str]] = []
    streamed: list[dict[str, Any]] = []
    _install(inbox, VerdictBook(), streamed, recorded)

    msg = _Msg()
    reply = await inbox._synthesize_reply(msg, "第一份意见", None)

    assert reply == "host wrap-up"
    assert inbox._processor.calls == ["compose"]
    assert recorded == []
    assert "octop_team_hold" not in msg.metadata
