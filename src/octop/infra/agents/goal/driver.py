"""Round driver for session goals.

Sits *outside* ``GlobalProcessor.iter_turn_chunks`` so the existing turn
implementation stays untouched (its behaviour is pinned by the WS test suite).
Each goal round is a normal, independent agent turn: separate checkpoint,
separate history entry, separate usage record. Stop/pause checks happen at the
round boundary, which is why a running loop can always be interrupted.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from octop_gateway.models import InboundMessage, TextContent

from octop.infra.agents.goal.judge import GoalJudge
from octop.infra.agents.goal.store import GoalStore
from octop.infra.agents.goal.types import (
    PHASE_BLOCKED,
    PHASE_COMPLETE,
    GoalState,
)

if TYPE_CHECKING:
    from octop.infra.gateway.threads import ThreadRegistry

logger = logging.getLogger(__name__)

_CONTROL_VERBS = frozenset({"status", "show", "pause", "resume", "clear", "max", "help"})

_KICK_PROMPT = """A session goal has just been set. Work on it now.

GOAL:
{objective}

ROUNDS AVAILABLE: {max_rounds}

Instructions:
- Make concrete progress this turn; do not just restate a plan.
- Use tools to inspect and change the workspace where appropriate.
- You cannot declare the goal complete yourself. A separate verifier decides
  after each round. If you believe it is done, state the evidence in your reply.
"""

_CONTINUE_PROMPT = """Continue working on the active session goal. This is a new round.

GOAL:
{objective}

ROUND: {rounds}/{max_rounds}
STILL MISSING (from the independent verifier): {remaining}
VERIFIER NOTE: {reason}

Instructions:
- Continue from the current workspace state; do not restart from scratch.
- Address the missing items above with real tool calls.
- Do not declare the goal complete yourself; the verifier decides after the round.
- If you are genuinely blocked, explain precisely what is blocking and stop.
"""


class GoalTurnDriver:
    def __init__(self, processor: Any, registry: ThreadRegistry) -> None:
        self._processor = processor
        self._store = GoalStore(registry)
        self._judge = GoalJudge(processor._agent_manager)

    @property
    def store(self) -> GoalStore:
        return self._store

    # -- public stream wrapper -------------------------------------------------

    async def iter_chunks(self, msg: InboundMessage) -> Any:
        """Yield goal-round chunks; the original ``done`` frame is emitted once."""
        current = msg
        while True:
            done_frame: dict[str, Any] | None = None
            text_parts: list[str] = []
            async for chunk in self._processor.iter_turn_chunks(current):
                if not isinstance(chunk, dict):
                    yield chunk
                    continue
                kind = str(chunk.get("type") or "")
                if kind == "done":
                    done_frame = chunk
                    continue
                if kind == "token":
                    content = chunk.get("content")
                    if isinstance(content, str):
                        text_parts.append(content)
                yield chunk
            nxt = await self.next_message(current, "".join(text_parts))
            if nxt is None:
                if done_frame is not None:
                    yield done_frame
                return
            current = nxt

    # -- round boundary decision ----------------------------------------------

    async def next_message(
        self,
        msg: InboundMessage,
        last_turn: str,
        *,
        thread_id: str | None = None,
    ) -> InboundMessage | None:
        tid = thread_id or self._thread_id(msg)
        if not tid:
            return None
        goal = self._store.get(tid)
        if goal is None or not goal.active:
            return None

        text = (msg.text or "").strip()
        if text.startswith("/"):
            # Only a fresh "/goal <objective>" kicks round 1. Control verbs never do.
            if not text.startswith("/goal"):
                return None
            verb = text[len("/goal") :].strip().split(" ", 1)[0].lower()
            if verb in _CONTROL_VERBS:
                return None

        verdict = await self._judge.evaluate(msg.tenant_id or "", goal, last_turn)
        if verdict.done:
            self._store.set_phase(tid, PHASE_COMPLETE, reason=verdict.reason)
            await self._push_state(tid)
            return None
        if goal.rounds >= goal.max_rounds:
            self._store.set_phase(
                tid, PHASE_BLOCKED, reason="round budget exhausted"
            )
            await self._push_state(tid)
            return None
        if not self._store.bump_round(
            tid,
            expected_revision=goal.revision,
            remaining=verdict.remaining,
            reason=verdict.reason,
        ):
            logger.info("goal round already claimed thread=%s revision=%s", tid, goal.revision)
            return None

        kick = goal.rounds == 0
        prompt = (
            _KICK_PROMPT.format(objective=goal.objective, max_rounds=goal.max_rounds)
            if kick
            else _CONTINUE_PROMPT.format(
                objective=goal.objective,
                rounds=goal.rounds + 1,
                max_rounds=goal.max_rounds,
                remaining=verdict.remaining or "(nothing specific recorded)",
                reason=verdict.reason or "(no note)",
            )
        )
        await self._push_state(tid)
        return self._continuation_message(msg, prompt, tid)

    # -- helpers ---------------------------------------------------------------

    def _thread_id(self, msg: InboundMessage) -> str | None:
        meta = msg.metadata or {}
        tid = meta.get("thread_id")
        if isinstance(tid, str) and tid.strip():
            return tid.strip()
        session_key = meta.get("session_key") or msg.channel_session_id
        if isinstance(session_key, str) and session_key:
            bound = self._processor._thread_registry.get_bound_thread_id(session_key)
            if isinstance(bound, str) and bound.strip():
                return bound
        return None

    def _continuation_message(
        self, msg: InboundMessage, prompt: str, thread_id: str
    ) -> InboundMessage:
        meta = dict(msg.metadata or {})
        meta["thread_id"] = thread_id
        meta["goal_continuation"] = True
        return msg.model_copy(
            update={"content": [TextContent(text=prompt)], "metadata": meta}
        )

    async def _push_state(self, thread_id: str) -> None:
        state: GoalState | None = self._store.get(thread_id)
        if state is None:
            return
        try:
            gateway = getattr(self._processor, "_gateway", None)
            hub = getattr(gateway, "ws_hub", None)
            if hub is not None:
                await hub.push_to_thread(
                    thread_id,
                    {"type": "goal.updated", "thread_id": thread_id, "goal": state.as_dict()},
                )
        except Exception:
            logger.debug("goal.updated push failed thread=%s", thread_id, exc_info=True)
