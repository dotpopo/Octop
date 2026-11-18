"""Searchable index of the bundled expert library (``expert_library``).

The library is a catalogue, not a set of installed experts. A row holds what a
person needs to decide *whether* to summon a role — label, department, one-line
summary — plus the persona body that becomes the agent's seed when they do.

Search is scored in Python rather than in SQL: the whole table is a few hundred
rows, the query is a substring match on Chinese text where SQL ``LIKE`` cannot
rank, and keeping the scoring here makes the behaviour identical on SQLite and
PostgreSQL.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from octop.infra.db.pool import DatabasePool
from octop.infra.db.repos._base import DbRow, now_ts

logger = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).with_name("library_index.json")
DIGEST_KEY = "expert_library_digest"

# Score bands. Kept as named constants because the ordering between them is the
# product decision: an exact label beats a department match, which beats a body
# mention.
_EXACT = 1000
_LABEL = 500
_SUMMARY = 220
_DEPARTMENT = 160
_LOOSE = 60


@dataclass(frozen=True)
class LibraryEntry:
    entry_id: str
    department_key: str
    department_zh: str
    department_en: str
    slug: str
    label_zh: str
    label_en: str
    summary_zh: str
    summary_en: str
    emoji: str

    def to_api(self) -> dict[str, object]:
        return {
            "entry_id": self.entry_id,
            "department_key": self.department_key,
            "department": {"zh": self.department_zh, "en": self.department_en},
            "slug": self.slug,
            "label": {"zh": self.label_zh, "en": self.label_en or self.label_zh},
            "summary": {"zh": self.summary_zh, "en": self.summary_en or self.summary_zh},
            "emoji": self.emoji,
        }


def _entry_from_row(row: DbRow) -> LibraryEntry:
    return LibraryEntry(
        entry_id=str(row["entry_id"]),
        department_key=str(row["department_key"]),
        department_zh=str(row["department_zh"]),
        department_en=str(row["department_en"] or ""),
        slug=str(row["slug"]),
        label_zh=str(row["label_zh"]),
        label_en=str(row["label_en"] or ""),
        summary_zh=str(row["summary_zh"] or ""),
        summary_en=str(row["summary_en"] or ""),
        emoji=str(row["emoji"] or ""),
    )


def load_index(path: Path | None = None) -> dict[str, Any]:
    source = path or INDEX_PATH
    if not source.is_file():
        return {"digest": "", "entries": []}
    data = json.loads(source.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {"digest": "", "entries": []}


def _search_text(entry: dict[str, Any]) -> str:
    parts = [
        str(entry.get("label_zh") or ""),
        str(entry.get("label_en") or ""),
        str(entry.get("summary_zh") or ""),
        str(entry.get("summary_en") or ""),
        str(entry.get("department_zh") or ""),
        str(entry.get("department_en") or ""),
        str(entry.get("slug") or ""),
        str(entry.get("entry_id") or ""),
    ]
    return "\n".join(part for part in parts if part).lower()


def seed_library(db: DatabasePool, *, path: Path | None = None) -> int:
    """Load the bundled index when it changed. Returns rows written.

    The digest lives in ``settings`` so a restart with an unchanged index is a
    single key read instead of a 300-row rewrite.
    """
    data = load_index(path)
    entries = [item for item in data.get("entries") or [] if isinstance(item, dict)]
    digest = str(data.get("digest") or "")
    if not entries:
        return 0
    if not digest:
        digest = hashlib.sha1(
            json.dumps(entries, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
    stored = _read_digest(db)
    if stored == digest:
        return 0
    now = now_ts()
    with db.transaction() as conn:
        for entry in entries:
            conn.execute(
                """
                INSERT INTO expert_library
                  (entry_id, department_key, department_zh, department_en, slug,
                   label_zh, label_en, summary_zh, summary_en, emoji,
                   search_text, body, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                  department_key = excluded.department_key,
                  department_zh = excluded.department_zh,
                  department_en = excluded.department_en,
                  slug = excluded.slug,
                  label_zh = excluded.label_zh,
                  label_en = excluded.label_en,
                  summary_zh = excluded.summary_zh,
                  summary_en = excluded.summary_en,
                  emoji = excluded.emoji,
                  search_text = excluded.search_text,
                  body = excluded.body,
                  updated_at = excluded.updated_at
                """,
                (
                    str(entry.get("entry_id") or ""),
                    str(entry.get("department_key") or ""),
                    str(entry.get("department_zh") or ""),
                    str(entry.get("department_en") or ""),
                    str(entry.get("slug") or ""),
                    str(entry.get("label_zh") or ""),
                    str(entry.get("label_en") or ""),
                    str(entry.get("summary_zh") or ""),
                    str(entry.get("summary_en") or ""),
                    str(entry.get("emoji") or ""),
                    _search_text(entry),
                    str(entry.get("body") or ""),
                    now,
                ),
            )
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (DIGEST_KEY, digest),
        )
    logger.info("expert library indexed: %d roles", len(entries))
    return len(entries)


def _read_digest(db: DatabasePool) -> str:
    try:
        with db.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (DIGEST_KEY,)).fetchone()
    except Exception:  # a fresh database may not have ``settings`` yet
        return ""
    return str(row["value"]) if row is not None else ""


def _tokens(query: str) -> list[str]:
    return [token for token in (query or "").strip().lower().split() if token]


def _score(row: DbRow, tokens: list[str]) -> int:
    """Every token must hit something; partial hits rank below exact ones."""
    if not tokens:
        return 0
    label = str(row["label_zh"] or "").lower()
    label_en = str(row["label_en"] or "").lower()
    slug = str(row["slug"] or "").lower()
    summary = str(row["summary_zh"] or "").lower()
    department = (str(row["department_zh"] or "") + str(row["department_en"] or "")).lower()
    haystack = str(row["search_text"] or "")
    total = 0
    for token in tokens:
        if token == label or token == label_en or token == slug:
            total += _EXACT
        elif token in label or token in label_en or token in slug:
            total += _LABEL - min(len(token), 40)
        elif token in summary:
            total += _SUMMARY - min(len(token), 40)
        elif token in department:
            total += _DEPARTMENT
        elif all(char in haystack for char in token):
            total += _LOOSE
        else:
            return -1
    return total


def search(
    db: DatabasePool,
    *,
    query: str = "",
    department: str = "",
    limit: int = 24,
    offset: int = 0,
) -> tuple[list[LibraryEntry], int]:
    """Return one page plus the total for the same filter."""
    sql = (
        "SELECT entry_id, department_key, department_zh, department_en, slug, "
        "label_zh, label_en, summary_zh, summary_en, emoji, search_text "
        "FROM expert_library"
    )
    params: tuple[Any, ...] = ()
    if department:
        sql += " WHERE department_key = ?"
        params = (department,)
    with db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    tokens = _tokens(query)
    scored: list[tuple[int, DbRow]] = []
    for row in rows:
        score = _score(row, tokens)
        if score < 0:
            continue
        scored.append((score, row))
    if tokens:
        scored.sort(key=lambda item: (-item[0], str(item[1]["label_zh"])))
    else:
        scored.sort(key=lambda item: (str(item[1]["department_key"]), str(item[1]["label_zh"])))
    page = [row for _, row in scored[offset : offset + max(limit, 0)]]
    return [_entry_from_row(row) for row in page], len(scored)


def departments(db: DatabasePool) -> list[dict[str, object]]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT department_key, department_zh, department_en, COUNT(*) AS total "
            "FROM expert_library GROUP BY department_key, department_zh, department_en "
            "ORDER BY department_key"
        ).fetchall()
    return [
        {
            "key": str(row["department_key"]),
            "label": {"zh": str(row["department_zh"]), "en": str(row["department_en"] or "")},
            "total": int(row["total"]),
        }
        for row in rows
    ]


def get_entry(db: DatabasePool, entry_id: str) -> dict[str, Any] | None:
    """Row plus persona body — the create path needs both."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM expert_library WHERE entry_id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    entry = _entry_from_row(row)
    return {**entry.to_api(), "body": str(row["body"] or "")}


PROVENANCE = "> 初始人格来自 agency-agents-zh（MIT），可在工作区里直接改写。"

# The upstream persona files carry five parts. Splitting them keeps the memory
# files — read on every turn — free of the code samples, which are the bulkiest
# part and are only needed while an artifact is being produced.
_SECTION_BUCKETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("deliverables", ("技术交付物", "Technical Deliverables")),
    ("workflow", ("工作流程", "Workflow")),
    ("metrics", ("成功指标", "Success Metrics")),
)

DELIVERABLES_SKILL_DIR = "skills/deliverables"
DELIVERABLES_SKILL_FILE = f"{DELIVERABLES_SKILL_DIR}/SKILL.md"
DELIVERABLES_SKILL_NAME = "{label} · 交付物"


def _bucket_of(title: str) -> str | None:
    for bucket, needles in _SECTION_BUCKETS:
        if any(needle in title for needle in needles):
            return bucket
    return None


def split_persona(body: str) -> tuple[str, str, str]:
    """Split a persona body into ``(soul, agents, deliverables)`` markdown.

    A section that matches no bucket stays in ``soul``, so an unexpected layout
    degrades to the whole file instead of losing text.
    """
    buckets: dict[str, list[str]] = {
        "soul": [],
        "workflow": [],
        "metrics": [],
        "deliverables": [],
    }
    title = ""
    block: list[str] = []

    def flush() -> None:
        if not block:
            return
        text = "\n".join(block).strip()
        if text:
            buckets[_bucket_of(title) or "soul"].append(text)

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            title = line[3:].strip()
            block = [line]
        else:
            block.append(line)
    flush()

    soul = "\n\n".join(buckets["soul"]).strip()
    work = "\n\n".join(buckets["workflow"] + buckets["metrics"]).strip()
    deliverables = "\n\n".join(buckets["deliverables"]).strip()
    return soul, work, deliverables


def _deliverable_skill_description(deliverables: str, summary: str) -> str:
    """A description the skill index can match against a real request."""
    titles = [
        line[4:].strip()
        for line in deliverables.splitlines()
        if line.startswith("### ") and line[4:].strip()
    ]
    if titles:
        return f"产出{'、'.join(titles[:4])}等交付物时使用：含结构模板与代码示例。"
    if summary:
        return "产出交付物时使用：含该角色的模板与代码示例。"
    return "产出交付物时使用：含模板与代码示例。"


def persona_seed_files(entry: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """Workspace files for an agent created from a library role.

    ``SOUL.md`` (persona and red lines) and ``AGENTS.md`` (workflow and success
    metrics) are memory files the model reads every turn. Six and a half
    thousand characters is the catalogue average and a quarter of that is
    deliverable templates and code, so those go to
    ``references/deliverables.md`` and are read when an artifact is produced.

    Every file is an ordinary editable workspace file — the library only
    supplies a starting point.
    """
    label = entry.get("label") or {}
    summary = entry.get("summary") or {}
    department = entry.get("department") or {}
    label_zh = str(label.get("zh") or entry.get("slug") or "") if isinstance(label, dict) else ""
    summary_zh = str(summary.get("zh") or "") if isinstance(summary, dict) else ""
    department_zh = (
        str(department.get("zh") or "") if isinstance(department, dict) else ""
    )
    body = str(entry.get("body") or "").strip()

    files: list[tuple[str, str]] = []
    if not body:
        files.append(("SOUL.md", f"# {label_zh}\n\n{summary_zh}\n\n{PROVENANCE}\n"))
    else:
        soul, work, deliverables = split_persona(body)
        files.append(("SOUL.md", f"{soul or body}\n\n{PROVENANCE}\n"))
        skill_name = DELIVERABLES_SKILL_NAME.format(label=label_zh)
        if work:
            pointer = (
                f"\n\n## 交付物模板\n产出具体交付物前先加载技能「{skill_name}」，"
                "按里面的模板与代码示例来写，不要凭印象编。\n"
                if deliverables
                else ""
            )
            files.append(("AGENTS.md", f"# {label_zh} · 工作方式\n\n{work}{pointer}"))
        if deliverables:
            description = _deliverable_skill_description(deliverables, summary_zh)
            files.append(
                (
                    DELIVERABLES_SKILL_FILE,
                    "---\n"
                    f"name: {skill_name}\n"
                    f"description: {description}\n"
                    "---\n\n"
                    f"# {label_zh} · 交付物与代码示例\n\n{deliverables}\n",
                )
            )

    identity = "\n".join(
        line
        for line in (
            f"# {label_zh}",
            "",
            f"- **部门**：{department_zh}" if department_zh else "",
            f"- **简介**：{summary_zh}" if summary_zh else "",
        )
        if line
    )
    files.append(("IDENTITY.md", f"{identity}\n"))
    return tuple(files)
