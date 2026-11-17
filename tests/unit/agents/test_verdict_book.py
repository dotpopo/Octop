"""The verdict book: one answer per round, not one per member.

The failure this prevents is visible in the product: four experts, four host
wrap-ups, no single conclusion. The tests pin the sequence — dispatch, answers,
completion, one prompt — and the cases where a round must be abandoned instead
of producing a verdict over half the team.
"""

from __future__ import annotations

import time

from octop.infra.agents.teams.rounds import VERDICT_SECTIONS
from octop.infra.agents.teams.verdict import MAX_AGE_SECONDS, VerdictBook

ROOM = "thr_room"


def _dispatch(book: VerdictBook, member: str, *, task: str = "评审这份架构", name: str = "") -> None:
    book.note_dispatch(
        ROOM,
        member_id=member,
        name=name or member,
        task=task,
        user_id=9,
        host_id="host",
    )


def test_a_round_needs_every_dispatched_member() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    _dispatch(book, "sec")
    assert book.note_answer(ROOM, "arch", "边界太模糊") is False
    assert book.pending(ROOM) == ["sec"]
    assert book.note_answer(ROOM, "sec", "有两处越权") is True


def test_the_prompt_carries_every_answer_and_the_fixed_sections() -> None:
    book = VerdictBook()
    _dispatch(book, "arch", name="架构师")
    _dispatch(book, "sec", name="安全")
    book.note_answer(ROOM, "arch", "边界太模糊")
    book.note_answer(ROOM, "sec", "有两处越权")
    prompt = book.build_prompt(ROOM)
    assert prompt is not None
    for section in VERDICT_SECTIONS:
        assert section in prompt
    assert "边界太模糊" in prompt
    assert "有两处越权" in prompt
    assert "### 架构师" in prompt
    assert "评审这份架构" in prompt


def test_the_prompt_can_answer_the_users_own_question() -> None:
    """The stored task is the host's paraphrase for one member; the verdict
    should be about what the user asked."""
    book = VerdictBook()
    _dispatch(book, "arch", task="从架构角度说说该先补什么")
    book.note_answer(ROOM, "arch", "先补鉴权")
    prompt = book.build_prompt(ROOM, task="这个登录页上线前最该补什么？")
    assert prompt is not None
    assert "这个登录页上线前最该补什么？" in prompt
    assert "从架构角度说说该先补什么" not in prompt


def test_a_prompt_is_only_built_once() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    book.note_answer(ROOM, "arch", "可以")
    assert book.build_prompt(ROOM) is not None
    assert book.build_prompt(ROOM) is None
    assert book.tracks(ROOM) is False


def test_an_incomplete_round_has_no_prompt() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    _dispatch(book, "sec")
    book.note_answer(ROOM, "arch", "可以")
    assert book.build_prompt(ROOM) is None
    assert book.tracks(ROOM) is True


def test_an_answer_from_an_undispatched_agent_is_ignored() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    assert book.note_answer(ROOM, "stranger", "插一句") is False
    assert book.pending(ROOM) == ["arch"]


def test_a_finished_round_restarts_on_a_new_task() -> None:
    book = VerdictBook()
    _dispatch(book, "arch", task="评审架构")
    book.note_answer(ROOM, "arch", "可以")
    book.build_prompt(ROOM)
    _dispatch(book, "arch", task="写上线计划")
    assert book.pending(ROOM) == ["arch"]
    book.note_answer(ROOM, "arch", "周五上线")
    prompt = book.build_prompt(ROOM)
    assert prompt is not None
    assert "写上线计划" in prompt
    assert "评审架构" not in prompt


def test_a_new_task_before_any_answer_starts_over() -> None:
    book = VerdictBook()
    _dispatch(book, "arch", task="评审架构")
    _dispatch(book, "sec", task="写上线计划")
    assert book.pending(ROOM) == ["sec"]


def test_redispatching_the_same_member_twice_keeps_one_speaker() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    _dispatch(book, "arch")
    book.note_answer(ROOM, "arch", "可以")
    prompt = book.build_prompt(ROOM)
    assert prompt is not None
    assert prompt.count("### arch") == 1


def test_a_stale_round_is_abandoned(monkeypatch) -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    round_ = book.peek(ROOM)
    assert round_ is not None
    round_.updated_at = time.time() - MAX_AGE_SECONDS - 1
    assert book.tracks(ROOM) is False
    assert book.note_answer(ROOM, "arch", "迟到的答案") is False


def test_other_rooms_are_independent() -> None:
    book = VerdictBook()
    _dispatch(book, "arch")
    book.note_dispatch(
        "thr_other",
        member_id="pm",
        name="pm",
        task="排期",
        user_id=9,
        host_id="host",
    )
    book.note_answer("thr_other", "pm", "两周")
    assert book.ready("thr_other") is True
    assert book.ready(ROOM) is False
