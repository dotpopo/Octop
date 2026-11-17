"""Round state for a discussion answer.

``open`` fixes the speaker order at trigger time and never reshuffles it.
Each speaker runs ``pending -> speaking -> done``, or ``pending -> skipped``
when the idle guard or a busy agent drops it. A speaker still generating
when the round closes is recorded as ``late``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

PENDING = "pending"
SPEAKING = "speaking"
DONE = "done"
SKIPPED = "skipped"
LATE = "late"

ROUND_OPEN = "open"
ROUND_CLOSED = "closed"
ROUND_SUMMARIZED = "summarized"
ROUND_ABORTED = "aborted"

PRESENTATION_VERDICT = "verdict"
PRESENTATION_ROUNDTABLE = "roundtable"
PRESENTATIONS = frozenset({PRESENTATION_VERDICT, PRESENTATION_ROUNDTABLE})

MODE_DISPATCH = "dispatch"
MODE_DISCUSSION = "discussion"

TERMINAL_SPEAKER = frozenset({DONE, SKIPPED, LATE})

ACK_WORDS = frozenset(
    {
        "收到",
        "好的",
        "好",
        "明白",
        "了解",
        "嗯",
        "可以",
        "没问题",
        "是的",
        "对的",
        "ok",
        "okay",
        "sure",
        "noted",
        "ack",
        "roger",
    }
)


class RoundError(Exception):
    """A transition the table refuses. ``code`` maps to an API error."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class Speaker:
    agent_id: str
    order: int
    status: str = PENDING

    def to_json(self) -> dict[str, object]:
        return {"agent_id": self.agent_id, "order": self.order, "status": self.status}

    @classmethod
    def from_json(cls, raw: dict[str, object]) -> Speaker:
        return cls(
            agent_id=str(raw["agent_id"]),
            order=int(raw["order"]),
            status=str(raw["status"]),
        )


@dataclass(frozen=True)
class Round:
    round_id: str
    thread_id: str
    mode: str
    trigger_message_id: str
    speakers: tuple[Speaker, ...]
    status: str
    opened_at: int
    closed_at: int | None = None
    presentation: str = PRESENTATION_VERDICT
    summary_message_id: str | None = None

    def speaker(self, agent_id: str) -> Speaker:
        for item in self.speakers:
            if item.agent_id == agent_id:
                return item
        raise RoundError("ROUND_SPEAKER_UNKNOWN", agent_id)

    def with_speaker(self, agent_id: str, status: str) -> Round:
        updated = tuple(
            replace(item, status=status) if item.agent_id == agent_id else item
            for item in self.speakers
        )
        return replace(self, speakers=updated)

    def all_settled(self) -> bool:
        return all(item.status in TERMINAL_SPEAKER for item in self.speakers)

    def to_json(self) -> dict[str, object]:
        return {
            "round_id": self.round_id,
            "thread_id": self.thread_id,
            "mode": self.mode,
            "trigger_message_id": self.trigger_message_id,
            "speakers": [item.to_json() for item in self.speakers],
            "status": self.status,
            "opened_at": self.opened_at,
            "closed_at": self.closed_at,
        }


def open_round(
    *,
    round_id: str,
    thread_id: str,
    mode: str,
    trigger_message_id: str,
    agent_ids: list[str],
    now: int,
    presentation: str = PRESENTATION_VERDICT,
) -> Round:
    if not agent_ids:
        raise RoundError("ROUND_NEEDS_SPEAKERS")
    if len(set(agent_ids)) != len(agent_ids):
        raise RoundError("ROUND_DUPLICATE_SPEAKER")
    if presentation not in PRESENTATIONS:
        raise RoundError("ROUND_PRESENTATION_UNKNOWN", presentation)
    speakers = tuple(
        Speaker(agent_id=agent_id, order=index) for index, agent_id in enumerate(agent_ids)
    )
    return Round(
        round_id=round_id,
        thread_id=thread_id,
        mode=mode,
        trigger_message_id=trigger_message_id,
        speakers=speakers,
        status=ROUND_OPEN,
        opened_at=now,
        presentation=presentation,
    )


def _require_open(round: Round) -> None:
    if round.status != ROUND_OPEN:
        raise RoundError("ROUND_NOT_OPEN", round.status)


def start(round: Round, agent_id: str, *, eligible: set[str], busy: set[str]) -> Round:
    _require_open(round)
    speaker = round.speaker(agent_id)
    if speaker.status != PENDING:
        raise RoundError("ROUND_SPEAKER_NOT_PENDING", speaker.status)
    if agent_id not in eligible:
        raise RoundError("ROUND_SPEAKER_OUTSIDE_ROSTER")
    if agent_id in busy:
        raise RoundError("ROUND_SPEAKER_BUSY")
    return round.with_speaker(agent_id, SPEAKING)


def finish(round: Round, agent_id: str) -> Round:
    speaker = round.speaker(agent_id)
    if speaker.status != SPEAKING:
        raise RoundError("ROUND_SPEAKER_NOT_SPEAKING", speaker.status)
    return round.with_speaker(agent_id, DONE)


def skip(round: Round, agent_id: str) -> Round:
    speaker = round.speaker(agent_id)
    if speaker.status != PENDING:
        raise RoundError("ROUND_SPEAKER_NOT_PENDING", speaker.status)
    return round.with_speaker(agent_id, SKIPPED)


def mark_late(round: Round, agent_id: str) -> Round:
    speaker = round.speaker(agent_id)
    if speaker.status != SPEAKING:
        raise RoundError("ROUND_SPEAKER_NOT_SPEAKING", speaker.status)
    return round.with_speaker(agent_id, LATE)


def close(round: Round, now: int) -> Round:
    """Close once nobody is still waiting. A speaker mid-answer becomes late."""
    _require_open(round)
    if any(item.status == PENDING for item in round.speakers):
        raise RoundError("ROUND_SPEAKERS_PENDING")
    speakers = tuple(
        replace(item, status=LATE) if item.status == SPEAKING else item for item in round.speakers
    )
    return replace(round, speakers=speakers, status=ROUND_CLOSED, closed_at=now)


def attach_summary(round: Round, message_id: str) -> Round:
    """The lead's single verdict. Without it the round is not complete."""
    if round.summary_message_id:
        raise RoundError("ROUND_ALREADY_SUMMARIZED")
    if round.status != ROUND_CLOSED:
        raise RoundError("ROUND_NOT_CLOSED", round.status)
    if not message_id.strip():
        raise RoundError("ROUND_SUMMARY_EMPTY")
    return replace(
        round,
        status=ROUND_SUMMARIZED,
        summary_message_id=message_id.strip(),
    )


def needs_summary(round: Round) -> bool:
    return (
        round.presentation == PRESENTATION_VERDICT
        and round.status == ROUND_CLOSED
        and not round.summary_message_id
    )


def abort(round: Round, now: int) -> Round:
    _require_open(round)
    return replace(round, status=ROUND_ABORTED, closed_at=now)


def looks_idle(text: str) -> bool:
    """True when a reply carries no content: empty, or only acknowledgements."""
    body = "".join(char for char in text if char.isalnum())
    if not body:
        return True
    lowered = body.lower()
    if lowered in ACK_WORDS:
        return True
    return all(token in ACK_WORDS for token in _split_ack(lowered))


def _split_ack(body: str) -> list[str]:
    remaining = body
    parts: list[str] = []
    while remaining:
        for word in sorted(ACK_WORDS, key=len, reverse=True):
            if remaining.startswith(word):
                parts.append(word)
                remaining = remaining[len(word) :]
                break
        else:
            return [remaining]
    return parts

VERDICT_SECTIONS = ("结论", "依据", "分歧", "下一步")


def verdict_requirements() -> str:
    """The numbered brief both verdict prompts share.

    One writer, two readers: the room asks members to think this way while they
    answer, and the collector asks the host to summarise completed answers the
    same way. Two hand-copied lists drift apart within a week.
    """
    sections = " / ".join(VERDICT_SECTIONS)
    return (
        "1. 只输出一条结论，不要逐位复述。\n"
        f"2. 结构固定为 {sections}，四段各占一行，标题写在行首。\n"
        "3. 「依据」要写明是哪位成员提出的，指到具体判断，不写空话。\n"
        "4. 「分歧」写未达成一致的点与各自理由；没有分歧就写「无」。\n"
        "5. 「下一步」给一个可立即执行的动作。"
    )


def build_verdict_prompt(*, task: str, members: list[tuple[str, str]]) -> str:
    """The lead's instruction for one team answer.

    One call, several viewpoints, one verdict. Members are named so the
    evidence section can say who raised what; they are not asked to speak in
    turn, because assembling five replies is the reader's work.
    """
    text = (task or "").strip()
    if not text:
        raise RoundError("ROUND_TASK_EMPTY")
    if not members:
        raise RoundError("ROUND_NEEDS_SPEAKERS")
    roster = "\n".join(f"- {name}：{duty}" for name, duty in members)
    return (
        f"本轮是团队会诊。成员：\n{roster}\n\n"
        "要求：站在每位成员的专业视角审查这件事。\n"
        f"{verdict_requirements()}\n\n"
        f"任务：{text}"
    )
