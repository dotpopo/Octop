"""Room mode and round storage against a migrated SQLite.

The rules are covered in ``tests/unit/agents/test_rounds_fsm.py``; this file
covers what only the database can break: the default, the single-open index,
and the acknowledgement being written once.
"""

from __future__ import annotations

import pytest

from octop.infra.agents.teams.rounds import (
    abort,
    attach_summary,
    close,
    needs_summary,
    open_round,
    skip,
)
from octop.infra.db.migrate import run_migrations
from octop.infra.db.pool import SqlitePool
from octop.infra.db.repos.room_round import RoomRoundRepo, RoundAlreadyOpen
from octop.infra.db.repos.thread_room_state import (
    MODE_DISCUSSION,
    MODE_DISPATCH,
    RoomStateRepo,
)

THREAD = "thr_room"


@pytest.fixture
def pool(tmp_path) -> SqlitePool:
    pool = SqlitePool(tmp_path / "octop.db")
    run_migrations(pool)
    return pool


def test_mode_defaults_to_dispatch_without_a_row(pool: SqlitePool) -> None:
    state = RoomStateRepo(pool).get(THREAD)
    assert state.mode == MODE_DISPATCH
    assert state.team_ack_at is None


def test_mode_switch_is_idempotent(pool: SqlitePool) -> None:
    repo = RoomStateRepo(pool)
    repo.set_mode(THREAD, MODE_DISCUSSION)
    switched = repo.set_mode(THREAD, MODE_DISCUSSION)
    assert switched.mode == MODE_DISCUSSION
    assert repo.set_mode(THREAD, MODE_DISPATCH).mode == MODE_DISPATCH


def test_mode_rejects_an_unknown_value(pool: SqlitePool) -> None:
    with pytest.raises(ValueError):
        RoomStateRepo(pool).set_mode(THREAD, "roundtable")


def test_acknowledgement_keeps_the_first_timestamp(pool: SqlitePool) -> None:
    repo = RoomStateRepo(pool)
    first = repo.ack_team(THREAD)
    second = repo.ack_team(THREAD)
    assert first.team_ack_at is not None
    assert second.team_ack_at == first.team_ack_at


def test_acknowledgement_keeps_the_existing_mode(pool: SqlitePool) -> None:
    repo = RoomStateRepo(pool)
    repo.set_mode(THREAD, MODE_DISCUSSION)
    assert repo.ack_team(THREAD).mode == MODE_DISCUSSION


def _round(thread_id: str = THREAD, round_id: str = "r1"):
    return open_round(
        round_id=round_id,
        thread_id=thread_id,
        mode=MODE_DISCUSSION,
        trigger_message_id="m1",
        agent_ids=["a1", "a2"],
        now=100,
    )


def test_a_second_open_round_is_refused(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    repo.open(_round())
    with pytest.raises(RoundAlreadyOpen):
        repo.open(_round(round_id="r2"))


def test_a_closed_round_frees_the_thread(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    round = repo.open(_round())
    round = skip(skip(round, "a1"), "a2")
    repo.save(close(round, now=200))
    assert repo.get_open(THREAD) is None
    assert repo.open(_round(round_id="r2")).round_id == "r2"


def test_speaker_progress_survives_a_reload(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    round = repo.open(_round())
    round = skip(round, "a1")
    repo.save(round)
    reloaded = repo.get("r1")
    assert reloaded is not None
    assert [item.status for item in reloaded.speakers] == ["skipped", "pending"]


def test_abort_frees_the_thread_and_stamps_closed_at(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    round = repo.open(_round())
    repo.save(abort(round, now=300))
    reloaded = repo.get("r1")
    assert reloaded is not None
    assert (reloaded.status, reloaded.closed_at) == ("aborted", 300)


def test_close_stale_clears_a_crashed_round(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    repo.open(_round())
    assert repo.close_stale(THREAD) == 1
    assert repo.get_open(THREAD) is None


def test_presentation_defaults_to_verdict(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    repo.open(_round())
    loaded = repo.get("r1")
    assert loaded is not None
    assert loaded.presentation == "verdict"


def test_a_closed_round_is_incomplete_until_the_summary_lands(pool: SqlitePool) -> None:
    repo = RoomRoundRepo(pool)
    round = repo.open(_round())
    round = skip(skip(round, "a1"), "a2")
    repo.save(close(round, now=200))

    loaded = repo.get("r1")
    assert loaded is not None
    assert needs_summary(loaded) is True

    repo.save(attach_summary(loaded, "msg_summary"))
    done = repo.get("r1")
    assert done is not None
    assert (done.status, done.summary_message_id) == ("summarized", "msg_summary")
    assert needs_summary(done) is False
