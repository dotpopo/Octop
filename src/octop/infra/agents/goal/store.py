"""Read/write boundary for the thread-scoped goal state."""

from __future__ import annotations

import json
import re
import time
from typing import TYPE_CHECKING

from octop.infra.agents.goal.types import (
    DEFAULT_MAX_ROUNDS,
    GOAL_ACTIVATION,
    MAX_OBJECTIVE_CHARS,
    MAX_ROUNDS_CAP,
    MAX_SECONDS_CAP,
    STOP_WAITING,
    PHASE_ACTIVE,
    GoalRuntime,
    GoalState,
    assert_transition,
)

if TYPE_CHECKING:
    from octop.infra.gateway.threads import ThreadRegistry


def normalize_max_rounds(value: int | None) -> int:
    """0 means no round cap; wall clock, tokens and stall detection still apply."""
    if value is None:
        return DEFAULT_MAX_ROUNDS
    return max(0, min(MAX_ROUNDS_CAP, int(value)))


_CONTRACT_ALIASES = {
    "outcome": "outcome", "result": "outcome", "结果": "outcome", "目标": "outcome",
    "verification": "verification", "verify": "verification", "验证": "verification",
    "constraints": "constraints", "constraint": "constraints", "约束": "constraints",
    "boundaries": "boundaries", "boundary": "boundaries", "边界": "boundaries",
    "stop_when": "stop_when", "stop when": "stop_when", "stop": "stop_when",
    "停止条件": "stop_when", "何时停止": "stop_when",
}
_CONTRACT_FIELDS = ("outcome", "verification", "constraints", "boundaries", "stop_when")
# "1. xxx", "2、xxx", "步骤一：xxx", "- xxx" all count as an explicit step.
_STEP_RE = re.compile(
    r"^(?:\d+\s*[\.、)]\s*|步骤\s*[一二三四五六七八九十\d]+\s*[:：]?\s*|[-*•]\s+)(.+)$"
)


def parse_contract(text: str) -> tuple[str, dict[str, str]]:
    """Split a multi-line objective into a headline and inline contract fields.

    Numbered steps and line breaks are preserved so a three-step brief stays
    readable in the kick prompt. Only explicit ``field: value`` lines are
    lifted out; everything else remains part of the headline.
    """
    headline: list[str] = []
    steps: list[str] = []
    fields: dict[str, list[str]] = {key: [] for key in _CONTRACT_FIELDS}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if ":" in line or "：" in line:
            sep = ":" if ":" in line else "："
            prefix, _, value = line.partition(sep)
            key = _CONTRACT_ALIASES.get(prefix.strip().lower())
            if key and value.strip():
                fields[key].append(value.strip())
                continue
        step = _STEP_RE.match(line)
        if step and step.group(1).strip():
            steps.append(step.group(1).strip()[:300])
        headline.append(line)
    contract = {
        key: " ".join(values)[:600]
        for key, values in fields.items()
        if values
    }
    if steps:
        contract["steps"] = "\n".join(steps)
    return "\n".join(headline).strip(), contract


def normalize_objective(text: str) -> str:
    """Keep line breaks; a numbered multi-step brief must not collapse."""
    lines = [line.rstrip() for line in (text or "").strip().splitlines()]
    return "\n".join(lines)[:MAX_OBJECTIVE_CHARS]


def normalize_max_seconds(value: int | None) -> int:
    if value is None:
        return 0
    return max(60, min(MAX_SECONDS_CAP, int(value)))


class GoalStore:
    """Single write boundary for goal state.

    Ordinary writes go through ``ThreadRegistry.update_composer`` so they use
    the same composer persistence path as conversation_mode. Round advancement
    uses ``bump_goal_round`` (a compare-and-swap UPDATE) so two clients cannot
    both start the same goal round. Phase changes go through the declared
    transition table in ``types.assert_transition``.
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
            max_rounds=int(
                getattr(row, "goal_max_rounds", DEFAULT_MAX_ROUNDS) or DEFAULT_MAX_ROUNDS
            ),
            revision=int(getattr(row, "goal_revision", 0) or 0),
            updated_at=int(getattr(row, "goal_updated_at", 0) or 0),
            remaining=str(getattr(row, "goal_remaining", "") or ""),
            last_reason=str(getattr(row, "goal_last_reason", "") or ""),
            gate=str(getattr(row, "goal_gate", "") or ""),
            runtime=GoalRuntime.from_json(getattr(row, "goal_runtime", None)),
            armed=GOAL_ACTIVATION.is_armed(thread_id),
        )

    def set_objective(
        self,
        thread_id: str,
        objective: str,
        *,
        max_rounds: int | None = None,
    ) -> None:
        """Create or replace the current goal. Existing goals are replaced, never appended."""
        current = self.get(thread_id)
        # Replacing an objective while active is a reset, not a phase change.
        if current is not None and current.phase != PHASE_ACTIVE:
            assert_transition(current.phase, PHASE_ACTIVE)
        # Keep the durable revision monotonic. bump_goal_round uses it as a
        # CAS predicate, so resetting it to 0 would let a round that started
        # under the previous objective claim a slot in the new one.
        revision = current.revision + 1 if current is not None else 0
        headline, contract = parse_contract(objective)
        runtime = GoalRuntime.fresh()
        runtime = runtime.with_changes(
            revision=0,
            round=0,
            goal_id=f"{thread_id}:{revision}",
            contract=json.dumps(contract, ensure_ascii=False),
        )
        self._registry.update_composer(
            thread_id,
            goal_objective=normalize_objective(headline or objective),
            goal_phase=PHASE_ACTIVE,
            goal_rounds=0,
            goal_max_rounds=normalize_max_rounds(max_rounds),
            goal_revision=revision,
            goal_updated_at=int(time.time()),
            goal_remaining="",
            goal_last_reason="",
            # A new objective invalidates the old verification gate.
            goal_gate=None,
            goal_runtime=runtime.to_json(),
        )
        GOAL_ACTIVATION.arm(thread_id)

    def set_plan(
        self,
        thread_id: str,
        items: list[dict[str, Any]] | None,
        *,
        next_action: str | None = None,
        round_no: int = 0,
    ) -> None:
        """Overwrite the live plan. Called every round by the agent's
        write_todos tool or by the verifier, so the checklist always reflects
        the current execution rather than a frozen one-shot decomposition."""
        current = self.get(thread_id)
        if current is None:
            return
        changes: dict[str, Any] = {}
        if items is not None:
            changes["plan"] = json.dumps(items, ensure_ascii=False)
            changes["plan_round"] = round_no
        if next_action is not None:
            changes["next_action"] = str(next_action)[:500]
        self.set_runtime(thread_id, current.runtime.with_changes(**changes))

    def set_phase(
        self,
        thread_id: str,
        phase: str,
        *,
        reason: str = "",
        stop_reason: str = "",
        runtime: GoalRuntime | None = None,
    ) -> None:
        current = self.get(thread_id)
        assert_transition(current.phase if current else None, phase)
        base = runtime or (current.runtime if current else GoalRuntime())
        if stop_reason:
            base = base.with_changes(stop_reason=stop_reason)
        self._registry.update_composer(
            thread_id,
            goal_phase=phase,
            goal_updated_at=int(time.time()),
            goal_last_reason=reason[:500],
            goal_runtime=base.to_json(),
        )
        if phase != PHASE_ACTIVE:
            GOAL_ACTIVATION.disarm(thread_id)
        else:
            GOAL_ACTIVATION.arm(thread_id)

    def set_wait_barrier(
        self, thread_id: str, kind: str, value: str, *, seconds: int
    ) -> None:
        """Park the loop without consuming a round (judge WAIT verdict)."""
        current = self.get(thread_id)
        runtime = current.runtime if current else GoalRuntime.fresh()
        self.set_runtime(
            thread_id,
            runtime.with_changes(
                waiting_kind=kind,
                waiting_value=str(value)[:200],
                wait_until=int(time.time()) + max(1, seconds),
                wait_attempts=runtime.wait_attempts + 1,
                stop_reason=STOP_WAITING,
            ),
        )

    def clear_wait_barrier(self, thread_id: str) -> None:
        current = self.get(thread_id)
        if current is None:
            return
        self.set_runtime(
            thread_id,
            current.runtime.with_changes(
                waiting_kind="", waiting_value="", wait_until=0, stop_reason=""
            ),
        )

    def set_competing_input(self, thread_id: str, competing: bool) -> None:
        current = self.get(thread_id)
        if current is None:
            return
        self.set_runtime(
            thread_id,
            current.runtime.with_changes(competing_input=int(competing)),
        )

    def set_runtime(self, thread_id: str, runtime: GoalRuntime) -> None:
        self._registry.update_composer(
            thread_id,
            goal_runtime=runtime.to_json(),
            goal_updated_at=int(time.time()),
        )

    def set_gate(self, thread_id: str, command: str) -> None:
        from octop.infra.agents.goal.gate import normalize_gate  # noqa: PLC0415

        self._registry.update_composer(
            thread_id,
            goal_gate=normalize_gate(command) or None,
            goal_updated_at=int(time.time()),
        )

    def set_max_rounds(self, thread_id: str, value: int) -> None:
        self._registry.update_composer(
            thread_id,
            goal_max_rounds=normalize_max_rounds(value),
            goal_updated_at=int(time.time()),
        )

    def set_wall_budget(self, thread_id: str, seconds: int) -> None:
        current = self.get(thread_id)
        runtime = current.runtime if current else GoalRuntime.fresh()
        self.set_runtime(
            thread_id, runtime.with_changes(max_seconds=normalize_max_seconds(seconds) or 0)
        )

    def set_token_budget(self, thread_id: str, tokens: int) -> None:
        current = self.get(thread_id)
        runtime = current.runtime if current else GoalRuntime.fresh()
        self.set_runtime(thread_id, runtime.with_changes(max_tokens=max(0, int(tokens))))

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
            goal_gate=None,
            goal_runtime=None,
        )
        GOAL_ACTIVATION.disarm(thread_id)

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
