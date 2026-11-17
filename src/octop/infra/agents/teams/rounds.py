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
ROUND_ABORTED = "aborted"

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
) -> Round:
    if not agent_ids:
        raise RoundError("ROUND_NEEDS_SPEAKERS")
    if len(set(agent_ids)) != len(agent_ids):
        raise RoundError("ROUND_DUPLICATE_SPEAKER")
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
