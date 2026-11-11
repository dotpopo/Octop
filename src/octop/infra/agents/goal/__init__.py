"""Session-scoped goal domain for the /goal command."""

from __future__ import annotations

from octop.infra.agents.goal.store import GoalStore
from octop.infra.agents.goal.types import (
    DEFAULT_MAX_ROUNDS,
    MAX_ROUNDS_CAP,
    PHASE_ACTIVE,
    PHASE_BLOCKED,
    PHASE_COMPLETE,
    PHASE_PAUSED,
    GoalState,
    GoalVerdict,
)

__all__ = [
    "DEFAULT_MAX_ROUNDS",
    "MAX_ROUNDS_CAP",
    "PHASE_ACTIVE",
    "PHASE_BLOCKED",
    "PHASE_COMPLETE",
    "PHASE_PAUSED",
    "GoalState",
    "GoalStore",
    "GoalVerdict",
]
