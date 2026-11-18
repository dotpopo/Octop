"""The bundled expert library: seeding, ranking, paging, persona seeding.

Search ranking is the load-bearing part. A library tab that returns the right
role at position seventeen is the same as broken, so the cases below pin the
order rather than just the presence of a result.
"""

from __future__ import annotations

import json

import pytest

from octop.infra.agents.experts import library_store
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool

ENTRIES = [
    {
        "entry_id": "engineering/frontend",
        "department_key": "engineering",
        "department_zh": "工程",
        "department_en": "Engineering",
        "slug": "frontend",
        "label_zh": "前端开发者",
        "label_en": "Frontend developer",
        "summary_zh": "做页面、组件与性能优化",
        "summary_en": "Builds pages",
        "emoji": "💻",
        "body": "# 前端开发者 Agent 人格\n\n你写页面。",
    },
    {
        "entry_id": "engineering/backend",
        "department_key": "engineering",
        "department_zh": "工程",
        "department_en": "Engineering",
        "slug": "backend",
        "label_zh": "后端工程师",
        "label_en": "Backend engineer",
        "summary_zh": "接口、数据库与部署",
        "summary_en": "Services",
        "emoji": "🛠",
        "body": "# 后端工程师 Agent 人格\n\n你写服务。",
    },
    {
        "entry_id": "marketing/content",
        "department_key": "marketing",
        "department_zh": "市场营销",
        "department_en": "Marketing",
        "slug": "content",
        "label_zh": "内容创作者",
        "label_en": "Content creator",
        "summary_zh": "写文案与脚本",
        "summary_en": "Writes copy",
        "emoji": "✍️",
        "body": "# 内容创作者 Agent 人格\n\n你写文案。",
    },
    {
        "entry_id": "design/visual",
        "department_key": "design",
        "department_zh": "设计",
        "department_en": "Design",
        "slug": "visual",
        "label_zh": "视觉设计师",
        "label_en": "Visual designer",
        "summary_zh": "配色、图标与品牌视觉",
        "summary_en": "Visuals",
        "emoji": "🎨",
        "body": "# 视觉设计师 Agent 人格\n\n你做视觉。",
    },
]


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    return pool


@pytest.fixture
def seeded(pool: SqlitePool, tmp_path) -> SqlitePool:
    index = tmp_path / "index.json"
    index.write_text(
        json.dumps({"digest": "test-digest", "entries": ENTRIES}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert library_store.seed_library(pool, path=index) == len(ENTRIES)
    return pool


def test_seeding_is_idempotent(seeded: SqlitePool, tmp_path) -> None:
    index = tmp_path / "index.json"
    assert library_store.seed_library(seeded, path=index) == 0


def test_reseeding_after_a_digest_change(seeded: SqlitePool, tmp_path) -> None:
    index = tmp_path / "index.json"
    index.write_text(
        json.dumps(
            {"digest": "new", "entries": ENTRIES[:2] + [dict(ENTRIES[2], label_zh="内容高手")]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert library_store.seed_library(seeded, path=index) == 3
    entry = library_store.get_entry(seeded, "marketing/content")
    assert entry is not None
    assert entry["label"]["zh"] == "内容高手"


def test_exact_label_beats_a_department_match(seeded: SqlitePool) -> None:
    page, total = library_store.search(seeded, query="视觉设计师")
    assert total == 1
    assert page[0].entry_id == "design/visual"


def test_partial_label_outranks_a_summary_mention(seeded: SqlitePool) -> None:
    page, total = library_store.search(seeded, query="前端")
    assert total == 1
    assert page[0].entry_id == "engineering/frontend"

    page, total = library_store.search(seeded, query="性能")
    assert [entry.entry_id for entry in page] == ["engineering/frontend"]


def test_department_filter_narrows_before_scoring(seeded: SqlitePool) -> None:
    page, total = library_store.search(seeded, query="", department="engineering")
    assert total == 2
    assert {entry.entry_id for entry in page} == {"engineering/frontend", "engineering/backend"}


def test_unknown_query_returns_nothing_not_everything(seeded: SqlitePool) -> None:
    page, total = library_store.search(seeded, query="量子退火")
    assert page == []
    assert total == 0


def test_paging_reports_the_filtered_total(seeded: SqlitePool) -> None:
    page, total = library_store.search(seeded, query="", limit=2, offset=0)
    assert len(page) == 2
    assert total == 4
    second, _ = library_store.search(seeded, query="", limit=2, offset=3)
    assert len(second) == 1


def test_departments_carry_counts(seeded: SqlitePool) -> None:
    rows = {row["key"]: row["total"] for row in library_store.departments(seeded)}
    assert rows == {"engineering": 2, "marketing": 1, "design": 1}


def test_persona_seed_files_use_the_body(seeded: SqlitePool) -> None:
    entry = library_store.get_entry(seeded, "engineering/frontend")
    assert entry is not None
    files = dict(library_store.persona_seed_files(entry))
    assert "你写页面。" in files["SOUL.md"]
    assert "前端开发者" in files["IDENTITY.md"]
    assert "工程" in files["IDENTITY.md"]


def test_the_body_is_split_between_memory_and_references() -> None:
    body = "\n".join(
        [
            "# 人类学家",
            "",
            "你是人类学家。",
            "",
            "## 你的身份与记忆",
            "- 角色：文化人类学家",
            "",
            "## 你的技术交付物",
            "```python",
            "print('map')",
            "```",
            "",
            "## 你的工作流程",
            "1. 先做田野调查",
            "",
            "## 你的成功指标",
            "- 每个元素都有功能",
        ]
    )
    soul, work, deliverables = library_store.split_persona(body)
    assert "文化人类学家" in soul
    assert "技术交付物" not in soul
    assert "print('map')" not in soul
    assert "田野调查" in work and "每个元素都有功能" in work
    assert "print('map')" in deliverables


def test_an_unexpected_layout_stays_whole() -> None:
    body = "# 只有一段\n\n没有小标题的一段话。"
    soul, work, deliverables = library_store.split_persona(body)
    assert soul == body
    assert work == "" and deliverables == ""


def test_seed_files_keep_code_out_of_the_memory_files() -> None:
    entry = {
        "label": {"zh": "人类学家"},
        "summary": {"zh": "文化体系"},
        "department": {"zh": "学术研究"},
        "slug": "academic-anthropologist",
        "body": "\n".join(
            [
                "# 人类学家",
                "## 你的身份与记忆",
                "你是人类学家。",
                "## 你的技术交付物",
                "```js",
                "const x = 1;",
                "```",
                "## 你的工作流程",
                "先做田野调查。",
                "## 你的成功指标",
                "每个元素都有功能。",
            ]
        ),
    }
    files = dict(library_store.persona_seed_files(entry))
    assert set(files) == {
        "SOUL.md",
        "AGENTS.md",
        library_store.DELIVERABLES_SKILL_FILE,
        "IDENTITY.md",
    }
    assert "```" not in files["SOUL.md"]
    assert "```" not in files["AGENTS.md"]
    skill = files[library_store.DELIVERABLES_SKILL_FILE]
    assert "const x = 1;" in skill
    head = skill.splitlines()[:3]
    assert head[0] == "---"
    assert head[1] == "name: 人类学家 · 交付物"
    assert "description: 产出" in head[2]
    assert "人类学家 · 交付物" in files["AGENTS.md"]


def test_the_body_is_split_between_memory_and_references() -> None:
    body = "\n".join(
        [
            "# 人类学家",
            "",
            "你是人类学家。",
            "",
            "## 你的身份与记忆",
            "- 角色：文化人类学家",
            "",
            "## 你的技术交付物",
            "```python",
            "print('map')",
            "```",
            "",
            "## 你的工作流程",
            "1. 先做田野调查",
            "",
            "## 你的成功指标",
            "- 每个元素都有功能",
        ]
    )
    soul, work, deliverables = library_store.split_persona(body)
    assert "文化人类学家" in soul
    assert "技术交付物" not in soul
    assert "print('map')" not in soul
    assert "田野调查" in work and "每个元素都有功能" in work
    assert "print('map')" in deliverables


def test_an_unexpected_layout_stays_whole() -> None:
    body = "# 只有一段\n\n没有小标题的一段话。"
    soul, work, deliverables = library_store.split_persona(body)
    assert soul == body
    assert work == "" and deliverables == ""


def test_seed_files_keep_code_out_of_the_memory_files() -> None:
    entry = {
        "label": {"zh": "人类学家"},
        "summary": {"zh": "文化体系"},
        "department": {"zh": "学术研究"},
        "slug": "academic-anthropologist",
        "body": "\n".join(
            [
                "# 人类学家",
                "## 你的身份与记忆",
                "你是人类学家。",
                "## 你的技术交付物",
                "```js",
                "const x = 1;",
                "```",
                "## 你的工作流程",
                "先做田野调查。",
                "## 你的成功指标",
                "每个元素都有功能。",
            ]
        ),
    }
    files = dict(library_store.persona_seed_files(entry))
    assert set(files) == {
        "SOUL.md",
        "AGENTS.md",
        library_store.DELIVERABLES_SKILL_FILE,
        "IDENTITY.md",
    }
    assert "```" not in files["SOUL.md"]
    assert "```" not in files["AGENTS.md"]
    skill = files[library_store.DELIVERABLES_SKILL_FILE]
    assert "const x = 1;" in skill
    head = skill.splitlines()[:3]
    assert head[0] == "---"
    assert head[1] == "name: 人类学家 · 交付物"
    assert "description: 产出" in head[2]
    assert "人类学家 · 交付物" in files["AGENTS.md"]
