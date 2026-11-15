"""Persistence for immutable conversation share snapshots."""

from __future__ import annotations

from dataclasses import dataclass

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow

_SELECT_COLS = (
    "share_id, thread_id, agent_id, created_by, created_at, "
    "anchor_message_id, anchor_seq, selected_seqs_json, title, is_public, "
    "allowed_user_ids_json, revoked_at, document_json, content_sha256, "
    "message_count, process_event_count"
)


@dataclass(frozen=True)
class ConversationShareRow:
    share_id: str
    thread_id: str
    agent_id: str
    created_by: int
    created_at: int
    anchor_message_id: str
    anchor_seq: int
    selected_seqs_json: str
    title: str
    is_public: int
    allowed_user_ids_json: str
    revoked_at: int | None
    document_json: str
    content_sha256: str
    message_count: int
    process_event_count: int

    @classmethod
    def from_row(cls, row: DbRow) -> ConversationShareRow:
        revoked = row["revoked_at"]
        return cls(
            share_id=str(row["share_id"]),
            thread_id=str(row["thread_id"]),
            agent_id=str(row["agent_id"]),
            created_by=int(row["created_by"]),
            created_at=int(row["created_at"]),
            anchor_message_id=str(row["anchor_message_id"] or ""),
            anchor_seq=int(row["anchor_seq"]),
            selected_seqs_json=str(row["selected_seqs_json"] or "[]"),
            title=str(row["title"] or ""),
            is_public=int(row["is_public"] or 0),
            allowed_user_ids_json=str(row["allowed_user_ids_json"] or "[]"),
            revoked_at=int(revoked) if revoked is not None else None,
            document_json=str(row["document_json"] or "{}"),
            content_sha256=str(row["content_sha256"] or ""),
            message_count=int(row["message_count"] or 0),
            process_event_count=int(row["process_event_count"] or 0),
        )


class ConversationShareRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def get(self, share_id: str) -> ConversationShareRow | None:
        with self._db.connect() as conn:
            row = conn.execute(
                f"SELECT {_SELECT_COLS} FROM conversation_shares WHERE share_id = ?",
                (share_id,),
            ).fetchone()
        return ConversationShareRow.from_row(row) if row is not None else None

    def create(self, row: ConversationShareRow) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO conversation_shares("
                "share_id, thread_id, agent_id, created_by, created_at, "
                "anchor_message_id, anchor_seq, selected_seqs_json, title, is_public, "
                "allowed_user_ids_json, revoked_at, document_json, content_sha256, "
                "message_count, process_event_count"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row.share_id,
                    row.thread_id,
                    row.agent_id,
                    row.created_by,
                    row.created_at,
                    row.anchor_message_id,
                    row.anchor_seq,
                    row.selected_seqs_json,
                    row.title,
                    row.is_public,
                    row.allowed_user_ids_json,
                    row.revoked_at,
                    row.document_json,
                    row.content_sha256,
                    row.message_count,
                    row.process_event_count,
                ),
            )

    def list_for_thread(self, thread_id: str, limit: int = 50) -> list[ConversationShareRow]:
        with self._db.connect() as conn:
            rows = conn.execute(
                f"SELECT {_SELECT_COLS} FROM conversation_shares "
                "WHERE thread_id = ? ORDER BY created_at DESC LIMIT ?",
                (thread_id, limit),
            ).fetchall()
        return [ConversationShareRow.from_row(row) for row in rows]

    def set_visibility(self, share_id: str, *, is_public: int, allowed_user_ids_json: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE conversation_shares SET is_public = ?, allowed_user_ids_json = ? "
                "WHERE share_id = ?",
                (is_public, allowed_user_ids_json, share_id),
            )

    def revoke(self, share_id: str, revoked_at: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE conversation_shares SET revoked_at = ? WHERE share_id = ?",
                (revoked_at, share_id),
            )
