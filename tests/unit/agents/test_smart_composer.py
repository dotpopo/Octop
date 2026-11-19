"""The smart composer: the model chooses from the whole library.

The keyword table knows eleven intents. The library holds three hundred roles.
The smart path is what the user asks for when the table cannot help.
"""

from __future__ import annotations

import pytest

from octop.infra.agents.experts import library_store
from octop.infra.agents.teams.smart_composer import (
    candidate_lines,
    library_candidates,
)
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    library_store.seed_library(pool)
    return pool


def test_the_library_total_is_the_library_size(pool: SqlitePool) -> None:
    candidates, total = library_candidates(pool, "爬虫")
    assert total == 317
    assert candidates


def test_an_exact_match_comes_first(pool: SqlitePool) -> None:
    """A role whose name matches the query beats the department spread."""
    candidates, _ = library_candidates(pool, "数据库优化")
    slugs = [item["slug"] for item in candidates]
    assert "engineering-database-optimizer" in slugs
    assert slugs.index("engineering-database-optimizer") == 0


def test_a_phrase_widens_to_its_parts(pool: SqlitePool) -> None:
    """The search needs every token to hit, so a phrase matches nothing."""
    candidates, _ = library_candidates(pool, "做海报 营销")
    labels = {item["label"] for item in candidates}
    assert any("海报" in label or "营销" in label for label in labels)


def test_an_unknown_query_still_offers_the_whole_library(pool: SqlitePool) -> None:
    candidates, total = library_candidates(pool, "zzz不存在的词")
    assert candidates
    assert total == 317


def test_the_candidates_span_departments(pool: SqlitePool) -> None:
    """A candidate list from one department cannot cover anything."""
    candidates, _ = library_candidates(pool, "zzz不存在的词")
    departments = {item["department"] for item in candidates}
    assert len(departments) > 3


def test_candidate_lines_carry_the_id_the_model_must_return(pool: SqlitePool) -> None:
    candidates, _ = library_candidates(pool, "数据库优化")
    text = candidate_lines(candidates)
    assert candidates[0]["entry_id"] in text
    assert candidates[0]["label"] in text
