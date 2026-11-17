"""One answer from a team, not one per member.

A room with four experts used to produce four host wrap-ups — one per member as
each finished — so the reader got four half-conclusions and had to merge them.
This module collects the answers a round is waiting for and, once they are all
in and the room has gone quiet, hands the host a single instruction to write
one verdict in four fixed sections.

The book is in memory on purpose. It tracks a round in progress, not history:
the verdict itself is persisted as an ordinary room message, so a restart loses
nothing a reader needs.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from octop.infra.agents.teams.rounds import verdict_requirements

QUIET_SECONDS = 6.0
"""How long the room must stay quiet before the verdict is written.

The host often dispatches to a second expert after reading the first answer. A
verdict fired the instant the last expected speaker reports would cut that
second dispatch off, so completion is "everyone I asked has answered *and*
nobody asked anyone else for a few seconds".
"""

MAX_AGE_SECONDS = 900.0
"""A round that never settles is abandoned rather than kept forever."""


@dataclass
class VerdictRound:
    room: str
    host_id: str
    user_id: int
    task: str
    order: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    answers: dict[str, str] = field(default_factory=dict)
    opened_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def complete(self) -> bool:
        return bool(self.order) and all(member in self.answers for member in self.order)

    def members(self) -> list[tuple[str, str]]:
        """(name, answer) in dispatch order — the verdict prompt's evidence rows."""
        return [
            (self.names.get(member, member), self.answers.get(member, "")) for member in self.order
        ]


class VerdictBook:
    """Rounds per room. One room talks about one task at a time."""

    def __init__(self) -> None:
        self._rounds: dict[str, VerdictRound] = {}

    # -- lifecycle ---------------------------------------------------------

    def note_dispatch(
        self,
        room: str,
        *,
        member_id: str,
        name: str,
        task: str,
        user_id: int,
        host_id: str,
    ) -> None:
        room = (room or "").strip()
        member_id = (member_id or "").strip()
        if not room or not member_id:
            return
        current = self._live(room)
        if current is not None and current.complete() and (task or "").strip() != current.task:
            # The previous round was answered and the host moved on to a new
            # task: start over instead of appending to a finished round.
            self._rounds.pop(room, None)
            current = None
        if (
            current is not None
            and not current.answers
            and (task or "").strip()
            and current.task
            and (task or "").strip() != current.task
        ):
            # Nothing collected yet and the assignment changed: the user asked
            # something new. Hosts word each assignment differently, so this
            # only resets before the first answer lands.
            self._rounds.pop(room, None)
            current = None
        if current is None:
            current = VerdictRound(
                room=room,
                host_id=host_id or "",
                user_id=user_id,
                task=(task or "").strip(),
            )
            self._rounds[room] = current
        if not current.host_id and host_id:
            current.host_id = host_id
        if not current.task and (task or "").strip():
            current.task = (task or "").strip()
        if member_id not in current.order:
            current.order.append(member_id)
        current.names[member_id] = name or current.names.get(member_id, member_id)
        current.updated_at = time.time()

    def note_answer(self, room: str, member_id: str, text: str) -> bool:
        """Record one answer; returns True when the round is now complete."""
        round_ = self._live(room)
        if round_ is None or member_id not in round_.order:
            return False
        round_.answers[member_id] = (text or "").strip()
        round_.updated_at = time.time()
        return round_.complete()

    def tracks(self, room: str) -> bool:
        return self._live(room) is not None

    def peek(self, room: str) -> VerdictRound | None:
        """Read-only look at the live round; used for host/user before a prompt."""
        return self._live(room)

    def pending(self, room: str) -> list[str]:
        round_ = self._live(room)
        if round_ is None:
            return []
        return [member for member in round_.order if member not in round_.answers]

    def ready(self, room: str) -> bool:
        round_ = self._live(room)
        return round_ is not None and round_.complete()

    def build_prompt(self, room: str, *, task: str | None = None) -> str | None:
        """Pop the round and return the host instruction, or None if incomplete.

        ``task`` overrides the recorded assignment. The round stores whatever
        the host wrote for its first member — a paraphrase — while the verdict
        should answer the question the user actually asked.
        """
        round_ = self._live(room)
        if round_ is None or not round_.complete():
            return None
        self._rounds.pop(round_.room, None)
        names = "、".join(name for name, _ in round_.members())
        evidence = "\n\n".join(
            f"### {name}\n{answer.strip() or '（本轮没有产出）'}" for name, answer in round_.members()
        )
        return (
            f"本轮是团队会诊，成员已经各自给出答案：{names}。\n\n"
            f"要求：\n{verdict_requirements()}\n"
            "6. 只能使用下面的答案，不要补充没出现过的结论。\n"
            "7. 某位成员没有产出或失败时，在「依据」里写明缺了谁；仍然要用已有的"
            "信息回答用户的问题——「无法形成结论」只有在一位成员都没给出可用判断时"
            "才是诚实的答案。\n\n"
            f"成员答案：\n\n{evidence}\n\n"
            f"任务：{(task or '').strip() or round_.task or '（见上面的问题）'}"
        )

    def drop(self, room: str) -> None:
        self._rounds.pop((room or "").strip(), None)

    def reset(self) -> None:
        self._rounds.clear()

    # -- internals ---------------------------------------------------------

    def _live(self, room: str) -> VerdictRound | None:
        key = (room or "").strip()
        round_ = self._rounds.get(key)
        if round_ is None:
            return None
        if time.time() - round_.updated_at > MAX_AGE_SECONDS:
            self._rounds.pop(key, None)
            return None
        return round_
