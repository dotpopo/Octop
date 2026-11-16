"""Goal state, verdict and the *explicit* phase machine.

The phase machine is declared here rather than spread across ``if phase ==``
checks in the command handler and the round driver. ``GoalActivation`` holds
the one piece of state that must NOT be durable: a restart must never resume an
autonomous loop without a human ``/goal resume`` (the DSH activation/armed
pattern).
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any

PHASE_ACTIVE = "active"
PHASE_PAUSED = "paused"
PHASE_BLOCKED = "blocked"
PHASE_COMPLETE = "complete"

VALID_PHASES = (PHASE_ACTIVE, PHASE_PAUSED, PHASE_BLOCKED, PHASE_COMPLETE)

# The only legal phase transitions. ``None`` is "no goal on this thread".
PHASE_TRANSITIONS: dict[str | None, frozenset[str]] = {
    None: frozenset({PHASE_ACTIVE}),
    PHASE_ACTIVE: frozenset({PHASE_PAUSED, PHASE_BLOCKED, PHASE_COMPLETE}),
    PHASE_PAUSED: frozenset({PHASE_ACTIVE, PHASE_BLOCKED, PHASE_COMPLETE}),
    PHASE_BLOCKED: frozenset({PHASE_ACTIVE, PHASE_COMPLETE}),
    PHASE_COMPLETE: frozenset({PHASE_ACTIVE, PHASE_BLOCKED}),
}

# Why the loop stopped. A budget stop must never be reported as "done".
STOP_CONTRACT_MET = "contract_met"
STOP_GATE_FAILED = "gate_failed"
STOP_NO_PROGRESS = "no_progress"
STOP_BUDGET_EXHAUSTED = "budget_exhausted"
STOP_WALL_CLOCK = "wall_clock_exceeded"
STOP_TOKEN_BUDGET = "token_budget_exhausted"
STOP_JUDGE_UNAVAILABLE = "judge_unavailable"
STOP_PAUSED = "paused_by_user"
STOP_NO_EVIDENCE = "no_out_of_band_evidence"
STOP_CLEARED = "cleared"
STOP_WAITING = "waiting_for_background_work"
STOP_PREEMPTED = "preempted_by_user"
STOP_GATE_RETRIES = "gate_retry_limit"
STOP_SAFETY_LIMIT = "safety_limit"
STOP_MANUAL_COMPLETE = "manual_complete"
STOP_EVIDENCE_FALLBACK = "evidence_fallback"
STOP_VERIFIER_BLOCKED = "verifier_blocked"
STOP_TEXT_EVIDENCE = "text_evidence_complete"

GOAL_CONTROL_VERBS = frozenset(
    {
        "status", "show", "help", "pause", "resume", "clear", "max",
        "gate", "wall", "tokens", "wait", "done", "config",
    }
)

# DSH requires a positive maxGoalRounds, ZCode's reactLoop uses 30,
# OpenMausBot caps group goals at 13, hermes' IterationBudget defaults to 500.
# Leaving the cap at 0 produced one 193-round / 7.2M-token runaway, so a real
# default is required. /goal max can still raise it up to MAX_ROUNDS_CAP.
DEFAULT_MAX_ROUNDS = 30
MAX_ROUNDS_CAP = 100
# Hard ceiling that also applies to goals created before this change.
ABSOLUTE_MAX_ROUNDS = 100
MAX_OBJECTIVE_CHARS = 4000
MAX_GATE_CHARS = 2000

DEFAULT_MAX_SECONDS = 1800
MAX_SECONDS_CAP = 24 * 3600
DEFAULT_GATE_TIMEOUT = 120
# Token budget is opt-in, mirroring ZCode's nullable goal tokenBudget. Rounds
# and wall clock are the real guards; a token cap that counts every tool
# iteration's re-sent context stops healthy work after one long round.
DEFAULT_MAX_TOKENS = 0
# Repeated identical output is a stall even when the text is non-empty
# (the runaway kept replying "待用。" every round).
NO_PROGRESS_LIMIT = 3
# hermes pauses after consecutive parse/transport failures; OpenMausBot allows
# 3 wait exhaustions. Three unparsable judge replies must stop the loop.
PARSE_FAILURE_LIMIT = 3
TRANSPORT_FAILURE_LIMIT = 5
JUDGE_TIMEOUT_SECONDS = 30
GATE_OUTPUT_CHARS = 3000
TOOL_EVIDENCE_CHARS = 4000

# A deterministic gate that keeps failing should stop the loop instead of
# burning the whole round budget on the same broken command.
MAX_GATE_ATTEMPTS = 5
# Re-pasting a long objective into every kick/continue prompt wastes context.
# Hermes measured 11 API calls / 6 min / ~2k tokens on one duplicated goal.
GOAL_REPASTE_MIN_CHARS = 400
GOAL_REPASTE_MIN_SHARE = 0.8
MAX_WAIT_SECONDS = 6 * 3600
# Invisible marker used to tag goal command receipts in ordinary text
# messages. Dashboard upgrades those messages to structured cards; IM
# channels show the same text unchanged because the marker is zero-width.
GOAL_RECEIPT_MARK = "\u2063GR:"


class GoalTransitionError(ValueError):
    """Raised when a command tries an undeclared phase change."""


def assert_transition(current: str | None, target: str) -> None:
    if target not in VALID_PHASES:
        raise GoalTransitionError(f"unknown goal phase {target!r}")
    allowed = PHASE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise GoalTransitionError(
            f"goal phase {current!r} cannot transition to {target!r}"
        )


@dataclass(frozen=True)
class GoalRuntime:
    """Runtime counters stored as JSON on the thread row.

    Kept as one typed value object (rather than a dozen columns) so budgets and
    failure counters always move together and can be validated in one place.
    """

    started_at: int = 0
    max_seconds: int = DEFAULT_MAX_SECONDS
    max_tokens: int = DEFAULT_MAX_TOKENS
    tokens_used: int = 0
    no_progress: int = 0
    fingerprint: str = ""
    parse_failures: int = 0
    transport_failures: int = 0
    gate_failures: int = 0
    gate_timeout: int = DEFAULT_GATE_TIMEOUT
    gate_attempts: int = 0
    stop_reason: str = ""
    last_gate_output: str = ""
    round: int = 0
    revision: int = 0
    # Durable id for the current objective. A replacement bumps revision and
    # swaps this id, so a round reserved under the old goal is fail-closed.
    goal_id: str = ""
    # Structured completion contract, stored as a JSON string to keep the
    # runtime value object typed and backwards compatible.
    contract: str = "{}"
    # 1-based index of the planned step the verifier says we are on. 0 means
    # the objective had no explicit steps, so the UI falls back to rounds.
    current_step: int = 0
    # Live plan, rewritten every round. JSON list of
    # {"text": str, "status": "pending|in_progress|completed", "round": int}.
    # Sources, in priority order: the agent's own write_todos tool, then the
    # independent verifier's plan when no tool update arrived this round.
    plan: str = "[]"
    plan_round: int = 0
    # Concrete next step produced by the previous round's verification.
    # Drives the continuation prompt (ZCode nextAction / OpenMausBot instruction).
    next_action: str = ""
    # WAIT verdict barrier: kind is "pid" | "session" | "seconds".
    waiting_kind: str = ""
    waiting_value: str = ""
    wait_until: int = 0
    competing_input: int = 0
    wait_attempts: int = 0
    wrapup_done: int = 0

    @classmethod
    def fresh(cls) -> GoalRuntime:
        return cls(started_at=int(time.time()))

    @classmethod
    def from_json(cls, raw: Any) -> GoalRuntime:
        if not raw:
            return cls()
        try:
            payload = json.loads(str(raw))
        except (ValueError, TypeError):
            return cls()
        if not isinstance(payload, dict):
            return cls()
        blank = cls()
        known = {f.name for f in cls.__dataclass_fields__.values()}
        values: dict[str, Any] = {}
        for key, value in payload.items():
            if key not in known:
                continue
            expected = getattr(blank, key)
            try:
                values[key] = int(value) if isinstance(expected, int) else str(value or "")
            except (ValueError, TypeError):
                continue
        return cls(**values)

    def to_json(self) -> str:
        return json.dumps(self.__dict__, ensure_ascii=False, separators=(",", ":"))

    def with_changes(self, **kwargs: Any) -> GoalRuntime:
        return replace(self, **kwargs)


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
    gate: str = ""
    runtime: GoalRuntime = field(default_factory=GoalRuntime)
    armed: bool = False

    @property
    def active(self) -> bool:
        return self.phase == PHASE_ACTIVE

    @property
    def budget_left(self) -> int:
        return max(0, self.max_rounds - self.rounds)

    @property
    def elapsed_seconds(self) -> int:
        if not self.runtime.started_at:
            return 0
        return max(0, int(time.time()) - self.runtime.started_at)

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
            "gate": self.gate,
            "stop_reason": self.runtime.stop_reason,
            "started_at": self.runtime.started_at,
            "max_seconds": self.runtime.max_seconds,
            "max_tokens": self.runtime.max_tokens,
            "tokens_used": self.runtime.tokens_used,
            "elapsed_seconds": self.elapsed_seconds,
            "no_progress": self.runtime.no_progress,
            "gate_failures": self.runtime.gate_failures,
            "gate_attempts": self.runtime.gate_attempts,
            "goal_id": self.runtime.goal_id,
            "contract": self.runtime.contract,
            "current_step": self.runtime.current_step,
            "plan": self.runtime.plan,
            "plan_round": self.runtime.plan_round,
            "next_action": self.runtime.next_action,
            "waiting_kind": self.runtime.waiting_kind,
            "waiting_value": self.runtime.waiting_value,
            "wait_until": self.runtime.wait_until,
            "armed": self.armed,
        }


@dataclass(frozen=True)
class GoalVerdict:
    """Result of an independent completion check.

    Only the judge may produce ``done=True``, and only when an out-of-band gate
    passed. Failures are classified so parse errors and transport errors can be
    counted separately (a bad API key is not a parse failure).
    """

    done: bool
    reason: str = ""
    remaining: str = ""
    available: bool = True
    failure_kind: str = ""  # "parse" | "transport" | ""
    usage: dict[str, Any] = field(default_factory=dict)
    # "done" | "blocked" | "continue" | "wait". ``done`` above stays as the
    # compatibility flag consumed by the existing mechanical checks.
    verdict: str = "continue"
    wait_target: dict[str, Any] | None = None
    current_step: int = 0
    next_action: str = ""
    plan: list[dict[str, str]] = field(default_factory=list)


class GoalActivation:
    """Process-local armed set. Never persisted, never replayed.

    A fresh process starts empty, so a durable ``phase=active`` goal does not
    auto-run after a restart. Only ``/goal <objective>`` and ``/goal resume``
    arm it.
    """

    def __init__(self) -> None:
        self._armed: set[str] = set()
        self._lock = threading.Lock()

    def arm(self, thread_id: str) -> None:
        with self._lock:
            self._armed.add(thread_id)

    def disarm(self, thread_id: str) -> None:
        with self._lock:
            self._armed.discard(thread_id)

    def is_armed(self, thread_id: str) -> bool:
        with self._lock:
            return thread_id in self._armed


GOAL_ACTIVATION = GoalActivation()
