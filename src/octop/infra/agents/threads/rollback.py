"""Roll a thread back when the user edits an earlier message.

Editing a historical user message must also truncate the server-side
checkpoint, otherwise the model still sees the original (wrong) text. This is
the equivalent of WorkBuddy's ``Rollback`` protocol: roll back first, then
send the edited content as a fresh turn.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import RemoveMessage

from octop.infra.agents.threads.fork import _msg_id, load_checkpoint_messages
from octop.infra.errors import ErrorCode, OctopError

logger = logging.getLogger(__name__)


async def rollback_thread_message(
    *,
    harness: Any,
    thread_id: str,
    message_id: str,
    thread_message_repo: Any | None = None,
) -> int:
    """Remove *message_id* and all later turns from checkpoint and projection."""
    if not (message_id or "").strip():
        raise OctopError(ErrorCode.SLASH_BAD_ARGS, "message_id is required")
    messages = await load_checkpoint_messages(harness, thread_id)
    idx = next(
        (i for i, msg in enumerate(messages) if _msg_id(msg) == message_id),
        -1,
    )
    graph = getattr(harness, "graph", None)
    aupdate = getattr(graph, "aupdate_state", None) if graph is not None else None
    removed = 0

    if idx >= 0 and aupdate is not None:
        config = {"configurable": {"thread_id": thread_id}}
        removals = [
            RemoveMessage(id=_msg_id(msg))
            for msg in messages[idx:]
            if _msg_id(msg)
        ]
        if removals:
            await aupdate(config, {"messages": removals})
            removed = len(removals)
        # Reducers differ between harness versions. Verify the target is gone;
        # if RemoveMessage did not apply, overwrite the whole message list.
        remaining = await load_checkpoint_messages(harness, thread_id)
        if any(_msg_id(msg) == message_id for msg in remaining):
            await aupdate(config, {"messages": messages[:idx]})
            remaining = await load_checkpoint_messages(harness, thread_id)
            if any(_msg_id(msg) == message_id for msg in remaining):
                raise OctopError(
                    ErrorCode.INTERNAL_ERROR,
                    "checkpoint rollback did not remove the edited message",
                )
            removed = max(removed, len(messages) - idx)

    if thread_message_repo is not None:
        removed = max(
            removed,
            thread_message_repo.delete_from_message(thread_id, message_id),
        )

    if removed == 0:
        logger.info(
            "rollback: message not found thread=%s id=%s", thread_id, message_id[:12]
        )
    return removed
