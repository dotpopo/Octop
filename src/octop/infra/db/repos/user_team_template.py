"""Saved team drafts (``user_team_template``).

A saved draft is a shape, not a running team: it stores the roles the user
settled on, in order, so summoning it again produces the same roster without
re-composing. Built-in templates stay read-only code; this table is the user's
own shelf.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts
from octop.infra.utils.ulid import new_ulid

MAX_DRAFTS = 30
MIN_ROLES = 2
MAX_ROLES = 6
MAX_NAME = 40


class DraftInvalid(Exception):
    """The draft cannot be stored as given."""


@dataclass(frozen=True)
class TeamDraft:
    template_id: str
    user_id: int
    name: str
    reason: str
    roles: tuple[dict[str, str], ...]
    created_at: int
    updated_at: int

    def to_api(self) -> dict[str, object]:
        return {
            "template_id": self.template_id,
            "name": self.name,
            "reason": self.reason,
            "roles": list(self.roles),
            "size": len(self.roles),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _from_row(row: DbRow) -> TeamDraft:
    raw = json.loads(str(row["roles_json"]))
    roles = tuple(
        {
            "slug": str(item.get("slug") or ""),
            "label": str(item.get("label") or ""),
            "duty": str(item.get("duty") or ""),
            "handoff": str(item.get("handoff") or ""),
            "why": str(item.get("why") or ""),
            "handoff_to": str(item.get("handoff_to") or ""),
        }
        for item in (raw if isinstance(raw, list) else [])
        if isinstance(item, dict) and str(item.get("slug") or "").strip()
    )
    return TeamDraft(
        template_id=str(row["template_id"]),
        user_id=int(row["user_id"]),
        name=str(row["name"]),
        reason=str(row["reason"] or ""),
        roles=roles,
        created_at=int(row["created_at"]),
        updated_at=int(row["updated_at"]),
    )


def normalize_roles(roles: list[dict[str, object]] | tuple[dict[str, object], ...]) -> tuple[dict[str, str], ...]:
    """Drop duplicates and blanks; a team is a set of roles, in order."""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in roles:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip()
        if not slug or slug in seen:
            continue
        seen.add(slug)
        out.append(
            {
                "slug": slug,
                "label": str(item.get("label") or slug).strip()[:40],
                "duty": str(item.get("duty") or "").strip()[:80],
                "handoff": str(item.get("handoff") or "").strip()[:80],
                "why": str(item.get("why") or "").strip()[:120],
                "handoff_to": str(item.get("handoff_to") or "").strip()[:64],
            }
        )
    return tuple(out)


class UserTeamTemplateRepo:
    def __init__(self, db: DatabasePool) -> None:
        self._db = db

    def list_for_user(self, user_id: int) -> list[TeamDraft]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM user_team_template WHERE user_id = ?"
                " ORDER BY updated_at DESC, template_id",
                (user_id,),
            ).fetchall()
        return [_from_row(row) for row in rows]

    def get(self, user_id: int, template_id: str) -> TeamDraft | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_team_template WHERE user_id = ? AND template_id = ?",
                (user_id, template_id),
            ).fetchone()
        return _from_row(row) if row is not None else None

    def save(
        self,
        user_id: int,
        *,
        name: str,
        reason: str,
        roles: list[dict[str, object]] | tuple[dict[str, object], ...],
    ) -> TeamDraft:
        """Insert or update by (user, name) so saving twice does not stack copies."""
        title = (name or "").strip()[:MAX_NAME]
        if not title:
            raise DraftInvalid("a saved team needs a name")
        normalized = normalize_roles(roles)
        if len(normalized) < MIN_ROLES:
            raise DraftInvalid("a team needs at least two roles")
        if len(normalized) > MAX_ROLES:
            raise DraftInvalid("a team has at most six roles")
        now = now_ts()
        payload = json.dumps(list(normalized), ensure_ascii=False)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT template_id FROM user_team_template WHERE user_id = ? AND name = ?",
                (user_id, title),
            ).fetchone()
            if existing is not None:
                template_id = str(existing["template_id"])
                conn.execute(
                    "UPDATE user_team_template SET reason = ?, roles_json = ?, updated_at = ?"
                    " WHERE user_id = ? AND template_id = ?",
                    (reason.strip()[:160], payload, now, user_id, template_id),
                )
            else:
                count_row = conn.execute(
                    "SELECT COUNT(*) AS total FROM user_team_template WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                if int(count_row["total"]) >= MAX_DRAFTS:
                    raise DraftInvalid("too many saved teams")
                template_id = f"utpl_{new_ulid()}"
                conn.execute(
                    "INSERT INTO user_team_template"
                    " (template_id, user_id, name, reason, roles_json, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (template_id, user_id, title, reason.strip()[:160], payload, now, now),
                )
        saved = self.get(user_id, template_id)
        assert saved is not None  # noqa: S101  — written in this transaction
        return saved

    def delete(self, user_id: int, template_id: str) -> bool:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM user_team_template WHERE user_id = ? AND template_id = ?",
                (user_id, template_id),
            )
            return bool(cursor.rowcount)
