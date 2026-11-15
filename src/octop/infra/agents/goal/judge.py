"""Independent, grounded completion check for session goals.

Two design rules from the goal-mode comparison research are applied here:

1. The judge must read out-of-band evidence, not only the agent's prose. An
   in-band judge reading artifacts, diffs and its own history still accepted
   real regressions and rejected real improvements; the same judge on a
   boundary task with verifiable artifacts showed no such failure.
2. Output order is a stronger intervention than rubric wording. Emitting a
   score token first makes the model commit and then rationalise it. The schema
   below puts ``reason`` and ``remaining`` first and ``done`` LAST.

The judge is a one-shot model call with no tools and no checkpoint writes. Its
tokens are metered as ``source=goal_judge``; parse and transport failures are
classified separately so the driver can pause instead of silently burning the
whole round budget.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage

from octop.infra.agents.goal.gate import GoalGateResult
from octop.infra.agents.goal.types import (
    JUDGE_TIMEOUT_SECONDS,
    TOOL_EVIDENCE_CHARS,
    GoalState,
    GoalVerdict,
)
from octop.infra.gateway.process.usage_record import record_turn_usage

logger = logging.getLogger(__name__)

# NOTE: rationale first, verdict LAST. Do not reorder this schema.
_JUDGE_SYSTEM = """You are an independent goal completion verifier.
Judge only from OBSERVABLE EVIDENCE below. The agent's own claims are not evidence.

Priority of evidence:
1. DETERMINISTIC GATE output (a real command with a real exit code).
2. Structured TOOL RESULTS emitted during the round.
3. LAST AGENT TURN (supporting context only; never sufficient on its own).

Rules:
- If the gate FAILED or TIMED OUT, done must be false.
- If there is no observable evidence that the objective is met, done must be false.
- Partial progress, a plan, or a promise to continue is NOT done.
- A purely conversational objective (reply with text, explain something) can
  be done with only the LAST AGENT TURN as evidence. In that case quote the
  concrete part of the reply that satisfies the objective in "reason".
- Concrete, verifiable completion evidence IN the last agent turn also counts:
  an installed path, version, a result table, smoke-test output, or a quoted
  deliverable. If the objective was "install X" and the turn shows the install
  result with a path and valid/verified status, judge done. Do NOT keep
  continuing a goal whose deliverable is already shown.
- Choose one verdict: done, blocked, continue, or wait. If unsure, continue.
  * blocked: the objective cannot be reached, explain precisely why.
  * wait: only for background work this round started itself.
- Also report "current_step": the 1-based step the evidence shows we are on.
- "next_action" is the single concrete thing the next round should do. It
  becomes the next round's instruction, so re-plan based on THIS round's
  evidence, not on the original guess. Empty when done or blocked.
- "plan" is the current step list as objects with "text" and "status"
  (pending / in_progress / completed). Revise it freely: add newly discovered
  work, drop steps that turned out irrelevant, and mark finished ones. It is
  rewritten every round, never frozen. If the agent already emitted a
  write_todos tool call this round, you may leave "plan" empty.
- Answer with ONE JSON object, no markdown, no extra text.
- Field order: "reason" first, then "remaining", then "verdict", "done" LAST.
  {"reason": "<short justification grounded in the evidence>",
   "remaining": "<concrete work still missing, empty if done>",
   "verdict": "done|blocked|continue|wait",
   "current_step": 1,
   "next_action": "<concrete next step>",
   "plan": [{"text": "<step>", "status": "in_progress"}],
   "done": true|false}
"""

_JUDGE_TEMPLATE = """OBJECTIVE:
{objective}

COMPLETION CONTRACT (a stop_when hit means blocked, not done):
{contract}

PLANNED STEPS:
{steps}

ROUNDS USED: {rounds}/{max_rounds}
PREVIOUSLY KNOWN REMAINING WORK:
{remaining}

--- OBSERVABLE EVIDENCE ---
DETERMINISTIC GATE:
{gate}

STRUCTURED TOOL RESULTS FROM THIS ROUND (truncated):
{tool_evidence}
--- END EVIDENCE ---

LAST AGENT TURN (supporting context, truncated):
{last_turn}

Always include "next_action" and "plan" keys. On continue they must be
non-empty because they drive the next round. On done they may be empty.

Write the JSON object in the required order. Remember: "done" goes last."""


def _parse_verdict(raw: str) -> GoalVerdict | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    # Fail open on partial output. A missing or oddly shaped verdict must not
    # be counted as a verifier failure and must never stop the goal.
    raw_verdict = str(
        payload.get("verdict") or payload.get("status") or ""
    ).strip().lower()
    raw_verdict = {
        "完成": "done", "已完成": "done", "达成": "done",
        "继续": "continue", "阻塞": "blocked", "等待": "wait",
        "completed": "done", "success": "done", "failed": "blocked",
    }.get(raw_verdict, raw_verdict)
    done_raw = payload.get("done")
    if done_raw is None:
        done_raw = payload.get("is_done") or payload.get("complete")
    if raw_verdict not in {"done", "blocked", "continue", "wait"}:
        if isinstance(done_raw, bool):
            raw_verdict = "done" if done_raw else "continue"
        elif str(done_raw).strip().lower() in ("true", "false"):
            raw_verdict = "done" if str(done_raw).strip().lower() == "true" else "continue"
        else:
            raw_verdict = "continue"
    done = raw_verdict == "done"
    if isinstance(done_raw, bool):
        # A mechanical false always wins over a claimed done.
        done = done and done_raw
    wait_target = payload.get("wait_target")
    if not isinstance(wait_target, dict):
        wait_target = None
    try:
        current_step = max(0, int(payload.get("current_step") or 0))
    except (ValueError, TypeError):
        current_step = 0
    plan: list[dict[str, str]] = []
    raw_plan = payload.get("plan")
    if isinstance(raw_plan, list):
        for item in raw_plan[:12]:
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("content") or "").strip()
            else:
                text = str(item).strip()
            if not text:
                continue
            status = (
                str(item.get("status") or "pending").lower()
                if isinstance(item, dict) else "pending"
            )
            if status not in ("pending", "in_progress", "completed"):
                status = "pending"
            plan.append({"text": text[:200], "status": status})
    return GoalVerdict(
        done=done,
        reason=str(payload.get("reason") or "")[:500],
        remaining=str(payload.get("remaining") or "")[:1000],
        verdict=raw_verdict,
        wait_target=wait_target,
        current_step=current_step,
        next_action=str(payload.get("next_action") or "")[:500],
        plan=plan,
    )


_CONTRACT_LABELS = {
    "outcome": "Expected outcome",
    "verification": "How to verify",
    "constraints": "Constraints",
    "boundaries": "Boundaries",
    "stop_when": "Stop when",
}


def _render_steps(goal: GoalState) -> str:
    """Numbered plan extracted from the objective, one line per step."""
    try:
        raw = json.loads(goal.runtime.contract or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        return "(none declared)"
    value = str(raw.get("steps") or "").strip()
    if not value:
        return "(none declared)"
    return "\n".join(
        f"{i}. {line.strip()[:200]}"
        for i, line in enumerate(value.splitlines(), start=1)
        if line.strip()
    )


def _render_contract(goal: GoalState) -> str:
    """Human-readable contract block, empty when no structured fields exist."""
    try:
        raw = json.loads(goal.runtime.contract or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        return "(none declared)"
    lines = [
        f"- {label}: {str(raw.get(key) or '').strip()[:500]}"
        for key, label in _CONTRACT_LABELS.items()
        if str(raw.get(key) or "").strip()
    ]
    return "\n".join(lines) if lines else "(none declared)"


def _response_text(response: Any) -> str:
    """Some model factories return a plain JSON string, others a LangChain
    message, and reasoning models leave content empty. Assuming a message
    object here silently discarded the whole verifier verdict and made the
    goal loop forever on "unparsable"."""
    if isinstance(response, str):
        return response.strip()
    raw = getattr(response, "content", "")
    if isinstance(raw, list):
        for part in raw:
            if isinstance(part, dict):
                for key in ("thinking", "reasoning_content", "reasoning"):
                    value = part.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
        text = "".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part)
            for part in raw
        ).strip()
    elif isinstance(raw, dict):
        text = str(raw.get("text") or raw.get("content") or "").strip()
    else:
        text = str(raw or "").strip()
    if text:
        return text
    for holder in (
        getattr(response, "additional_kwargs", None),
        getattr(response, "response_metadata", None),
    ):
        if isinstance(holder, dict):
            for key in (
                "reasoning_content", "thinking", "reasoning",
                "content", "text", "output",
            ):
                value = holder.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return ""


def _extract_usage(response: Any) -> dict[str, Any]:
    """Normalise LangChain usage metadata into a record_turn_usage-shaped dict."""
    raw: dict[str, Any] = {}
    meta = getattr(response, "usage_metadata", None)
    if isinstance(meta, dict):
        raw.update(meta)
    response_meta = getattr(response, "response_metadata", None)
    if isinstance(response_meta, dict):
        wire = response_meta.get("token_usage") or response_meta.get("usage")
        if isinstance(wire, dict):
            raw.update(wire)
    if not raw:
        return {}
    return {
        "model": str(
            (response_meta or {}).get("model_name")
            or (response_meta or {}).get("model")
            or ""
        )
        if isinstance(response_meta, dict)
        else "",
        "input_tokens": int(raw.get("input_tokens") or raw.get("prompt_tokens") or 0),
        "output_tokens": int(
            raw.get("output_tokens") or raw.get("completion_tokens") or 0
        ),
        "total_tokens": int(raw.get("total_tokens") or 0),
        "model_calls": 1,
    }


class GoalJudge:
    """One-shot verifier built from the live agent's own model factory."""

    def __init__(self, agent_manager: Any, usage_repo: Any = None) -> None:
        self._agent_manager = agent_manager
        self._usage_repo = usage_repo

    def _chat_model(self, agent_id: str) -> Any:
        agent = self._agent_manager.get_agent(agent_id)
        config = getattr(agent, "config", None)
        pick = getattr(config, "pick_default_model_ref", None)
        model_ref = pick() if callable(pick) else None
        if not model_ref:
            raise RuntimeError("no default model ref for goal judge")
        # Proven pattern used by proactive/service.py: the live agent already
        # owns a bound factory, so no shared_factory / callable heuristics.
        factory = getattr(agent, "model_factory", None)
        getter = getattr(factory, "get", None)
        if callable(getter):
            return getter(model_ref)
        harness = getattr(self._agent_manager, "harness_manager", None)
        shared = getattr(harness, "shared_factory", None)
        getter = getattr(shared, "get_chat_model", None)
        if callable(getter):
            return getter(model_ref)
        raise RuntimeError("shared model factory unavailable")

    async def evaluate(
        self,
        agent_id: str,
        goal: GoalState,
        last_turn: str,
        *,
        gate: GoalGateResult,
        tool_evidence: str = "",
        user_id: int = 0,
    ) -> GoalVerdict:
        try:
            model = self._chat_model(agent_id)
            prompt = _JUDGE_TEMPLATE.format(
                objective=goal.objective,
                contract=_render_contract(goal),
                steps=_render_steps(goal),
                rounds=goal.rounds,
                max_rounds=goal.max_rounds,
                remaining=goal.remaining or "(none recorded)",
                gate=gate.as_evidence(),
                tool_evidence=(tool_evidence or "(none observed)")[-TOOL_EVIDENCE_CHARS:],
                last_turn=(last_turn or "(no assistant output captured)")[-12000:],
            )
            # Some OpenAI-compatible gateways return an empty response when a
            # separate SystemMessage is present. Fold the rubric into one user
            # message so the verifier works on those providers too.
            judge_input = f"{_JUDGE_SYSTEM}\n\n{prompt}"
            response = await asyncio.wait_for(
                model.ainvoke([HumanMessage(content=judge_input)]),
                timeout=JUDGE_TIMEOUT_SECONDS,
            )
            usage = _extract_usage(response)
            self._meter(agent_id, goal, user_id, usage)
            raw_text = _response_text(response)
            verdict = _parse_verdict(raw_text)
            if verdict is None:
                # One short retry with a minimal schema before giving up.
                try:
                    retry = await asyncio.wait_for(
                        model.ainvoke(
                            [
                                HumanMessage(
                                    content=(
                                        "Return exactly one JSON object and nothing else: "
                                        '{"reason":"...","remaining":"...",'
                                        '"verdict":"done|blocked|continue|wait","done":true|false}. '
                                        "If the goal's deliverable is already shown in the "
                                        "evidence, verdict must be done.\n\n"
                                        + prompt
                                    )
                                )
                            ]
                        ),
                        timeout=JUDGE_TIMEOUT_SECONDS,
                    )
                    raw_text = _response_text(retry)
                    verdict = _parse_verdict(raw_text)
                except Exception:
                    logger.debug("goal judge retry failed thread=%s", goal.thread_id)
            if verdict is None:
                logger.warning(
                    "goal judge unparsable thread=%s raw=%r",
                    goal.thread_id,
                    raw_text[:300],
                )
                verdict = GoalVerdict(
                    done=False,
                    reason=(
                        f"judge output unparsable: {raw_text[:80]!r} "
                        f"resp={type(response).__name__}:{repr(response)[:160]}"
                    ),
                    remaining="",
                    available=False,
                    # Fail open for THIS round, but count the failure so the
                    # driver stops after a streak instead of looping forever.
                    failure_kind="parse",
                    usage=usage,
                    verdict="continue",
                )
            return GoalVerdict(
                done=verdict.done,
                reason=verdict.reason,
                remaining=verdict.remaining,
                usage=usage,
                verdict=verdict.verdict,
                wait_target=verdict.wait_target,
                current_step=verdict.current_step,
                next_action=verdict.next_action,
                plan=verdict.plan,
            )
        except Exception as exc:  # judge must never break the turn loop
            logger.warning("goal judge unavailable agent=%s: %s", agent_id, exc)
            return GoalVerdict(
                done=False, reason="judge unavailable", available=False,
                failure_kind="transport",
            )

    def _meter(
        self,
        agent_id: str,
        goal: GoalState,
        user_id: int,
        usage: dict[str, Any],
    ) -> None:
        """Judge calls are real billable model calls; never leave them invisible."""
        if self._usage_repo is None or not usage or not user_id:
            return
        record_turn_usage(
            self._usage_repo,
            agent_id=agent_id,
            user_id=user_id,
            thread_id=goal.thread_id,
            usage=usage,
            source="goal_judge",
            goal_round=goal.rounds,
            goal_revision=goal.revision,
        )
