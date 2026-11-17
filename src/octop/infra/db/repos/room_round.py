"""Persistence for ``room_round``.

The transition rules live in ``agents/teams/rounds.py``; this module only
stores the result. One open round per thread is enforced by a partial unique
index, and re-checked here so a lost race becomes a typed error.
"""

from __future__ import annotations

import json

from octop.infra.agents.teams.rounds import Round, Speaker
from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts


class RoundAlreadyOpen(Exception):
    def __init__(self, round_id: str) -> None:
        super().__init__(round_id)
        self.round_id = round_id


def _row_to_round(row: DbRow) -> Round:
    raw = json.loads(str(row["speakers_json"]))
    closed = row["closed_at"]
    return Round(
        round_id=str(row["round_id"]),
        thread_id=str(row["thread_id"]),
        mode=str(row["mode"]),
        trigger_message_id=str(row["trigger_message_id"]),
        speakers=tuple(Speaker.from_json(item) for item in raw),
        status=str(row["status"]),
        opened_at=int(row["opened_at"]),
        closed_at=int(closed) if closed is not None else None,
        presentation=str(row["presentation"] or "verdict"),
        summary_message_id=(str(row["summary_message_id"]) if row["summary_message_id"] else None),
    )


class RoomRoundRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get_open(self, thread_id: str) -> Round | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM room_round WHERE thread_id = ? AND status = 'open'",
                (thread_id,),
            ).fetchone()
        return _row_to_round(row) if row is not None else None

    def get(self, round_id: str) -> Round | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM room_round WHERE round_id = ?", (round_id,)
            ).fetchone()
        return _row_to_round(row) if row is not None else None

    def open(self, round: Round) -> Round:
        existing = self.get_open(round.thread_id)
        if existing is not None:
            raise RoundAlreadyOpen(existing.round_id)
        payload = json.dumps([item.to_json() for item in round.speakers], ensure_ascii=False)
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO room_round
                      (round_id, thread_id, mode, trigger_message_id,
                       speakers_json, status, opened_at, presentation,
                       summary_message_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        round.round_id,
                        round.thread_id,
                        round.mode,
                        round.trigger_message_id,
                        payload,
                        round.status,
                        round.opened_at,
                        round.presentation,
                        round.summary_message_id,
                    ),
                )
        except Exception:
            raced = self.get_open(round.thread_id)
            if raced is not None:
                raise RoundAlreadyOpen(raced.round_id) from None
            raise
        return round

    def save(self, round: Round) -> Round:
        """Write speakers and status. Closing stamps ``closed_at``."""
        closed = round.closed_at if round.status != "open" else None
        payload = json.dumps([item.to_json() for item in round.speakers], ensure_ascii=False)
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE room_round
                SET speakers_json = ?, status = ?, closed_at = ?, summary_message_id = ?
                WHERE round_id = ?
                """,
                (payload, round.status, closed, round.summary_message_id, round.round_id),
            )
        return round

    def close_stale(self, thread_id: str) -> int:
        """Abort rounds left open by a crash, so a thread is never stuck."""
        now = now_ts()
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE room_round
                SET status = 'aborted', closed_at = ?
                WHERE thread_id = ? AND status = 'open'
                """,
                (now, thread_id),
            )
            return int(cursor.rowcount or 0)
