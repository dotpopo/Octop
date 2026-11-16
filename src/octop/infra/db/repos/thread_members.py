"""Per-conversation expert roster (``thread_members``).

One row per (thread, agent). ``remove`` flips ``status`` to ``removed`` and
``summon`` revives that same row, so the unique key never fights an insert.
Counting for the roster cap only looks at ``active`` rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts
from octop.infra.utils.ulid import new_ulid

STATUS_ACTIVE = "active"
STATUS_REMOVED = "removed"

ROLE_MEMBER = "member"
ROLE_LEADER = "leader"


@dataclass(frozen=True)
class ThreadMember:
    member_id: str
    thread_id: str
    agent_id: str
    role: str
    status: str
    source: str
    pinned_at: int | None
    last_seen_seq: int
    added_by: int | None
    created_at: int
    updated_at: int

    @classmethod
    def from_row(cls, row: DbRow) -> ThreadMember:
        return cls(
            member_id=str(row["member_id"]),
            thread_id=str(row["thread_id"]),
            agent_id=str(row["agent_id"]),
            role=str(row["role"]),
            status=str(row["status"]),
            source=str(row["source"]),
            pinned_at=int(row["pinned_at"]) if row["pinned_at"] is not None else None,
            last_seen_seq=int(row["last_seen_seq"] or 0),
            added_by=int(row["added_by"]) if row["added_by"] is not None else None,
            created_at=int(row["created_at"]),
            updated_at=int(row["updated_at"]),
        )

    def to_api(self) -> dict[str, Any]:
        return {
            "member_id": self.member_id,
            "thread_id": self.thread_id,
            "agent_id": self.agent_id,
            "role": self.role,
            "status": self.status,
            "source": self.source,
            "pinned_at": self.pinned_at,
            "last_seen_seq": self.last_seen_seq,
            "added_by": self.added_by,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class ThreadMemberRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def list_for_thread(
        self, thread_id: str, *, include_removed: bool = False
    ) -> list[ThreadMember]:
        clause = "" if include_removed else "AND status = 'active'"
        with self._db.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM thread_members
                WHERE thread_id = ? {clause}
                ORDER BY (pinned_at IS NULL), pinned_at DESC, created_at ASC, id ASC
                """,
                (thread_id,),
            ).fetchall()
        return [ThreadMember.from_row(row) for row in rows]

    def get(self, thread_id: str, agent_id: str) -> ThreadMember | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM thread_members WHERE thread_id = ? AND agent_id = ?",
                (thread_id, agent_id),
            ).fetchone()
        return ThreadMember.from_row(row) if row is not None else None

    def count_active(self, thread_id: str) -> int:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM thread_members "
                "WHERE thread_id = ? AND status = 'active'",
                (thread_id,),
            ).fetchone()
        return int(row["n"]) if row is not None else 0

    def summon(
        self,
        thread_id: str,
        agent_id: str,
        *,
        source: str = "user",
        role: str = ROLE_MEMBER,
        added_by: int | None = None,
        max_active: int | None = None,
    ) -> tuple[ThreadMember, bool]:
        """Add or revive a member.

        Returns ``(member, already_active)``. The cap is checked inside the same
        transaction as the write, so two concurrent callers cannot both pass it.
        """
        now = now_ts()
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM thread_members WHERE thread_id = ? AND agent_id = ?",
                (thread_id, agent_id),
            ).fetchone()
            if existing is not None and str(existing["status"]) == STATUS_ACTIVE:
                return ThreadMember.from_row(existing), True

            if max_active is not None:
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM thread_members "
                    "WHERE thread_id = ? AND status = 'active'",
                    (thread_id,),
                ).fetchone()
                if int(row["n"]) >= max_active:
                    raise RosterFull(max_active)

            if existing is not None:
                conn.execute(
                    """
                    UPDATE thread_members
                    SET status = ?, role = ?, source = ?, added_by = ?,
                        updated_at = ?, pinned_at = NULL
                    WHERE thread_id = ? AND agent_id = ?
                    """,
                    (
                        STATUS_ACTIVE,
                        role,
                        source,
                        added_by,
                        now,
                        thread_id,
                        agent_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO thread_members(
                        member_id, thread_id, agent_id, role, status, source,
                        pinned_at, last_seen_seq, added_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?)
                    """,
                    (
                        new_ulid(),
                        thread_id,
                        agent_id,
                        role,
                        STATUS_ACTIVE,
                        source,
                        added_by,
                        now,
                        now,
                    ),
                )
        member = self.get(thread_id, agent_id)
        assert member is not None
        return member, False

    def remove(self, thread_id: str, agent_id: str) -> bool:
        """Soft-remove. Returns False when the member was already gone."""
        now = now_ts()
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE thread_members
                SET status = ?, updated_at = ?
                WHERE thread_id = ? AND agent_id = ? AND status = ?
                """,
                (STATUS_REMOVED, now, thread_id, agent_id, STATUS_ACTIVE),
            )
            return bool(cursor.rowcount)

    def set_pinned(self, thread_id: str, agent_id: str, pinned: bool) -> bool:
        now = now_ts()
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE thread_members
                SET pinned_at = ?, updated_at = ?
                WHERE thread_id = ? AND agent_id = ? AND status = ?
                """,
                (now if pinned else None, now, thread_id, agent_id, STATUS_ACTIVE),
            )
            return bool(cursor.rowcount)


class RosterFull(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"roster full: {limit}")
        self.limit = limit
