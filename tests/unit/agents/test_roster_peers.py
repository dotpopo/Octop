"""The roster is what makes a summoned expert reachable.

A summon that only writes ``thread_members`` changes nothing about who answers:
the agent still sees every expert the user owns. The allowlist is what turns
the roster into the set of peers this conversation may call.
"""

from __future__ import annotations

import pytest

from octop.infra.agents.teams.service import TeamService
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.thread_members import ThreadMemberRepo

THREAD = "thr_1"
OTHER = "thr_2"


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

    return TeamService(repos=_Repos(pool))  # type: ignore[arg-type]


def test_the_roster_becomes_the_peer_allowlist(pool: SqlitePool, service: TeamService) -> None:
    repo = ThreadMemberRepo(pool)
    repo.summon(THREAD, "AGT_A")
    repo.summon(THREAD, "AGT_B")
    assert service.peer_allowlist_for(THREAD) == ["AGT_A", "AGT_B"]


def test_a_removed_member_drops_out(pool: SqlitePool, service: TeamService) -> None:
    repo = ThreadMemberRepo(pool)
    repo.summon(THREAD, "AGT_A")
    repo.summon(THREAD, "AGT_B")
    repo.remove(THREAD, "AGT_A")
    assert service.peer_allowlist_for(THREAD) == ["AGT_B"]


def test_the_allowlist_is_per_conversation(pool: SqlitePool, service: TeamService) -> None:
    repo = ThreadMemberRepo(pool)
    repo.summon(THREAD, "AGT_A")
    repo.summon(OTHER, "AGT_Z")
    assert service.peer_allowlist_for(THREAD) == ["AGT_A"]
    assert service.peer_allowlist_for(OTHER) == ["AGT_Z"]


def test_an_empty_roster_allows_nobody(pool: SqlitePool, service: TeamService) -> None:
    assert service.peer_allowlist_for(THREAD) == []
    assert service.peer_allowlist_for(None) == []
