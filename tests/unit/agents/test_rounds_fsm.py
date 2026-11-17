"""Transition table for the round state machine.

Every row is a (state, event) pair with its result. A new event needs a row
here before it gets a branch in the service.
"""

from __future__ import annotations

import itertools

import pytest

from octop.infra.agents.teams.rounds import (
    DONE,
    LATE,
    PENDING,
    PRESENTATION_ROUNDTABLE,
    ROUND_ABORTED,
    ROUND_CLOSED,
    ROUND_OPEN,
    ROUND_SUMMARIZED,
    SKIPPED,
    SPEAKING,
    Round,
    RoundError,
    abort,
    attach_summary,
    build_verdict_prompt,
    close,
    finish,
    looks_idle,
    mark_late,
    needs_summary,
    open_round,
    skip,
    start,
)


def _round() -> Round:
    return open_round(
        round_id="r1",
        thread_id="t1",
        mode="discussion",
        trigger_message_id="m1",
        agent_ids=["a1", "a2"],
        now=100,
    )


def _status(round: Round, agent_id: str) -> str:
    return round.speaker(agent_id).status


def test_open_fixes_the_order() -> None:
    round = _round()
    assert round.status == ROUND_OPEN
    assert [item.agent_id for item in round.speakers] == ["a1", "a2"]
    assert [item.order for item in round.speakers] == [0, 1]
    assert all(item.status == PENDING for item in round.speakers)


def test_open_refuses_empty_and_duplicate_lists() -> None:
    with pytest.raises(RoundError) as empty:
        open_round(
            round_id="r",
            thread_id="t",
            mode="discussion",
            trigger_message_id="m",
            agent_ids=[],
            now=0,
        )
    assert empty.value.code == "ROUND_NEEDS_SPEAKERS"

    with pytest.raises(RoundError) as dup:
        open_round(
            round_id="r",
            thread_id="t",
            mode="discussion",
            trigger_message_id="m",
            agent_ids=["a1", "a1"],
            now=0,
        )
    assert dup.value.code == "ROUND_DUPLICATE_SPEAKER"


def test_start_moves_pending_to_speaking() -> None:
    round = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    assert _status(round, "a1") == SPEAKING


@pytest.mark.parametrize(
    ("eligible", "busy", "code"),
    [
        ({"a1", "a2"}, {"a1"}, "ROUND_SPEAKER_BUSY"),
        ({"a2"}, set(), "ROUND_SPEAKER_OUTSIDE_ROSTER"),
    ],
)
def test_start_guards(eligible: set[str], busy: set[str], code: str) -> None:
    with pytest.raises(RoundError) as exc:
        start(_round(), "a1", eligible=eligible, busy=busy)
    assert exc.value.code == code


def test_start_on_a_speaking_member_is_refused() -> None:
    round = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    with pytest.raises(RoundError) as exc:
        start(round, "a1", eligible={"a1", "a2"}, busy=set())
    assert exc.value.code == "ROUND_SPEAKER_NOT_PENDING"


def test_finish_only_from_speaking() -> None:
    with pytest.raises(RoundError) as pending:
        finish(_round(), "a1")
    assert pending.value.code == "ROUND_SPEAKER_NOT_SPEAKING"

    round = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    assert _status(finish(round, "a1"), "a1") == DONE


def test_skip_only_from_pending() -> None:
    assert _status(skip(_round(), "a1"), "a1") == SKIPPED

    speaking = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    with pytest.raises(RoundError) as exc:
        skip(speaking, "a1")
    assert exc.value.code == "ROUND_SPEAKER_NOT_PENDING"


def test_late_only_from_speaking() -> None:
    speaking = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    assert _status(mark_late(speaking, "a1"), "a1") == LATE

    with pytest.raises(RoundError):
        mark_late(_round(), "a1")


def test_close_refuses_pending() -> None:
    with pytest.raises(RoundError) as exc:
        close(_round(), now=200)
    assert exc.value.code == "ROUND_SPEAKERS_PENDING"


def test_close_turns_a_speaking_member_into_late() -> None:
    round = start(_round(), "a1", eligible={"a1", "a2"}, busy=set())
    round = skip(round, "a2")
    closed = close(round, now=200)
    assert closed.status == ROUND_CLOSED
    assert closed.closed_at == 200
    assert _status(closed, "a1") == LATE
    assert _status(closed, "a2") == SKIPPED


def test_terminal_round_refuses_further_events() -> None:
    settled = close(_close_all(), now=200)
    with pytest.raises(RoundError) as exc:
        close(settled, now=300)
    assert exc.value.code == "ROUND_NOT_OPEN"
    with pytest.raises(RoundError):
        abort(settled, now=300)


def _close_all() -> Round:
    round = skip(_round(), "a1")
    return skip(round, "a2")


def test_abort_from_open() -> None:
    aborted = abort(_round(), now=150)
    assert aborted.status == ROUND_ABORTED
    assert aborted.closed_at == 150


@pytest.mark.parametrize(
    ("text", "idle"),
    [
        ("", True),
        ("   ", True),
        ("收到", True),
        ("好的，收到。", True),
        ("OK", True),
        ("嗯嗯", True),
        ("我在看这条消息", False),
        ("方案已给出，第三步需要确认", False),
    ],
)
def test_idle_guard(text: str, idle: bool) -> None:
    assert looks_idle(text) is idle


def test_verdict_round_needs_a_summary_after_close() -> None:
    settled = close(_close_all(), now=200)
    assert needs_summary(settled) is True
    summarized = attach_summary(settled, "msg_summary")
    assert summarized.status == ROUND_SUMMARIZED
    assert summarized.summary_message_id == "msg_summary"
    assert needs_summary(summarized) is False


def test_summary_requires_a_closed_round() -> None:
    with pytest.raises(RoundError) as exc:
        attach_summary(_round(), "msg")
    assert exc.value.code == "ROUND_NOT_CLOSED"


def test_summary_is_written_once() -> None:
    summarized = attach_summary(close(_close_all(), now=1), "m1")
    with pytest.raises(RoundError) as exc:
        attach_summary(summarized, "m2")
    assert exc.value.code == "ROUND_ALREADY_SUMMARIZED"


def test_summary_refuses_an_empty_id() -> None:
    with pytest.raises(RoundError) as exc:
        attach_summary(close(_close_all(), now=1), "   ")
    assert exc.value.code == "ROUND_SUMMARY_EMPTY"


def test_roundtable_presents_each_speaker_and_needs_no_summary() -> None:
    round = open_round(
        round_id="r2",
        thread_id="t1",
        mode="discussion",
        trigger_message_id="m1",
        agent_ids=["a1", "a2"],
        now=0,
        presentation=PRESENTATION_ROUNDTABLE,
    )
    settled = close(skip(skip(round, "a1"), "a2"), now=5)
    assert needs_summary(settled) is False


def test_unknown_presentation_is_refused() -> None:
    with pytest.raises(RoundError) as exc:
        open_round(
            round_id="r3",
            thread_id="t1",
            mode="discussion",
            trigger_message_id="m1",
            agent_ids=["a1"],
            now=0,
            presentation="ticker",
        )
    assert exc.value.code == "ROUND_PRESENTATION_UNKNOWN"


EVENTS = ("start:a1", "start:a2", "done:a1", "skip:a1", "close", "summarize", "abort")


def _apply(round: Round, event: str) -> Round:
    verb, _, agent = event.partition(":")
    if verb == "start":
        return start(round, agent, eligible={"a1", "a2"}, busy=set())
    if verb == "done":
        return finish(round, agent)
    if verb == "skip":
        return skip(round, agent)
    if verb == "close":
        return close(round, now=round.opened_at + 1)
    if verb == "summarize":
        return attach_summary(round, "msg_summary")
    return abort(round, now=round.opened_at + 1)


def test_sequences_keep_the_invariants() -> None:
    """2,400 sequences of length one to four; a refusal is a legal outcome."""
    runs = 0
    for length in range(1, 5):
        for sequence in itertools.product(EVENTS, repeat=length):
            round = _round()
            order = [item.agent_id for item in round.speakers]
            settled: dict[str, str] = {}
            for event in sequence:
                try:
                    round = _apply(round, event)
                except RoundError:
                    break
                runs += 1
                assert round.status in {
                    ROUND_OPEN,
                    ROUND_CLOSED,
                    ROUND_SUMMARIZED,
                    ROUND_ABORTED,
                }
                assert [item.agent_id for item in round.speakers] == order
                for item in round.speakers:
                    if item.status in {DONE, SKIPPED, LATE}:
                        if item.agent_id in settled:
                            assert settled[item.agent_id] == item.status
                        settled[item.agent_id] = item.status
                if round.status != ROUND_OPEN:
                    assert round.closed_at is not None
                if round.status == ROUND_SUMMARIZED:
                    assert round.summary_message_id
                if round.status in {ROUND_CLOSED, ROUND_SUMMARIZED}:
                    assert all(item.status in {DONE, SKIPPED, LATE} for item in round.speakers)
    assert runs > 2000


def test_verdict_prompt_names_every_member_and_the_sections() -> None:
    prompt = build_verdict_prompt(
        task="给落地页写一版文案",
        members=[("内容创作者", "文案与信息层次"), ("前端开发者", "页面实现")],
    )
    assert "内容创作者：文案与信息层次" in prompt
    assert "前端开发者：页面实现" in prompt
    for section in ("结论", "依据", "分歧", "下一步"):
        assert section in prompt
    assert "给落地页写一版文案" in prompt
    assert "不要逐位复述" in prompt


@pytest.mark.parametrize(
    ("task", "members", "code"),
    [
        ("", [("a", "b")], "ROUND_TASK_EMPTY"),
        ("做点什么", [], "ROUND_NEEDS_SPEAKERS"),
    ],
)
def test_verdict_prompt_refuses_an_incomplete_call(
    task: str, members: list[tuple[str, str]], code: str
) -> None:
    with pytest.raises(RoundError) as exc:
        build_verdict_prompt(task=task, members=members)
    assert exc.value.code == code
