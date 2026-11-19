"""The room's working plan (``thread_room_plan``).

A summoned team knows its members; the plan says in which order they work and
what each one hands to the next. It belongs to the conversation, because that
is where the team works — one plan per room, replaced when another template is
summoned.

The plan is stored as ids, not names: a member can be renamed after the team
was summoned, and the plan must follow the member, not the old label.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts


@dataclass(frozen=True)
class RoomPlan:
    thread_id: str
    template_id: str
    plan_text: str
    #: The agent that chairs the room. Empty when nobody was chosen.
    leader_agent_id: str = ""

    @classmethod
    def from_row(cls, row: DbRow) -> RoomPlan:
        return cls(
            thread_id=str(row["thread_id"]),
            template_id=str(row["template_id"] or ""),
            plan_text=str(row["plan_text"] or ""),
            leader_agent_id=str(row["leader_agent_id"] or ""),
        )

    def to_api(self) -> dict[str, object]:
        return {
            "thread_id": self.thread_id,
            "template_id": self.template_id,
            "plan_text": self.plan_text,
            "leader_agent_id": self.leader_agent_id,
        }


class RoomPlanRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, thread_id: str) -> RoomPlan | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM thread_room_plan WHERE thread_id = ?", (thread_id,)
            ).fetchone()
        return RoomPlan.from_row(row) if row is not None else None

    def set_plan(
        self,
        thread_id: str,
        *,
        template_id: str,
        plan: dict[str, Any] | None,
        leader_agent_id: str = "",
    ) -> RoomPlan:
        """Replace the room's plan; a plan without members clears it."""
        import json

        now = now_ts()
        payload = ""
        if plan:
            payload = json.dumps(plan, ensure_ascii=False)
        leader = str(leader_agent_id or "").strip()
        with self._db.transaction() as conn:
            if not payload:
                conn.execute(
                    "DELETE FROM thread_room_plan WHERE thread_id = ?", (thread_id,)
                )
                return RoomPlan(thread_id=thread_id, template_id="", plan_text="")
            conn.execute(
                """
                INSERT INTO thread_room_plan
                    (thread_id, template_id, plan_text, leader_agent_id,
                     created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    template_id = ?, plan_text = ?, leader_agent_id = ?,
                    updated_at = ?
                """,
                (
                    thread_id,
                    template_id,
                    payload,
                    leader,
                    now,
                    now,
                    template_id,
                    payload,
                    leader,
                    now,
                ),
            )
        stored = self.get(thread_id)
        assert stored is not None
        return stored
