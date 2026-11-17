"""Saved team drafts against a migrated SQLite.

The rules that matter here are the ones a user notices: saving the same name
twice must not stack copies, an empty roster must not be storable, and lists
come back newest first.
"""

from __future__ import annotations

import pytest

from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.user_team_template import (
    MAX_DRAFTS,
    DraftInvalid,
    UserTeamTemplateRepo,
)

USER = 7
ROLES = [
    {"slug": "software-architect", "label": "架构师", "duty": "定边界"},
    {"slug": "frontend-developer", "label": "前端", "duty": "实现"},
]


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    return pool


def test_save_returns_the_roles_in_order(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    saved = repo.save(USER, name="评审团", reason="定架构", roles=ROLES)
    assert [role["slug"] for role in saved.to_api()["roles"]] == [
        "software-architect",
        "frontend-developer",
    ]
    assert saved.to_api()["size"] == 2


def test_saving_the_same_name_replaces_it(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    first = repo.save(USER, name="评审团", reason="定架构", roles=ROLES)
    second = repo.save(
        USER,
        name="评审团",
        reason="改成性能评审",
        roles=[ROLES[1], {"slug": "security-engineer", "label": "安全"}],
    )
    assert second.template_id == first.template_id
    assert [role["slug"] for role in second.roles] == [
        "frontend-developer",
        "security-engineer",
    ]
    assert len(repo.list_for_user(USER)) == 1


def test_a_single_role_is_not_a_team(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    with pytest.raises(DraftInvalid):
        repo.save(USER, name="一个人", reason="", roles=ROLES[:1])


def test_duplicate_roles_collapse(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    saved = repo.save(USER, name="重复", reason="", roles=[ROLES[0], ROLES[0], ROLES[1]])
    assert [role["slug"] for role in saved.roles] == ["software-architect", "frontend-developer"]


def test_drafts_are_per_user(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    repo.save(USER, name="我的团", reason="", roles=ROLES)
    assert repo.list_for_user(USER + 1) == []


def test_shelf_is_bounded(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    for index in range(MAX_DRAFTS):
        repo.save(USER, name=f"团 {index}", reason="", roles=ROLES)
    with pytest.raises(DraftInvalid):
        repo.save(USER, name="多一个", reason="", roles=ROLES)


def test_delete_only_touches_the_owner(pool: SqlitePool) -> None:
    repo = UserTeamTemplateRepo(pool)
    saved = repo.save(USER, name="我的团", reason="", roles=ROLES)
    assert repo.delete(USER + 1, saved.template_id) is False
    assert repo.delete(USER, saved.template_id) is True
    assert repo.list_for_user(USER) == []
