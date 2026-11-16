"""/goal — session-scoped goal control command.

A goal is state, not a prompt: these handlers write the goal columns on the
thread row. Automatic round continuation lives in
``octop.infra.agents.goal.driver.GoalTurnDriver``.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from octop_harness.slash import SlashCommand, SlashSink

from octop.i18n.domains.slash import tr
from octop.infra.agents.goal import (
    DEFAULT_MAX_ROUNDS,
    GOAL_ACTIVATION,
    MAX_ROUNDS_CAP,
    PHASE_ACTIVE,
    PHASE_COMPLETE,
    PHASE_PAUSED,
    GoalStore,
)
from octop.infra.agents.goal.gate import normalize_gate
from octop.infra.agents.goal.types import (
    GOAL_RECEIPT_MARK,
    MAX_WAIT_SECONDS,
    STOP_MANUAL_COMPLETE,
)
from octop.infra.gateway.slash.ctx import SlashCtx, ensure_thread_id, lang_of
from octop.infra.gateway.slash.types import GatewayHandler

if TYPE_CHECKING:
    from octop.infra.gateway.slash.dispatcher import SlashDispatcher


# Only these verbs mutate state that a running round is about to read again.
# A fresh objective, pause and clear are explicit resets: refusing them while
# a goal loop is streaming made /goal unusable for the entire run, because an
# autonomous goal almost always has an active turn.
_BUSY_GUARDED_VERBS = frozenset(
    {"max", "gate", "wall", "tokens"}
)


def _turn_active(ctx: SlashCtx, thread_id: str) -> bool:
    hub = ctx.ws_hub
    if hub is None:
        return False
    try:
        return bool(hub.is_turn_active(thread_id))
    except Exception:
        return False


async def _push(ctx: SlashCtx, thread_id: str, store: GoalStore) -> None:
    if ctx.ws_hub is None:
        return
    state = store.get(thread_id)
    if state is None:
        return
    try:
        await ctx.ws_hub.push_to_thread(
            thread_id,
            {"type": "goal.updated", "thread_id": thread_id, "goal": state.as_dict()},
        )
    except Exception:
        pass


async def cmd_goal(
    d: SlashDispatcher, cmd: SlashCommand, ctx: SlashCtx, sink: SlashSink
) -> None:
    lang = lang_of(ctx)
    thread_id = await ensure_thread_id(ctx)
    store = GoalStore(ctx.thread_registry)

    async def say(line: str) -> None:
        # IM channels keep the plain text. The dashboard hides the marked
        # message entirely and shows it in a floating progress window instead.
        await sink.text(f"{GOAL_RECEIPT_MARK}{line}")
        if ctx.ws_hub is not None:
            try:
                await ctx.ws_hub.push_to_thread(
                    thread_id,
                    {
                        "type": "goal.receipt",
                        "thread_id": thread_id,
                        "kind": "command",
                        "body": line,
                    },
                )
            except Exception:
                pass

    raw = (cmd.args or "").strip()
    verb, _, rest = raw.partition(" ")
    verb = verb.lower()
    rest = rest.strip()
    state = store.get(thread_id)

    # Nothing, or an explicit status request: show the current goal.
    if not verb or verb in ("status", "show", "help"):
        if state is None:
            await say(tr("goal.empty", lang))
            await say(tr("goal.usage", lang))
            return
        zh = str(lang or "").lower().startswith("zh")
        if state.max_rounds:
            round_label = (
                f"第 {state.rounds}/{state.max_rounds} 轮"
                if zh else f"round {state.rounds}/{state.max_rounds}"
            )
        else:
            round_label = (
                f"第 {state.rounds} 轮 · 不限轮次"
                if zh else f"round {state.rounds} · no round cap"
            )
        await say(
            tr(
                "goal.status",
                lang,
                phase=state.phase,
                objective=state.objective,
                round_label=round_label,
            )
        )
        await say(
            tr(
                "goal.budget",
                lang,
                round_label=round_label,
                tokens=state.runtime.tokens_used,
                max_tokens=state.runtime.max_tokens,
                seconds=state.elapsed_seconds,
                max_seconds=state.runtime.max_seconds,
            )
        )
        if state.gate:
            await say(tr("goal.gate", lang, text=state.gate))
        if state.runtime.stop_reason:
            await say(
                tr("goal.stop_reason", lang, text=state.runtime.stop_reason)
            )
        if state.remaining:
            await say(tr("goal.remaining", lang, text=state.remaining))
        if state.last_reason:
            await say(tr("goal.last_reason", lang, text=state.last_reason))
        await say(
            tr("goal.armed", lang)
            if state.armed
            else tr("goal.disarmed", lang)
        )
        return

    # User-confirmed completion. A stale goal can be closed as done instead
    # of staying "active" forever. Only the user can assert this terminal
    # state; the driver never invents it.
    if verb == "done":
        if state is None:
            await say(tr("goal.empty", lang))
            return
        if state.phase == PHASE_COMPLETE:
            await say(tr("goal.already_done", lang))
            return
        store.set_phase(
            thread_id,
            PHASE_COMPLETE,
            reason="用户确认目标已完成",
            stop_reason=STOP_MANUAL_COMPLETE,
        )
        await _push(ctx, thread_id, store)
        await say(tr("goal.done", lang))
        return

    # Budget / gate changes are refused while a turn is streaming. Objective
    # replacement, pause and clear stay available so a running goal can always
    # be redirected or stopped.
    # Budget / gate changes are refused while a turn is streaming. The slash
    # command itself always runs inside a turn, so the hub check alone made
    # every budget command look busy; a goal that is merely ACTIVE is the real
    # signal that another round is in flight.
    turn_running = (
        _turn_active(ctx, thread_id)
        and state is not None
        and state.phase == PHASE_ACTIVE
    )
    if verb in _BUSY_GUARDED_VERBS and turn_running:
        await say(tr("goal.busy", lang))
        return

    if verb == "pause":
        if state is None or not state.active:
            await say(tr("goal.not_active", lang))
            return
        store.set_phase(thread_id, PHASE_PAUSED, reason="paused by user", stop_reason="paused_by_user")
        await _push(ctx, thread_id, store)
        await say(tr("goal.paused", lang))
        return

    if verb == "resume":
        if state is None:
            await say(tr("goal.empty", lang))
            return
        if state.phase == PHASE_COMPLETE:
            await say(tr("goal.already_done", lang))
            return
        if state.max_rounds and state.rounds >= state.max_rounds:
            await say(tr("goal.resume_no_budget", lang, max_rounds=state.max_rounds))
            return
        # Clear the terminal stop markers first, otherwise the window keeps
        # rendering "safety limit reached" even though the goal is running again.
        runtime = state.runtime
        lifted_cap = False
        if runtime.max_tokens and runtime.tokens_used >= runtime.max_tokens:
            # Goals created under the old 500k default would re-block on the
            # very next round. An explicit resume lifts an exhausted token cap;
            # /goal tokens can put one back.
            runtime = runtime.with_changes(max_tokens=0)
            lifted_cap = True
        # The wall clock is measured from started_at, so a goal resumed hours
        # later trips "wall-clock budget exhausted" on its first check. Resume
        # means "keep working now", so it opens a fresh window.
        runtime = runtime.with_changes(started_at=int(time.time()))
        store.set_runtime(
            thread_id,
            runtime.with_changes(
                stop_reason="",
                wrapup_done=0,
                no_progress=0,
                parse_failures=0,
                transport_failures=0,
            ),
        )
        if state.phase != PHASE_ACTIVE:
            store.set_phase(thread_id, PHASE_ACTIVE, reason="resumed by user")
        GOAL_ACTIVATION.arm(thread_id)
        await _push(ctx, thread_id, store)
        await say(tr("goal.resumed", lang))
        if lifted_cap:
            await say(tr("goal.resume_cap_lifted", lang))
        return

    if verb == "clear":
        store.clear(thread_id)
        if ctx.ws_hub is not None:
            try:
                await ctx.ws_hub.push_to_thread(
                    thread_id,
                    {"type": "goal.updated", "thread_id": thread_id, "goal": None},
                )
            except Exception:
                pass
        await say(tr("goal.cleared", lang))
        return

    # One command to inspect or change all budgets. Individual /goal max,
    # /goal tokens and /goal wall still work; this is the discoverable entry.
    if verb == "config":
        if state is None:
            await say(tr("goal.empty", lang))
            return
        rt = state.runtime
        if not rest:
            await say(
                tr(
                    "goal.config_show", lang,
                    max_rounds=state.max_rounds,
                    tokens=rt.max_tokens,
                    wall=rt.max_seconds,
                    gate=state.gate or tr("goal.config_none", lang),
                )
            )
            await say(tr("goal.config_usage", lang))
            return
        applied: list[str] = []
        for token in rest.split():
            key, sep, value = token.partition("=")
            key = key.lower().strip()
            if not sep or not value.isdigit():
                continue
            number = int(value)
            if key == "max" and number >= 1:
                store.set_max_rounds(thread_id, number)
                applied.append(f"max={min(number, MAX_ROUNDS_CAP)}")
            elif key == "tokens" and number >= 0:
                store.set_token_budget(thread_id, number)
                applied.append(f"tokens={number}")
            elif key == "wall" and number >= 1:
                store.set_wall_budget(thread_id, number)
                applied.append(f"wall={number}s")
        if not applied:
            await say(tr("goal.config_usage", lang))
            return
        await _push(ctx, thread_id, store)
        await say(tr("goal.config_set", lang, items=", ".join(applied)))
        return

    if verb == "max":
        try:
            value = int(rest)
        except ValueError:
            await say(tr("goal.max_usage", lang, cap=MAX_ROUNDS_CAP))
            return
        if state is None:
            await say(tr("goal.empty", lang))
            return
        store.set_max_rounds(thread_id, value)
        await _push(ctx, thread_id, store)
        await say(tr("goal.max_set", lang, value=min(max(1, value), MAX_ROUNDS_CAP)))
        return

    if verb == "wall":
        try:
            seconds = int(rest)
        except ValueError:
            await say(tr("goal.wall_usage", lang))
            return
        if state is None:
            await say(tr("goal.empty", lang))
            return
        store.set_wall_budget(thread_id, seconds)
        await _push(ctx, thread_id, store)
        await say(tr("goal.wall_set", lang, value=seconds))
        return

    if verb == "tokens":
        try:
            tokens = int(rest)
        except ValueError:
            await say(tr("goal.tokens_usage", lang))
            return
        if state is None:
            await say(tr("goal.empty", lang))
            return
        store.set_token_budget(thread_id, tokens)
        await _push(ctx, thread_id, store)
        await say(tr("goal.tokens_set", lang, value=tokens))
        return

    if verb == "gate":
        if state is None:
            await say(tr("goal.empty", lang))
            return
        if not rest or rest.lower() in ("off", "none", "clear"):
            store.set_gate(thread_id, "")
            await _push(ctx, thread_id, store)
            await say(tr("goal.gate_cleared", lang))
            return
        gate = normalize_gate(rest)
        if not gate:
            await say(tr("goal.gate_usage", lang))
            return
        from octop.infra.agents.goal.types import MAX_GATE_CHARS  # noqa: PLC0415

        store.set_gate(thread_id, gate[:MAX_GATE_CHARS])
        await _push(ctx, thread_id, store)
        await say(tr("goal.gate_set", lang, text=gate))
        return

    if verb == "wait":
        if state is None:
            await say(tr("goal.empty", lang))
            return
        if not rest or rest.lower() in ("off", "none", "clear"):
            store.clear_wait_barrier(thread_id)
            await _push(ctx, thread_id, store)
            await say(tr("goal.wait_cleared", lang))
            return
        try:
            seconds = min(MAX_WAIT_SECONDS, max(5, int(rest)))
        except ValueError:
            await say(tr("goal.wait_usage", lang))
            return
        store.set_wait_barrier(
            thread_id, "seconds", str(seconds), seconds=seconds
        )
        await _push(ctx, thread_id, store)
        await say(tr("goal.wait_set", lang, value=seconds))
        return

    # Anything else is an objective. Existing goals are replaced, never appended.
    objective = raw
    if len(objective) < 2:
        await say(tr("goal.usage", lang))
        return
    replaced = state is not None and state.phase != PHASE_COMPLETE
    # The slash turn itself is active on the hub. Only a genuinely ACTIVE
    # goal means another goal round is in flight.
    turn_running = (
        _turn_active(ctx, thread_id)
        and state is not None
        and state.phase == PHASE_ACTIVE
    )
    store.set_objective(thread_id, objective, max_rounds=DEFAULT_MAX_ROUNDS)
    # No auto-planning yet. A frozen one-shot step list would be misleading:
    # the references update their TODO state every round (ZCode iterations,
    # DSH todo_write, hermes kanban). Only a plan the user wrote explicitly
    # is stored and displayed.
    await _push(ctx, thread_id, store)
    await say(
        tr("goal.replaced", lang, objective=objective)
        if replaced
        else tr("goal.created", lang, objective=objective)
    )
    if replaced and turn_running:
        await say(tr("goal.replaced_while_busy", lang))


GOAL_HANDLERS: dict[str, GatewayHandler] = {"goal": cmd_goal}
