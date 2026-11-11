"""Independent completion check for session goals.

The executing agent cannot mark a goal complete by itself. After each round we
ask a separate LLM call (no tools, no checkpoint writes) whether the objective
is actually met. Any failure degrades to "not done" so a goal is never closed
because the judge was unavailable.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from octop.infra.agents.goal.types import GoalState, GoalVerdict

logger = logging.getLogger(__name__)

_JUDGE_SYSTEM = """You are an independent goal completion verifier.
Decide whether the stated objective is FULLY achieved based on the last agent turn.

Rules:
- Be conservative. Partial progress, a plan, or a promise to continue is NOT done.
- If the agent says it is done but shows no evidence, answer done=false.
- Ignore tool chatter and focus on observable results.
- Answer with a single JSON object only, no markdown, no extra text:
  {"done": true|false, "reason": "<short>", "remaining": "<what is still missing>"}
"""

_JUDGE_TEMPLATE = """OBJECTIVE:
{objective}

ROUNDS USED: {rounds}/{max_rounds}
PREVIOUSLY KNOWN REMAINING WORK:
{remaining}

LAST AGENT TURN (truncated):
{last_turn}

Is the objective fully achieved?"""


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
    if not isinstance(payload, dict) or not isinstance(payload.get("done"), bool):
        return None
    return GoalVerdict(
        done=bool(payload["done"]),
        reason=str(payload.get("reason") or "")[:500],
        remaining=str(payload.get("remaining") or "")[:1000],
    )


class GoalJudge:
    """Builds a one-shot chat model from the shared harness factory."""

    def __init__(self, agent_manager: Any) -> None:
        self._agent_manager = agent_manager

    def _chat_model(self, agent_id: str) -> Any:
        agent = self._agent_manager.get_agent(agent_id)
        config = getattr(agent, "config", None)
        pick = getattr(config, "pick_default_model_ref", None)
        model_ref = pick() if callable(pick) else None
        if not model_ref:
            raise RuntimeError("no default model ref for goal judge")
        harness = getattr(self._agent_manager, "harness_manager", None)
        factory = getattr(harness, "shared_factory", None)
        if callable(factory):
            factory = factory()
        if factory is None:
            raise RuntimeError("shared model factory unavailable")
        return factory.get_chat_model(model_ref)

    async def evaluate(
        self,
        agent_id: str,
        goal: GoalState,
        last_turn: str,
    ) -> GoalVerdict:
        try:
            model = self._chat_model(agent_id)
            prompt = _JUDGE_TEMPLATE.format(
                objective=goal.objective,
                rounds=goal.rounds,
                max_rounds=goal.max_rounds,
                remaining=goal.remaining or "(none recorded)",
                last_turn=(last_turn or "(no assistant output captured)")[-12000:],
            )
            response = await model.ainvoke(
                [SystemMessage(content=_JUDGE_SYSTEM), HumanMessage(content=prompt)]
            )
            content = getattr(response, "content", "")
            if isinstance(content, list):
                content = "".join(
                    str(part.get("text", "")) if isinstance(part, dict) else str(part)
                    for part in content
                )
            verdict = _parse_verdict(str(content))
            if verdict is None:
                logger.warning("goal judge returned unparsable output thread=%s", goal.thread_id)
                return GoalVerdict(done=False, reason="judge output unparsable", available=False)
            return verdict
        except Exception as exc:  # judge must never break the turn loop
            logger.warning("goal judge unavailable agent=%s: %s", agent_id, exc)
            return GoalVerdict(done=False, reason="judge unavailable", available=False)
