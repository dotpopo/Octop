"""Exhaustive event sequences over the roster.

The table test pins each single step. This one pins every sequence up to a
length, so an illegal combination has nowhere to hide: 780 runs over the
alphabet below, with three invariants checked after every step.

It is a model check without a model checker: the state space is small enough
to enumerate, so no external tool has to agree with the code.
"""

from __future__ import annotations

import itertools

import pytest

from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.thread_members import RosterFull, ThreadMemberRepo

THREAD = "thr_sequences"
CAP = 2
ALPHABET = ("summon:a1", "summon:a2", "summon:a3", "remove:a1", "pin:a1")
MAX_LEN = 4


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    db = SqlitePool(tmp_path / "octop.db")
    run_migrations(db)
    return db


def _apply(repo: ThreadMemberRepo, event: str) -> None:
    verb, agent = event.split(":")
    if verb == "summon":
        try:
            repo.summon(THREAD, agent, max_active=CAP)
        except RosterFull:
            assert repo.count_active(THREAD) == CAP
    elif verb == "remove":
        repo.remove(THREAD, agent)
    elif verb == "pin":
        repo.set_pinned(THREAD, agent, True)
    else:  # pragma: no cover - guards a typo in the alphabet
        raise AssertionError(event)


def _assert_invariants(repo: ThreadMemberRepo, first_seen: dict[str, str]) -> None:
    active = repo.list_for_thread(THREAD)
    assert len({member.agent_id for member in active}) == len(active)
    assert repo.count_active(THREAD) <= CAP
    for member in active:
        if member.agent_id in first_seen:
            assert member.member_id == first_seen[member.agent_id]
    pinned = [member for member in active if member.pinned_at is not None]
    assert all(member.status == "active" for member in pinned)


def test_every_sequence_keeps_the_invariants(pool: SqlitePool) -> None:
    repo = ThreadMemberRepo(pool)
    runs = 0
    for length in range(1, MAX_LEN + 1):
        for sequence in itertools.product(ALPHABET, repeat=length):
            with pool.connect() as conn:
                conn.execute("DELETE FROM thread_members")
            first_seen: dict[str, str] = {}
            for event in sequence:
                _apply(repo, event)
                for member in repo.list_for_thread(THREAD, include_removed=True):
                    first_seen.setdefault(member.agent_id, member.member_id)
                _assert_invariants(repo, first_seen)
            runs += 1
    assert runs == sum(len(ALPHABET) ** n for n in range(1, MAX_LEN + 1))
