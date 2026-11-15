"""Session-scoped goal domain for the /goal command."""

from __future__ import annotations

from octop.infra.agents.goal.gate import GoalGateResult, run_goal_gate
from octop.infra.agents.goal.store import GoalStore
from octop.infra.agents.goal.types import (
    DEFAULT_MAX_ROUNDS,
    GOAL_ACTIVATION,
    GOAL_CONTROL_VERBS,
    MAX_ROUNDS_CAP,
    PHASE_ACTIVE,
    PHASE_BLOCKED,
    PHASE_COMPLETE,
    PHASE_PAUSED,
    GoalRuntime,
    GoalState,
    GoalVerdict,
    assert_transition,
)

__all__ = [
    "DEFAULT_MAX_ROUNDS",
    "GOAL_ACTIVATION",
    "GOAL_CONTROL_VERBS",
    "MAX_ROUNDS_CAP",
    "PHASE_ACTIVE",
    "PHASE_BLOCKED",
    "PHASE_COMPLETE",
    "PHASE_PAUSED",
    "GoalGateResult",
    "GoalRuntime",
    "GoalState",
    "GoalStore",
    "GoalVerdict",
    "assert_transition",
    "run_goal_gate",
]
