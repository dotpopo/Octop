"""Deterministic verification gate for session goals.

Why this exists: an LLM judge that only reads the agent's own prose is an
in-band signal. Controlled experiments on agent loops found self-reported
progress to be uninformative (agents claimed progress every round while a
majority of measured deltas were zero or negative), and even a strong in-band
judge reading full artifacts, diffs and its own history misjudged real
regressions. The fix is *grounding*, not a better rubric: the completion check
must read something the executing agent cannot fake with text.

So a goal may carry a shell command (a test, a build, a file assertion). It runs
*before* the judge. Failure short-circuits the judge entirely (saving a model
call) and the output tail becomes the next round's instruction. A mechanical
rejection always overrides an LLM approval, never the reverse.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass

from octop.infra.agents.goal.types import GATE_OUTPUT_CHARS, MAX_GATE_CHARS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GoalGateResult:
    configured: bool
    passed: bool
    exit_code: int | None = None
    output_tail: str = ""
    timed_out: bool = False
    error: str = ""

    @property
    def label(self) -> str:
        if not self.configured:
            return "NOT CONFIGURED"
        if self.timed_out:
            return "TIMEOUT"
        return "PASS" if self.passed else f"FAIL (exit {self.exit_code})"

    def as_evidence(self) -> str:
        if not self.configured:
            return "No deterministic gate configured."
        parts = [self.label]
        if self.output_tail:
            parts.append(self.output_tail)
        return "\n".join(parts)


def normalize_gate(command: str) -> str:
    """Trim and bound a user-supplied gate command. Empty means "no gate"."""
    return " ".join((command or "").split())[:MAX_GATE_CHARS]


async def run_goal_gate(
    command: str, *, cwd: str | None = None, timeout: int = 120
) -> GoalGateResult:
    """Run one deterministic check with a hard wall-clock bound."""
    gate = normalize_gate(command)
    if not gate:
        return GoalGateResult(configured=False, passed=False)
    budget = max(1, min(600, int(timeout or 120)))
    # Running a relative gate in the wrong directory can pass a failing goal.
    # Hermes treats a missing declared workspace as a refusal; do the same.
    if cwd and not os.path.isdir(cwd):
        return GoalGateResult(
            configured=True, passed=False, error="workspace_unavailable",
            output_tail=f"verification workspace is not a directory on this host: {cwd}",
        )
    try:
        proc = await asyncio.create_subprocess_shell(
            gate,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=cwd,
        )
        try:
            raw, _ = await asyncio.wait_for(proc.communicate(), timeout=budget)
        except asyncio.TimeoutError:
            proc.kill()
            try:
                await proc.wait()
            except Exception:
                pass
            return GoalGateResult(
                configured=True, passed=False, timed_out=True,
                output_tail=f"gate exceeded {budget}s and was killed",
            )
        text = (raw or b"").decode("utf-8", errors="replace").strip()
        tail = text[-GATE_OUTPUT_CHARS:]
        code = proc.returncode
        return GoalGateResult(
            configured=True,
            passed=code == 0,
            exit_code=code,
            output_tail=tail,
        )
    except Exception as exc:  # a broken gate must never break the turn loop
        logger.warning("goal gate failed to run: %s", exc)
        return GoalGateResult(
            configured=True, passed=False, error=type(exc).__name__,
            output_tail=f"gate could not run: {type(exc).__name__}: {exc}",
        )
