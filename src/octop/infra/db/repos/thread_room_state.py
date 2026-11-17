"""Per-conversation room mode (``thread_room_state``)."""

from __future__ import annotations

from dataclasses import dataclass

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts

MODE_DISPATCH = "dispatch"
MODE_DISCUSSION = "discussion"
MODES = frozenset({MODE_DISPATCH, MODE_DISCUSSION})


@dataclass(frozen=True)
class RoomState:
    thread_id: str
    mode: str
    team_ack_at: int | None
    updated_at: int

    @classmethod
    def default(cls, thread_id: str) -> RoomState:
        return cls(thread_id=thread_id, mode=MODE_DISPATCH, team_ack_at=None, updated_at=0)

    @classmethod
    def from_row(cls, row: DbRow) -> RoomState:
        ack = row["team_ack_at"]
        return cls(
            thread_id=str(row["thread_id"]),
            mode=str(row["mode"]),
            team_ack_at=int(ack) if ack is not None else None,
            updated_at=int(row["updated_at"]),
        )

    def to_api(self) -> dict[str, object]:
        return {
            "thread_id": self.thread_id,
            "mode": self.mode,
            "team_ack_at": self.team_ack_at,
        }


class RoomStateRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, thread_id: str) -> RoomState:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM thread_room_state WHERE thread_id = ?", (thread_id,)
            ).fetchone()
        return RoomState.from_row(row) if row is not None else RoomState.default(thread_id)

    def set_mode(self, thread_id: str, mode: str) -> RoomState:
        if mode not in MODES:
            raise ValueError(mode)
        now = now_ts()
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO thread_room_state (thread_id, mode, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET mode = ?, updated_at = ?
                """,
                (thread_id, mode, now, mode, now),
            )
        return self.get(thread_id)

    def ack_team(self, thread_id: str) -> RoomState:
        """Record the first acknowledgement only; later calls keep the timestamp."""
        now = now_ts()
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO thread_room_state (thread_id, mode, team_ack_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(thread_id) DO NOTHING
                """,
                (thread_id, MODE_DISPATCH, now, now),
            )
            conn.execute(
                """
                UPDATE thread_room_state
                SET team_ack_at = ?, updated_at = ?
                WHERE thread_id = ? AND team_ack_at IS NULL
                """,
                (now, now, thread_id),
            )
        return self.get(thread_id)
