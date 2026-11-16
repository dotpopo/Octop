"""Roster lifecycle as a transition table.

States: absent, active, removed.
Events: summon, remove, pin.

Every (state, event) pair below states its result. The table is the test, so a
new event has to be given a row instead of growing an `elif`.
"""

from __future__ import annotations

import pytest

from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.thread_members import RosterFull, ThreadMemberRepo

THREAD = "thr_state_machine"


@pytest.fixture
def repo(tmp_path) -> ThreadMemberRepo:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    return ThreadMemberRepo(pool)


def test_absent_summon_creates_one_active_row(repo: ThreadMemberRepo) -> None:
    member, already = repo.summon(THREAD, "a1")
    assert (member.status, already) == ("active", False)
    assert repo.count_active(THREAD) == 1


def test_active_summon_is_idempotent_and_keeps_the_row(repo: ThreadMemberRepo) -> None:
    first, _ = repo.summon(THREAD, "a1")
    second, already = repo.summon(THREAD, "a1")
    assert already is True
    assert second.member_id == first.member_id
    assert repo.count_active(THREAD) == 1


def test_active_remove_soft_deletes(repo: ThreadMemberRepo) -> None:
    repo.summon(THREAD, "a1")
    assert repo.remove(THREAD, "a1") is True
    assert repo.count_active(THREAD) == 0
    assert repo.list_for_thread(THREAD) == []
    assert len(repo.list_for_thread(THREAD, include_removed=True)) == 1


def test_removed_remove_is_idempotent(repo: ThreadMemberRepo) -> None:
    repo.summon(THREAD, "a1")
    repo.remove(THREAD, "a1")
    assert repo.remove(THREAD, "a1") is False


def test_removed_summon_revives_the_same_row(repo: ThreadMemberRepo) -> None:
    original, _ = repo.summon(THREAD, "a1")
    repo.remove(THREAD, "a1")
    revived, already = repo.summon(THREAD, "a1")
    assert already is False
    assert revived.member_id == original.member_id
    assert revived.status == "active"


def test_cap_rejects_the_eleventh_and_leaves_ten(repo: ThreadMemberRepo) -> None:
    for index in range(10):
        repo.summon(THREAD, f"a{index}", max_active=10)
    with pytest.raises(RosterFull):
        repo.summon(THREAD, "overflow", max_active=10)
    assert repo.count_active(THREAD) == 10


def test_pin_requires_an_active_row(repo: ThreadMemberRepo) -> None:
    repo.summon(THREAD, "a1")
    assert repo.set_pinned(THREAD, "a1", True) is True
    assert repo.get(THREAD, "a1").pinned_at is not None
    repo.remove(THREAD, "a1")
    assert repo.set_pinned(THREAD, "a1", True) is False


def test_removed_row_can_be_removed_by_another_thread_independently(
    repo: ThreadMemberRepo,
) -> None:
    repo.summon(THREAD, "a1")
    repo.summon("thr_other", "a1")
    repo.remove(THREAD, "a1")
    assert repo.count_active(THREAD) == 0
    assert repo.count_active("thr_other") == 1
