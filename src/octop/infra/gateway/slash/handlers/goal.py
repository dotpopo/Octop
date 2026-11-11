"""/goal — session-scoped goal control command.

A goal is state, not a prompt: these handlers write the goal columns on the
thread row. Automatic round continuation lives in
``octop.infra.agents.goal.driver.GoalTurnDriver``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from octop_harness.slash import SlashCommand, SlashSink

from octop.i18n.domains.slash import tr
from octop.infra.agents.goal import (
    DEFAULT_MAX_ROUNDS,
    MAX_ROUNDS_CAP,
    PHASE_ACTIVE,
    PHASE_COMPLETE,
    PHASE_PAUSED,
    GoalStore,
)
from octop.infra.gateway.slash.ctx import SlashCtx, ensure_thread_id, lang_of
from octop.infra.gateway.slash.types import GatewayHandler

if TYPE_CHECKING:
    from octop.infra.gateway.slash.dispatcher import SlashDispatcher

_CONTROL = frozenset({"status", "show", "pause", "resume", "clear", "max"})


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
    raw = (cmd.args or "").strip()
    verb, _, rest = raw.partition(" ")
    verb = verb.lower()
    rest = rest.strip()
    state = store.get(thread_id)

    # Nothing, or an explicit status request: show the current goal.
    if not verb or verb in ("status", "show", "help"):
        if state is None:
            await sink.text(tr("goal.empty", lang))
            await sink.text(tr("goal.usage", lang))
            return
        await sink.text(
            tr(
                "goal.status",
                lang,
                phase=state.phase,
                objective=state.objective,
                rounds=state.rounds,
                max_rounds=state.max_rounds,
            )
        )
        if state.remaining:
            await sink.text(tr("goal.remaining", lang, text=state.remaining))
        if state.last_reason:
            await sink.text(tr("goal.last_reason", lang, text=state.last_reason))
        return

    # Mutations other than pause are refused while a turn is streaming.
    if verb != "pause" and _turn_active(ctx, thread_id):
        await sink.text(tr("goal.busy", lang))
        return

    if verb == "pause":
        if state is None or not state.active:
            await sink.text(tr("goal.not_active", lang))
            return
        store.set_phase(thread_id, PHASE_PAUSED, reason="paused by user")
        await _push(ctx, thread_id, store)
        await sink.text(tr("goal.paused", lang))
        return

    if verb == "resume":
        if state is None:
            await sink.text(tr("goal.empty", lang))
            return
        if state.active:
            await sink.text(tr("goal.already_active", lang))
            return
        store.set_phase(thread_id, PHASE_ACTIVE, reason="resumed by user")
        await _push(ctx, thread_id, store)
        await sink.text(tr("goal.resumed", lang))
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
        await sink.text(tr("goal.cleared", lang))
        return

    if verb == "max":
        try:
            value = int(rest)
        except ValueError:
            await sink.text(tr("goal.max_usage", lang, cap=MAX_ROUNDS_CAP))
            return
        if state is None:
            await sink.text(tr("goal.empty", lang))
            return
        store.set_max_rounds(thread_id, value)
        await _push(ctx, thread_id, store)
        await sink.text(tr("goal.max_set", lang, value=min(max(1, value), MAX_ROUNDS_CAP)))
        return

    # Anything else is an objective. Existing goals are replaced, never appended.
    objective = raw
    if len(objective) < 2:
        await sink.text(tr("goal.usage", lang))
        return
    replaced = state is not None and state.phase not in (PHASE_COMPLETE,)
    store.set_objective(thread_id, objective, max_rounds=DEFAULT_MAX_ROUNDS)
    await _push(ctx, thread_id, store)
    await sink.text(
        tr("goal.replaced", lang, objective=objective)
        if replaced
        else tr("goal.created", lang, objective=objective)
    )


GOAL_HANDLERS: dict[str, GatewayHandler] = {"goal": cmd_goal}
