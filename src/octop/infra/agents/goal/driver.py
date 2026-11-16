"""Round driver for session goals.

Sits *outside* ``GlobalProcessor.iter_turn_chunks`` so the existing turn
implementation stays untouched (its behaviour is pinned by the WS test suite).
Each goal round is a normal, independent agent turn: separate checkpoint,
separate history entry, separate usage record. All stop/pause decisions happen
at the round boundary, which is why a running loop can always be interrupted.

Stop contract
-------------
* A deterministic gate runs BEFORE the judge. Failure short-circuits the judge
  and a mechanical rejection overrides any LLM approval.
* The judge reads gate output and structured tool results, not only prose.
* Completion requires either a passing gate or a structured tool result.
* Every exit carries an explicit ``stop_reason``; a budget stop is never
  reported as success.
* Four budgets are tracked: rounds, wall clock, tokens, cost (cost has no
  pricing table in Octop, so it is reported as unavailable rather than faked).
* Phase is durable; activation is process-local, so a restart never auto-runs.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from octop_gateway.models import InboundMessage, TextContent

from octop.infra.agents.goal.gate import GoalGateResult, run_goal_gate
from octop.infra.agents.goal.judge import GoalJudge
from octop.infra.agents.goal.store import GoalStore
from octop.infra.agents.goal.types import (
    ABSOLUTE_MAX_ROUNDS,
    GOAL_ACTIVATION,
    GOAL_CONTROL_VERBS,
    GOAL_REPASTE_MIN_CHARS,
    GOAL_REPASTE_MIN_SHARE,
    MAX_GATE_ATTEMPTS,
    MAX_WAIT_SECONDS,
    NO_PROGRESS_LIMIT,
    PARSE_FAILURE_LIMIT,
    PHASE_ACTIVE,
    PHASE_BLOCKED,
    PHASE_COMPLETE,
    STOP_BUDGET_EXHAUSTED,
    STOP_CONTRACT_MET,
    STOP_EVIDENCE_FALLBACK,
    STOP_GATE_FAILED,
    STOP_GATE_RETRIES,
    STOP_JUDGE_UNAVAILABLE,
    STOP_NO_EVIDENCE,
    STOP_NO_PROGRESS,
    STOP_SAFETY_LIMIT,
    STOP_TEXT_EVIDENCE,
    STOP_TOKEN_BUDGET,
    STOP_VERIFIER_BLOCKED,
    STOP_WALL_CLOCK,
    TRANSPORT_FAILURE_LIMIT,
    TOOL_EVIDENCE_CHARS,
    GoalRuntime,
    GoalState,
    GoalVerdict,
)

if TYPE_CHECKING:
    from octop.infra.gateway.threads import ThreadRegistry

logger = logging.getLogger(__name__)

_KICK_PROMPT = """A session goal has just been set. Work on it now.

GOAL:
{objective}

COMPLETION CONTRACT:
{contract}

PLANNED STEPS:
{steps}

ROUNDS AVAILABLE: {max_rounds}

Instructions:
- For a multi-step objective, call write_todos to create the initial plan,
  then update it every round as evidence changes. Never treat it as frozen.
- Work through the planned steps in order. Finish one before moving to the next.
- Make concrete progress this turn; do not just restate a plan.
- Use tools to inspect and change the workspace where appropriate.
- You cannot declare the goal complete yourself. A deterministic gate and an
  independent verifier decide after each round. If you believe it is done, show
  the evidence in your reply and make the verification command pass.
"""

_CONTINUE_PROMPT = """Continue the standing goal. This is a new round.

The objective is already in the session above. Do not restate it, and do not
repeat your previous reply. Work only on the missing items below.

COMPLETION CONTRACT:
{contract}

PLANNED STEPS:
{steps}

ROUND: {rounds}/{max_rounds}
CURRENT STEP: {current_step}
NEXT ACTION (decided from last round's evidence): {next_action}
STILL MISSING (from the independent verifier): {remaining}
VERIFIER NOTE: {reason}

Instructions:
- Continue from the current workspace state; do not restart from scratch.
- Do NEXT ACTION first. Revise the plan with write_todos whenever evidence
  changes it: add new work, drop irrelevant steps, mark finished ones.
- Address the missing items above with real tool calls.
- Do not declare the goal complete yourself; the verifier decides after the round.
- If you are genuinely blocked, explain precisely what is blocking and stop.
"""

_WRAPUP_PROMPT = """The autonomous goal run is ending. Write the closing message to the user now.

OBJECTIVE: {objective}
OUTCOME: {outcome}
DETAIL: {reason}

State the outcome plainly, summarise what was done and how it was verified, and
point to concrete results (files, commits, commands). Report only what earlier
rounds and tool results in this session actually establish; if a detail is not
in the session, say so instead of inventing it. Note anything the user should
review or do next. Address the user directly. Do not call any more tools.
"""

_EVIDENCE_TYPES = frozenset({"tool_call_chunk", "tool_result"})

_ALREADY_SEEN_OBJECTIVE = (
    "[目标已在上方消息中给出，直接开始推进，不必重读或复述。 "
    "Objective already provided above; continue it directly.]"
)

_CONTRACT_LABELS = {
    "outcome": "Expected outcome",
    "verification": "How to verify",
    "constraints": "Constraints",
    "boundaries": "Boundaries",
    "stop_when": "Stop when",
}


def _contract_block(goal: GoalState) -> str:
    try:
        raw = json.loads(goal.runtime.contract or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        return "(none declared)"
    lines = [
        f"- {label}: {str(raw.get(key) or '').strip()[:400]}"
        for key, label in _CONTRACT_LABELS.items()
        if str(raw.get(key) or "").strip()
    ]
    return "\n".join(lines) if lines else "(none declared)"


def _goal_steps(goal: GoalState) -> list[str]:
    """Explicit numbered steps parsed out of the objective contract."""
    try:
        raw = json.loads(goal.runtime.contract or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        return []
    value = str(raw.get("steps") or "").strip()
    return [line.strip() for line in value.splitlines() if line.strip()]


def _steps_block(goal: GoalState, runtime: GoalRuntime | None = None) -> str:
    """Live plan first (rewritten every round), explicit user steps as fallback."""
    try:
        live = json.loads((runtime or goal.runtime).plan or "[]")
    except (ValueError, TypeError):
        live = []
    if isinstance(live, list) and live:
        return "\n".join(
            f"{i}. [{str(item.get('status') or 'pending')}] "
            f"{str(item.get('text') or '')[:200]}"
            for i, item in enumerate(live, 1)
            if isinstance(item, dict)
        )
    steps = _goal_steps(goal)
    if not steps:
        return "(no plan yet; call write_todos for a multi-step objective)"
    return "\n".join(f"{i}. {line[:200]}" for i, line in enumerate(steps, 1))


def _parse_todo_result(chunk: dict[str, Any]) -> list[dict[str, Any]]:
    """write_todos emits its full list in the ToolMessage content as
    "Updated todo list to [{'content': ..., 'status': ...}]". The harness
    exposes that on tool_result messages, not on streamed tool_call args."""
    messages = chunk.get("messages")
    if not isinstance(messages, list):
        return []
    for item in messages:
        if isinstance(item, dict):
            text = str(item.get("content") or item.get("text") or "")
        else:
            text = str(getattr(item, "content", "") or "")
        marker = "Updated todo list to "
        at = text.find(marker)
        if at < 0:
            continue
        payload = text[at + len(marker):].strip()
        data: Any = None
        if payload.startswith("["):
            candidates = [payload]
            cursor = payload.find("]")
            while cursor >= 0:
                candidates.append(payload[: cursor + 1])
                cursor = payload.find("]", cursor + 1)
            for candidate in candidates:
                try:
                    parsed = ast.literal_eval(candidate)
                except (ValueError, SyntaxError):
                    continue
                if isinstance(parsed, list):
                    data = parsed
                    break
        if not isinstance(data, list):
            continue
        rows: list[dict[str, Any]] = []
        for entry in data[:12]:
            if isinstance(entry, dict):
                label = str(entry.get("content") or entry.get("text") or "").strip()
                status = str(entry.get("status") or "pending").lower()
            else:
                label, status = str(entry).strip(), "pending"
            if not label:
                continue
            if status not in ("pending", "in_progress", "completed"):
                status = "pending"
            rows.append({"text": label[:200], "status": status, "round": 0})
        if rows:
            return rows
    return []


def _parse_todo_plan(raw: str) -> list[dict[str, Any]]:
    """Decode the args of a write_todos tool call into plan rows."""
    if not (raw or "").strip():
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in data[:12]:
        if isinstance(item, dict):
            text = str(item.get("content") or item.get("text") or "").strip()
            status = str(item.get("status") or "pending").lower()
        else:
            text, status = str(item).strip(), "pending"
        if not text:
            continue
        if status not in ("pending", "in_progress", "completed"):
            status = "pending"
        rows.append({"text": text[:200], "status": status, "round": 0})
    return rows


# Concrete deliverable language. Only used when the verifier model itself
# returned an empty response; never to override a real verifier verdict.
_COMPLETION_MARKERS = (
    "已安装并验证可用", "已安装", "安装结果", "验证可用", "验证通过",
    "valid: true", "冒烟测试", "已创建并验证", "已交付",
    "installed successfully", "verification passed",
)


def _has_completion_evidence(text: str) -> bool:
    low = (text or "").lower()
    return any(marker.lower() in low for marker in _COMPLETION_MARKERS)


def _normalized_output(text: str) -> str:
    """Fingerprint repeated replies despite emoji, spacing and restatements."""
    value = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (text or "").lower())
    # "hihihi" and "hi hi hi" both collapse to "hi".
    for _ in range(3):
        collapsed = re.sub(r"(.{1,12}?)\1+", r"\1", value)
        if collapsed == value:
            break
        value = collapsed
    return value


def _has_verification_contract(goal: GoalState) -> bool:
    """True when the user declared a verification or stop condition."""
    try:
        raw = json.loads(goal.runtime.contract or "{}")
    except (ValueError, TypeError):
        return False
    if not isinstance(raw, dict):
        return False
    return any(
        str(raw.get(key) or "").strip()
        for key in ("verification", "stop_when")
    )


def _objective_for_prompt(objective: str, incoming_text: str) -> str:
    """Avoid re-pasting a long objective that is already in the user message."""
    norm = " ".join((objective or "").split())
    last = " ".join((incoming_text or "").split())
    if (
        len(norm) >= GOAL_REPASTE_MIN_CHARS
        and norm in last
        and len(norm) >= GOAL_REPASTE_MIN_SHARE * max(1, len(last))
    ):
        return _ALREADY_SEEN_OBJECTIVE
    return objective


def _chunk_digest(chunk: dict[str, Any]) -> str:
    """Compact structured evidence line. Never the agent's free-text claims."""
    kind = str(chunk.get("type") or "")
    if kind == "tool_call_chunk":
        name = str(chunk.get("name") or chunk.get("display_name") or "tool")
        args = str(chunk.get("args") or "")[:240]
        return f"[tool_call] {name} {args}"
    messages = chunk.get("messages")
    preview = ""
    if isinstance(messages, list) and messages:
        for item in messages[:2]:
            if isinstance(item, dict):
                preview += str(item.get("content") or item.get("text") or "")[:400]
            else:
                preview += str(item)[:400]
    return f"[tool_result] {str(chunk.get('node') or 'tool')}: {preview}"


def _usage_tokens(chunk: dict[str, Any]) -> int:
    payload = chunk.get("usage")
    if not isinstance(payload, dict):
        return 0
    for key in ("total_tokens", "total", "input_tokens", "output_tokens"):
        try:
            value = int(payload.get(key) or 0)
        except (ValueError, TypeError):
            value = 0
        if value:
            return value
    return 0


class GoalTurnDriver:
    def __init__(self, processor: Any, registry: ThreadRegistry) -> None:
        self._processor = processor
        self._store = GoalStore(registry)
        self._judge = GoalJudge(
            processor._agent_manager, getattr(processor, "_usage_repo", None)
        )
        # (goal_round, goal_revision) for the turn currently streaming. Read by
        # the processor so goal rounds are metered as such instead of "chat".
        self._active_rounds: dict[str, tuple[int, int]] = {}
        # Objective id of the round currently streaming. A replacement swaps
        # it, so the old turn must not be judged against the new objective.
        self._active_goal_ids: dict[str, str] = {}

    @property
    def store(self) -> GoalStore:
        return self._store

    def round_context(self, thread_id: str | None) -> tuple[int, int] | None:
        return self._active_rounds.get(thread_id) if thread_id else None

    # -- public stream wrapper -------------------------------------------------

    async def iter_chunks(self, msg: InboundMessage) -> Any:
        """Yield goal-round chunks; the original ``done`` frame is emitted once."""
        current = msg
        while True:
            done_frame: dict[str, Any] | None = None
            text_parts: list[str] = []
            evidence: list[str] = []
            turn_tokens = 0
            todo_index: int | None = None
            todo_buf = ""
            todo_rows: list[dict[str, Any]] = []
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
                elif kind == "tool_result":
                    rows = _parse_todo_result(chunk)
                    if rows:
                        todo_rows = rows
                        # Project immediately, like DSH's event-stream derived
                        # TODO dock: a long round must still show live progress.
                        live_tid = self._thread_id(current)
                        if live_tid:
                            live_goal = self._store.get(live_tid)
                            live_round = (live_goal.rounds + 1) if live_goal else 1
                            for row in rows:
                                row["round"] = live_round
                            self._store.set_plan(live_tid, rows, round_no=live_round)
                    evidence.append(_chunk_digest(chunk))
                elif kind == "tool_call_chunk":
                    # The harness already ships write_todos. Its args arrive as
                    # streamed JSON fragments; stitch them back together so the
                    # agent's own plan becomes the authoritative live plan.
                    name = str(chunk.get("name") or "")
                    try:
                        index = int(chunk.get("index") or 0)
                    except (ValueError, TypeError):
                        index = 0
                    if name == "write_todos":
                        todo_index = index
                        todo_buf = str(chunk.get("args") or "")
                    elif todo_index is not None and index == todo_index:
                        todo_buf += str(chunk.get("args") or "")
                    evidence.append(_chunk_digest(chunk))
                elif kind in _EVIDENCE_TYPES:
                    evidence.append(_chunk_digest(chunk))
                elif kind == "usage":
                    turn_tokens += _usage_tokens(chunk)
                yield chunk
            agent_plan = _parse_todo_plan(todo_buf) or todo_rows or None
            nxt = await self.next_message(
                current,
                "".join(text_parts),
                tool_evidence="\n".join(evidence)[-TOOL_EVIDENCE_CHARS:],
                saw_tool_result=bool(evidence),
                turn_tokens=turn_tokens,
                agent_plan=agent_plan,
            )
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
        tool_evidence: str = "",
        saw_tool_result: bool = False,
        turn_tokens: int = 0,
        thread_id: str | None = None,
        agent_plan: list[dict[str, Any]] | None = None,
    ) -> InboundMessage | None:
        tid = thread_id or self._thread_id(msg)
        if not tid:
            return None
        meta0 = dict(msg.metadata or {})
        if meta0.get("goal_wrapup"):
            # The closing turn already addressed the user. Never start another.
            return None
        # The previous round's attribution context ends here. ``next_message``
        # owns its lifecycle so both the WS wrapper and the IM __call__ path
        # (which calls this directly) clean up correctly.
        self._active_rounds.pop(tid, None)
        started_goal_id = self._active_goal_ids.pop(tid, None)
        goal = self._store.get(tid)
        if goal is None or not goal.active:
            return None
        kick_round = bool(meta0.get("goal_kick"))

        text = (msg.text or "").strip()
        if text.startswith("/"):
            # Only a fresh "/goal <objective>" kicks round 1. Control verbs never
            # do, except resume: that one exists to start the next round.
            if not text.startswith("/goal"):
                return None
            verb = text[len("/goal") :].strip().split(" ", 1)[0].lower()
            if verb in GOAL_CONTROL_VERBS and verb != "resume":
                return None

        if not GOAL_ACTIVATION.is_armed(tid):
            # Durable phase stays active, but a fresh process must not auto-run.
            logger.info("goal not armed after restart thread=%s; use /goal resume", tid)
            await self._push_state(tid)
            return None

        runtime = goal.runtime
        judge_tokens = 0

        # 0. The objective was replaced while this round was streaming. Never
        # judge the old turn against the new goal; restart it at round one.
        if started_goal_id and started_goal_id != runtime.goal_id:
            logger.info("goal objective replaced mid-round thread=%s", tid)
            return await self._kick_new_objective(msg, goal, tid)

        # 0b. WAIT barrier parks the loop without consuming a round.
        if runtime.waiting_kind:
            if runtime.wait_until and int(time.time()) < runtime.wait_until:
                await self._push_state(tid)
                return None
            self._store.clear_wait_barrier(tid)
            refreshed = self._store.get(tid)
            if refreshed is None or not refreshed.active:
                return None
            goal = refreshed
            runtime = goal.runtime

        # NOTE: no implicit pause here. A human message arriving mid-round is
        # handled by the WS steer layer, not by quietly marking the goal
        # paused. Durable phase changes only happen at explicit stops below.

        # A fresh "/goal <objective>" is a COMMAND turn, not an assistant
        # reply. Its text is the command receipt, so it must never be graded
        # by the judge or treated as a completed conversational answer.
        if text.startswith("/goal"):
            verb = text[len("/goal"):].strip().split(" ", 1)[0].lower()
            if verb == "resume":
                return await self._resume_round(msg, goal, tid)
            if verb not in GOAL_CONTROL_VERBS:
                return await self._kick_new_objective(msg, goal, tid)

        # 1. Deterministic gate BEFORE any model call.
        gate = await self._run_gate(msg, goal, runtime)
        runtime = runtime.with_changes(
            last_gate_output=gate.output_tail[-1000:],
            gate_attempts=runtime.gate_attempts + 1
            if gate.configured and not gate.passed else 0,
        )

        if gate.error == "workspace_unavailable":
            await self._stop(
                tid, goal, PHASE_PAUSED, STOP_JUDGE_UNAVAILABLE,
                gate.output_tail, runtime,
            )
            return None

        # 1b. A conversational objective has no artifact to verify. Asking a
        # judge to grade it produced eight identical "hi" turns for a "reply
        # hi" goal. Finish on the first substantive reply instead.
        if (
            kick_round
            and not gate.configured
            and not _has_verification_contract(goal)
            and not saw_tool_result
            and bool(last_turn.strip())
        ):
            await self._stop(
                tid, goal, PHASE_COMPLETE, STOP_TEXT_EVIDENCE,
                "纯对话目标，本轮回复已满足，不再续跑",
                runtime.with_changes(current_step=len(_goal_steps(goal))),
            )
            return None

        # 2. Judge. A failing gate short-circuits it entirely.
        if gate.configured and not gate.passed:
            verdict = GoalVerdict(
                done=False,
                reason="deterministic gate rejected the round",
                remaining=(gate.output_tail or "verification gate failed")[-1000:],
            )
            runtime = runtime.with_changes(gate_failures=runtime.gate_failures + 1)
        else:
            verdict = await self._judge.evaluate(
                msg.tenant_id or "", goal, last_turn,
                gate=gate, tool_evidence=tool_evidence,
                user_id=self._owner_id(tid),
            )
            judge_tokens = int(verdict.usage.get("total_tokens") or 0)
            runtime = runtime.with_changes(gate_failures=0)

        runtime = runtime.with_changes(
            tokens_used=runtime.tokens_used + max(0, turn_tokens) + max(0, judge_tokens)
        )

        # 2a. Re-plan every round. The agent's write_todos wins; when no tool
        # update arrived, the verifier may revise the plan from this round's
        # evidence. next_action drives the continuation prompt.
        next_action = (verdict.next_action or verdict.remaining or "").strip()[:500]
        plan_rows = (
            agent_plan
            or verdict.plan
            or _parse_todo_result({"messages": [{"content": tool_evidence}]})
            or None
        )
        plan_changes: dict[str, Any] = {"next_action": next_action}
        if plan_rows:
            for row in plan_rows:
                row.setdefault("round", goal.rounds + 1)
            plan_changes["plan"] = json.dumps(plan_rows, ensure_ascii=False)
            plan_changes["plan_round"] = goal.rounds + 1
        runtime = runtime.with_changes(**plan_changes)

        # 2b. Verifier outage fallback. Some judge models return a completely
        # empty response. When this round produced REAL tool results and the
        # reply shows a concrete deliverable, stop as complete instead of
        # looping forever on "unparsable".
        if (
            verdict.failure_kind
            and saw_tool_result
            and last_turn.strip()
            and _has_completion_evidence(last_turn)
        ):
            await self._stop(
                tid, goal, PHASE_COMPLETE, STOP_EVIDENCE_FALLBACK,
                "判定器响应为空，但本轮工具结果与回复已显示目标产物，按可观察证据判定完成。",
                runtime,
            )
            return None

        # 3. Mechanical rejection overrides any LLM approval, never the reverse.
        done = bool(verdict.done) and not (gate.configured and not gate.passed)
        text_evidence_done = False
        if done and not gate.passed and not saw_tool_result:
            # The verifier reads the last turn. Concrete completion evidence
            # there (install result table, path, version, smoke test) is real
            # evidence too. Requiring an out-of-band artifact made install-style
            # goals impossible to finish and produced 188 "待用。" rounds.
            # Only a FAILED deterministic gate can still veto the verdict.
            text_evidence_done = (
                not gate.configured
                and bool(last_turn.strip())
                and verdict.verdict == "done"
                and len(verdict.reason.strip()) >= 8
            )
            if not text_evidence_done:
                done = False
                verdict = GoalVerdict(
                    done=False, reason="no out-of-band evidence for completion",
                    remaining="run a verification command (/goal gate) or produce tool results",
                )

        # 3b. Explicit verifier verdicts. WAIT parks without burning a round;
        # BLOCKED is a terminal stop that is never reported as success.
        if verdict.verdict == "blocked":
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_VERIFIER_BLOCKED,
                verdict.reason or "verifier reported the goal blocked", runtime,
            )
            return None
        if verdict.verdict == "wait" and runtime.wait_attempts < 3:
            target = verdict.wait_target or {}
            kind = str(target.get("kind") or "seconds").lower()
            if kind not in ("seconds", "pid", "session"):
                kind = "seconds"
            value = str(target.get("value") or "")
            seconds = 60
            if kind == "seconds":
                try:
                    seconds = min(MAX_WAIT_SECONDS, max(5, int(float(value or 60))))
                except (ValueError, TypeError):
                    seconds = 60
            self._store.set_wait_barrier(tid, kind, value, seconds=seconds)
            await self._push_state(tid)
            return None

        # 3c. A gate that keeps failing must not consume the whole round budget.
        if runtime.gate_attempts >= MAX_GATE_ATTEMPTS:
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_GATE_RETRIES,
                f"verification gate failed {runtime.gate_attempts} consecutive rounds",
                runtime,
            )
            return None

        # 4. Failure counters are classified, not lumped together.
        runtime = runtime.with_changes(
            parse_failures=(runtime.parse_failures + 1)
            if verdict.failure_kind == "parse" else 0,
            transport_failures=(runtime.transport_failures + 1)
            if verdict.failure_kind == "transport" else 0,
        )
        if (
            runtime.parse_failures >= PARSE_FAILURE_LIMIT
            or runtime.transport_failures >= TRANSPORT_FAILURE_LIMIT
        ):
            # A verifier outage is a system fault, never a user pause and
            # never a completed goal. Block explicitly with a readable reason.
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_JUDGE_UNAVAILABLE,
                "独立判定连续不可用，已停止自动续跑。这不是完成，也不是你暂停的。",
                runtime,
            )
            return None

        # 5. Done is only legal after a grounded check.
        if done:
            stop = STOP_TEXT_EVIDENCE if text_evidence_done else STOP_CONTRACT_MET
            reason = (
                f"{verdict.reason} (conversational objective, grounded in the reply)"
                if text_evidence_done else verdict.reason
            )
            await self._stop(tid, goal, PHASE_COMPLETE, stop, reason, runtime)
            return None

        # 6. Stall detection. A round with ANY observable signal (text or tool
        # evidence) is progress. Hashing assistant prose alone used to collide
        # on sha256("\n") for tool-only rounds and killed a 17-round news task.
        normalized = _normalized_output(last_turn[-8000:])
        evidence = tool_evidence or ""
        fingerprint = hashlib.sha256(
            (normalized + "\n" + evidence).encode("utf-8", errors="replace")
        ).hexdigest()
        # Identical output is a stall even when it is non-empty. The runaway
        # replied "待用。" for dozens of rounds and kept resetting the counter.
        empty_round = not normalized and not evidence.strip()
        if empty_round or fingerprint == runtime.fingerprint:
            no_progress = runtime.no_progress + 1
        else:
            no_progress = 0
        runtime = runtime.with_changes(
            no_progress=no_progress, fingerprint=fingerprint
        )
        if no_progress >= NO_PROGRESS_LIMIT:
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_NO_PROGRESS,
                f"连续 {no_progress} 轮没有任何文本或工具产出，已停止自动续跑。", runtime,
            )
            return None

        # 7. Four budgets. Cost is left to usage_log (no pricing table here).
        # Rounds are the only hard ceiling. A token ceiling cannot work here:
        # every tool iteration re-sends the whole context, so a healthy research
        # round legitimately burns tens of millions of input tokens. Token
        # limits are opt-in via /goal tokens and never apply to round 1.
        if goal.rounds >= ABSOLUTE_MAX_ROUNDS:
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_SAFETY_LIMIT,
                "已达到安全上限（轮次），自动停止以避免无限续跑。",
                runtime,
            )
            return None
        if goal.max_rounds and goal.rounds >= goal.max_rounds:
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_BUDGET_EXHAUSTED,
                "round budget exhausted", runtime,
            )
            return None
        if runtime.max_seconds and goal.elapsed_seconds >= runtime.max_seconds:
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_WALL_CLOCK,
                "wall-clock budget exhausted", runtime,
            )
            return None
        if (
            runtime.max_tokens
            and goal.rounds >= 2
            and runtime.tokens_used >= runtime.max_tokens
        ):
            await self._stop(
                tid, goal, PHASE_BLOCKED, STOP_TOKEN_BUDGET,
                "token budget exhausted", runtime,
            )
            return None
        if gate.configured and not gate.passed:
            runtime = runtime.with_changes(stop_reason=STOP_GATE_FAILED)
        elif verdict.failure_kind:
            runtime = runtime.with_changes(stop_reason=STOP_JUDGE_UNAVAILABLE)
        elif not done and verdict.done:
            runtime = runtime.with_changes(stop_reason=STOP_NO_EVIDENCE)

        # 8. CAS: two clients can never both start the same round.
        if not self._store.bump_round(
            tid,
            expected_revision=goal.revision,
            remaining=verdict.remaining or gate.output_tail[-1000:],
            reason=verdict.reason or "verification gate failed",
        ):
            logger.info("goal round already claimed thread=%s revision=%s", tid, goal.revision)
            return None

        next_round = goal.rounds + 1
        runtime = runtime.with_changes(
            round=next_round,
            revision=goal.revision,
            current_step=verdict.current_step or runtime.current_step,
        )
        self._store.set_runtime(tid, runtime)

        kick = goal.rounds == 0
        objective_text = _objective_for_prompt(goal.objective, msg.text or "")
        contract = _contract_block(goal)
        steps = _steps_block(goal, runtime)
        prompt = (
            _KICK_PROMPT.format(
                objective=objective_text,
                contract=contract,
                steps=steps,
                max_rounds=goal.max_rounds,
            )
            if kick
            else _CONTINUE_PROMPT.format(
                contract=contract,
                steps=steps,
                current_step=runtime.current_step or 1,
                next_action=next_action or "(none recorded)",
                rounds=next_round,
                max_rounds=goal.max_rounds,
                remaining=verdict.remaining or gate.output_tail[-1000:] or "(nothing specific recorded)",
                reason=verdict.reason or (gate.output_tail[-500:] or "no note"),
            )
        )
        await self._push_state(tid)
        await self._push_round(tid, next_round, verdict.reason, verdict.remaining)
        if tid:
            self._active_rounds[tid] = (next_round, goal.revision)
            self._active_goal_ids[tid] = runtime.goal_id
        return self._continuation_message(msg, prompt, tid)

    async def _push_round(
        self,
        thread_id: str,
        round_number: int,
        reason: str,
        remaining: str,
    ) -> None:
        """Feed the floating progress window one real iteration row."""
        try:
            gateway = getattr(self._processor, "_gateway", None)
            hub = getattr(gateway, "ws_hub", None)
            if hub is None:
                return
            await hub.push_to_thread(
                thread_id,
                {
                    "type": "goal.receipt",
                    "thread_id": thread_id,
                    "kind": "round",
                    "round": round_number,
                    "body": (remaining or reason or "本轮已执行")[:300],
                },
            )
        except Exception:
            logger.debug("goal.round push failed thread=%s", thread_id, exc_info=True)

    async def _stop(
        self,
        thread_id: str,
        goal: GoalState,
        phase: str,
        stop_reason: str,
        reason: str,
        runtime: GoalRuntime,
    ) -> None:
        self._store.set_phase(
            thread_id, phase, reason=reason, stop_reason=stop_reason, runtime=runtime
        )
        GOAL_ACTIVATION.disarm(thread_id)
        await self._push_state(thread_id)
        if phase != PHASE_ACTIVE and not runtime.wrapup_done:
            # One structured closing receipt per lifecycle, including system
            # faults. The user must always see WHY the loop stopped.
            self._store.set_runtime(
                thread_id,
                runtime.with_changes(stop_reason=stop_reason, wrapup_done=1),
            )
            await self._push_receipt(thread_id, phase, stop_reason, reason, goal)

    async def _kick_new_objective(
        self, msg: InboundMessage, goal: GoalState, tid: str
    ) -> InboundMessage | None:
        if not self._store.bump_round(
            tid, expected_revision=goal.revision,
            remaining="", reason="new objective kickoff",
        ):
            return None
        runtime = goal.runtime.with_changes(
            round=1, revision=goal.revision, wrapup_done=0
        )
        self._store.set_runtime(tid, runtime)
        prompt = _KICK_PROMPT.format(
            objective=goal.objective,
            contract=_contract_block(goal),
            steps=_steps_block(goal),
            max_rounds=goal.max_rounds,
        )
        await self._push_state(tid)
        self._active_rounds[tid] = (1, goal.revision)
        self._active_goal_ids[tid] = runtime.goal_id
        kickoff = self._continuation_message(msg, prompt, tid)
        kick_meta = dict(kickoff.metadata or {})
        kick_meta["goal_kick"] = True
        return kickoff.model_copy(update={"metadata": kick_meta})

    async def _resume_round(
        self, msg: InboundMessage, goal: GoalState, tid: str
    ) -> InboundMessage | None:
        """`/goal resume` starts the next round instead of only flipping phase.

        Previously the command cleared the blocked phase but nothing ran until
        the user typed an unrelated message, so it looked like a no-op.
        """
        if tid in self._active_rounds:
            # A round is already streaming; never start a second one.
            await self._push_state(tid)
            return None
        if goal.max_rounds and goal.rounds >= goal.max_rounds:
            await self._push_state(tid)
            return None
        if not self._store.bump_round(
            tid,
            expected_revision=goal.revision,
            remaining="",
            reason="resumed by user",
        ):
            return None
        next_round = goal.rounds + 1
        runtime = goal.runtime.with_changes(
            round=next_round,
            revision=goal.revision,
            stop_reason="",
            wrapup_done=0,
            no_progress=0,
            parse_failures=0,
            transport_failures=0,
        )
        self._store.set_runtime(tid, runtime)
        prompt = _CONTINUE_PROMPT.format(
            contract=_contract_block(goal),
            steps=_steps_block(goal, runtime),
            current_step=runtime.current_step or 1,
            next_action=runtime.next_action or "(none recorded)",
            rounds=next_round,
            max_rounds=goal.max_rounds,
            remaining=goal.remaining or "(nothing specific recorded)",
            reason="resumed by the user; continue from the current workspace state",
        )
        await self._push_state(tid)
        await self._push_round(
            tid, next_round, "resumed by the user", goal.remaining
        )
        self._active_rounds[tid] = (next_round, goal.revision)
        self._active_goal_ids[tid] = runtime.goal_id
        return self._continuation_message(msg, prompt, tid)

    async def _push_receipt(
        self,
        thread_id: str,
        phase: str,
        stop_reason: str,
        reason: str,
        goal: GoalState,
    ) -> None:
        try:
            gateway = getattr(self._processor, "_gateway", None)
            hub = getattr(gateway, "ws_hub", None)
            if hub is None:
                return
            await hub.push_to_thread(
                thread_id,
                {
                    "type": "goal.receipt",
                    "thread_id": thread_id,
                    "kind": (
                        "complete" if phase == PHASE_COMPLETE
                        else "blocked" if phase == PHASE_BLOCKED
                        else "paused"
                    ),
                    "stop_reason": stop_reason,
                    "body": reason[:600],
                    "objective": goal.objective[:400],
                    "rounds": goal.rounds,
                },
            )
        except Exception:
            logger.debug("goal.receipt push failed thread=%s", thread_id, exc_info=True)

    # -- helpers ---------------------------------------------------------------

    def _owner_id(self, thread_id: str) -> int:
        try:
            row = self._processor._thread_registry.get_thread(thread_id)
            return int(row.user_id) if row is not None else 0
        except Exception:
            return 0

    async def _run_gate(
        self, msg: InboundMessage, goal: GoalState, runtime: GoalRuntime
    ) -> GoalGateResult:
        if not goal.gate:
            return GoalGateResult(configured=False, passed=False)
        cwd: str | None = None
        try:
            agent = self._processor._agent_manager.get_agent(msg.tenant_id or "")
            workspace = getattr(agent, "workspace", None)
            cwd = str(workspace) if workspace else None
        except Exception:
            cwd = None
        return await run_goal_gate(goal.gate, cwd=cwd, timeout=runtime.gate_timeout)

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
        # Only the first round after setting an objective is a kickoff. The
        # marker must not leak into every later continuation round.
        meta.pop("goal_kick", None)
        meta["thread_id"] = thread_id
        meta["goal_continuation"] = True
        context = self.round_context(thread_id) or (0, 0)
        meta["goal_round"] = context[0]
        meta["goal_revision"] = context[1]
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
