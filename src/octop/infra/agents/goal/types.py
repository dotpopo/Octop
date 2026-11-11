"""Goal state and verdict value objects.

A goal belongs to exactly one thread (session). The state is durable and lives
on the ``threads`` row, so it survives restarts and is visible to every client
subscribed to that thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PHASE_ACTIVE = "active"
PHASE_PAUSED = "paused"
PHASE_BLOCKED = "blocked"
PHASE_COMPLETE = "complete"

VALID_PHASES = (PHASE_ACTIVE, PHASE_PAUSED, PHASE_BLOCKED, PHASE_COMPLETE)

DEFAULT_MAX_ROUNDS = 20
MAX_ROUNDS_CAP = 100
MAX_OBJECTIVE_CHARS = 4000


@dataclass(frozen=True)
class GoalState:
    thread_id: str
    objective: str
    phase: str
    rounds: int
    max_rounds: int
    revision: int
    updated_at: int
    remaining: str = ""
    last_reason: str = ""

    @property
    def active(self) -> bool:
        return self.phase == PHASE_ACTIVE

    @property
    def budget_left(self) -> int:
        return max(0, self.max_rounds - self.rounds)

    def as_dict(self) -> dict[str, Any]:
        """Shape consumed by the dashboard GoalBar and ``goal.updated`` frames."""
        return {
            "objective": self.objective,
            "phase": self.phase,
            "rounds": self.rounds,
            "max_rounds": self.max_rounds,
            "revision": self.revision,
            "updated_at": self.updated_at,
            "remaining": self.remaining,
            "last_reason": self.last_reason,
        }


@dataclass(frozen=True)
class GoalVerdict:
    """Result of an independent completion check.

    Only the judge may produce ``done=True``; the executing agent can only
    request completion. A judge error yields ``done=False`` so the goal stays
    open rather than being marked complete by accident.
    """

    done: bool
    reason: str = ""
    remaining: str = ""
    available: bool = True
