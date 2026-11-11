"""Read/write boundary for the thread-scoped goal state."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from octop.infra.agents.goal.types import (
    DEFAULT_MAX_ROUNDS,
    MAX_OBJECTIVE_CHARS,
    MAX_ROUNDS_CAP,
    PHASE_ACTIVE,
    GoalState,
)

if TYPE_CHECKING:
    from octop.infra.gateway.threads import ThreadRegistry


def normalize_max_rounds(value: int | None) -> int:
    if value is None:
        return DEFAULT_MAX_ROUNDS
    return max(1, min(MAX_ROUNDS_CAP, int(value)))


def normalize_objective(text: str) -> str:
    return " ".join((text or "").split())[:MAX_OBJECTIVE_CHARS]


class GoalStore:
    """Single write boundary for goal state.

    Ordinary writes go through ``ThreadRegistry.update_composer`` so they use
    the same composer persistence path as conversation_mode. Round advancement
    uses ``bump_goal_round`` (a compare-and-swap UPDATE) so two clients cannot
    both start the same goal round.
    """

    def __init__(self, registry: ThreadRegistry) -> None:
        self._registry = registry

    def get(self, thread_id: str) -> GoalState | None:
        row = self._registry.get_thread(thread_id)
        if row is None:
            return None
        objective = getattr(row, "goal_objective", None)
        phase = getattr(row, "goal_phase", None)
        if not objective or not phase:
            return None
        return GoalState(
            thread_id=thread_id,
            objective=str(objective),
            phase=str(phase),
            rounds=int(getattr(row, "goal_rounds", 0) or 0),
            max_rounds=int(getattr(row, "goal_max_rounds", DEFAULT_MAX_ROUNDS) or DEFAULT_MAX_ROUNDS),
            revision=int(getattr(row, "goal_revision", 0) or 0),
            updated_at=int(getattr(row, "goal_updated_at", 0) or 0),
            remaining=str(getattr(row, "goal_remaining", "") or ""),
            last_reason=str(getattr(row, "goal_last_reason", "") or ""),
        )

    def set_objective(
        self,
        thread_id: str,
        objective: str,
        *,
        max_rounds: int | None = None,
    ) -> None:
        """Create or replace the current goal. Existing goals are replaced, never appended."""
        now = int(time.time())
        self._registry.update_composer(
            thread_id,
            goal_objective=normalize_objective(objective),
            goal_phase=PHASE_ACTIVE,
            goal_rounds=0,
            goal_max_rounds=normalize_max_rounds(max_rounds),
            goal_revision=0,
            goal_updated_at=now,
            goal_remaining="",
            goal_last_reason="",
        )

    def set_phase(self, thread_id: str, phase: str, *, reason: str = "") -> None:
        self._registry.update_composer(
            thread_id,
            goal_phase=phase,
            goal_updated_at=int(time.time()),
            goal_last_reason=reason[:500],
        )

    def set_max_rounds(self, thread_id: str, value: int) -> None:
        self._registry.update_composer(
            thread_id,
            goal_max_rounds=normalize_max_rounds(value),
            goal_updated_at=int(time.time()),
        )

    def clear(self, thread_id: str) -> None:
        self._registry.update_composer(
            thread_id,
            goal_objective=None,
            goal_phase=None,
            goal_rounds=0,
            goal_max_rounds=DEFAULT_MAX_ROUNDS,
            goal_revision=0,
            goal_updated_at=None,
            goal_remaining=None,
            goal_last_reason=None,
        )

    def bump_round(
        self,
        thread_id: str,
        *,
        expected_revision: int,
        remaining: str,
        reason: str,
    ) -> bool:
        """Atomically claim the next goal round. False means another writer won."""
        return self._registry.bump_goal_round(
            thread_id,
            expected_revision=expected_revision,
            now=int(time.time()),
            remaining=remaining[:1000],
            reason=reason[:500],
        )

    def as_dict(self, thread_id: str) -> dict[str, object] | None:
        state = self.get(thread_id)
        return state.as_dict() if state is not None else None
