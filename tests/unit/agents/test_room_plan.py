"""The room's plan: who works in what order, and what each hands over.

The plan is stored as agent ids so a renamed member still shows up under its
current name when the plan is rendered for the agent.
"""

from __future__ import annotations

import pytest

from octop.infra.agents.teams.service import TeamService
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.thread_room_plan import RoomPlanRepo

THREAD = "thr_1"


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    return pool


@pytest.fixture
def service(pool: SqlitePool) -> TeamService:
    class _Repos:
        def __init__(self, db):
            self.db = db
            self.agent_repo = _Agents()

    class _Agents:
        def get(self, agent_id: str):
            names = {"AGT_A": "架构师", "AGT_B": "安全工程师"}
            if agent_id in names:
                return type("Row", (), {"name": names[agent_id]})()
            return None

    return TeamService(repos=_Repos(pool))  # type: ignore[arg-type]


def test_the_plan_round_trips(pool: SqlitePool) -> None:
    repo = RoomPlanRepo(pool)
    assert repo.get(THREAD) is None
    repo.set_plan(
        THREAD,
        template_id="arch-review",
        plan={"order": ["AGT_A", "AGT_B"], "handoffs": []},
    )
    stored = repo.get(THREAD)
    assert stored is not None
    assert stored.template_id == "arch-review"
    assert "AGT_A" in stored.plan_text


def test_a_second_plan_replaces_the_first(pool: SqlitePool) -> None:
    repo = RoomPlanRepo(pool)
    repo.set_plan(THREAD, template_id="a", plan={"order": ["AGT_A"], "handoffs": []})
    repo.set_plan(THREAD, template_id="b", plan={"order": ["AGT_B"], "handoffs": []})
    stored = repo.get(THREAD)
    assert stored is not None
    assert stored.template_id == "b"
    assert "AGT_B" in stored.plan_text


def test_an_empty_plan_clears_it(pool: SqlitePool) -> None:
    repo = RoomPlanRepo(pool)
    repo.set_plan(THREAD, template_id="a", plan={"order": ["AGT_A"], "handoffs": []})
    repo.set_plan(THREAD, template_id="", plan=None)
    assert repo.get(THREAD) is None


def test_the_plan_renders_with_live_names(service: TeamService) -> None:
    from octop.infra.db.pool import SqlitePool as _Pool  # noqa: F401

    class _Repos:
        def __init__(self, db):
            self.db = db
            self.agent_repo = service._repos.agent_repo  # type: ignore[attr-defined]

    svc = TeamService(repos=_Repos(service._repos.db))  # type: ignore[arg-type]
    RoomPlanRepo(svc._repos.db).set_plan(
        THREAD,
        template_id="arch-review",
        plan={
            "order": ["AGT_A", "AGT_B"],
            "handoffs": [{"from": "AGT_A", "to": "AGT_B", "artifact": "架构决策"}],
        },
    )
    text = svc.room_plan_for(THREAD)
    assert "架构师 → 安全工程师" in text
    assert "架构决策" in text
    assert "AGT_A" not in text


def test_a_room_without_a_plan_has_none(service: TeamService) -> None:
    assert service.room_plan_for(THREAD) == ""
    assert service.room_plan_for(None) == ""


def test_the_leader_is_kept_and_rendered(pool: SqlitePool, service: TeamService) -> None:
    RoomPlanRepo(pool).set_plan(
        THREAD,
        template_id="arch-review",
        plan={
            "order": ["AGT_A", "AGT_B"],
            "handoffs": [{"from": "AGT_A", "to": "AGT_B", "artifact": "架构决策"}],
            "leader": "AGT_B",
        },
        leader_agent_id="AGT_B",
    )
    assert service.room_leader_for(THREAD) == "AGT_B"
    text = service.room_plan_for(THREAD)
    assert "主理人：安全工程师" in text
    assert "由他汇总大家的产出" in text


def test_a_room_without_a_leader_has_none(service: TeamService) -> None:
    assert service.room_leader_for(THREAD) == ""
    assert service.room_leader_for(None) == ""
