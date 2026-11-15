"""Pure builder for the immutable ShareDocument snapshot."""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from typing import Any

from langchain_core.messages import messages_from_dict

# Reused on purpose: it already renders thinking, tool_use and tool_result from
# the LangChain wire dict, so the shared page and dashboard history stay identical.
from octop.api.routers.chat.serialize import _serialize_history_message

_MAX_MESSAGES = 5000
_MAX_EVENTS = 400
_MAX_BLOCK_TEXT = 2000
_MAX_SUMMARY = 300
_MAX_PAYLOAD_CHARS = 2000
# Measured: a 552-message thread with every block clipped serializes to about
# 988 KB, so the old 900 KB budget could not hold a full conversation. 2 MB
# keeps a SQLite row and the read-only page comfortably bounded while still
# allowing the whole thread to be shared.
_MAX_DOCUMENT_BYTES = 2_000_000
_EVENT_WINDOW_MARGIN = 2.0

_TEXT_KEYS = ("text", "thinking", "output")
_OBJ_KEYS = ("input", "artifact")
# Blocks that describe how the assistant worked rather than what it said.
_PROCESS_BLOCK_TYPES = frozenset({"thinking", "tool_use", "tool_result"})


def _clip(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "...(truncated)"


def _json_len(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str))


def _truncate_block(block: dict[str, Any]) -> dict[str, Any]:
    out = dict(block)
    for key in _TEXT_KEYS:
        value = out.get(key)
        if isinstance(value, str) and len(value) > _MAX_BLOCK_TEXT:
            out[key] = _clip(value, _MAX_BLOCK_TEXT)
    for key in _OBJ_KEYS:
        value = out.get(key)
        if value is not None and _json_len(value) > _MAX_BLOCK_TEXT:
            out[key] = {"truncated": True}
    return out


def _serialize_row(row: Any) -> list[dict[str, Any]]:
    try:
        wire = json.loads(row.message_json)
        message = messages_from_dict([wire])[0]
    except Exception:
        return []
    entry = _serialize_history_message(message, fallback_created_at=row.created_at)
    if entry is None:
        return []
    blocks = entry.get("content") or []
    return [_truncate_block(block) for block in blocks if isinstance(block, dict)]


def _document_bytes(doc: dict[str, Any]) -> int:
    return len(json.dumps(doc, ensure_ascii=False, default=str).encode("utf-8"))


def _bound_event(event: Any) -> dict[str, Any]:
    payload = event.payload if isinstance(event.payload, dict) else {}
    if _json_len(payload) > _MAX_PAYLOAD_CHARS:
        payload = {"truncated": True}
    turn_id = event.turn_id
    return {
        "event_id": str(event.event_id),
        "seq": int(event.seq),
        "ts": float(event.ts),
        "kind": str(event.kind),
        "turn_id": str(turn_id) if turn_id else None,
        "is_error": bool(event.is_error),
        "summary": _clip(str(event.summary or ""), _MAX_SUMMARY),
        "payload": payload,
    }


def build_share_document(
    *,
    rows: Sequence[Any],
    events: Sequence[Any],
    selected_seqs: Collection[int],
    anchor_seq: int,
    anchor_message_id: str,
    thread_id: str,
    title: str,
    agent_id: str,
    agent_name: str,
    created_at: int,
    include_process: bool = False,
) -> dict[str, Any]:
    """Return a bounded ShareDocument from already fetched rows and events.

    ``include_process`` only controls the rendered content. Message rows are
    always kept (even when every block is filtered out) so ``message_count``
    and every counter in the selection UI stay identical for both modes.
    """
    wanted = {int(seq) for seq in selected_seqs}
    ordered = sorted(
        (row for row in rows if int(row.seq) in wanted),
        key=lambda row: int(row.seq),
    )[:_MAX_MESSAGES]

    messages: list[dict[str, Any]] = []
    type_counts = {"tool_use": 0, "tool_result": 0, "thinking": 0}
    for row in ordered:
        blocks = _serialize_row(row)
        if not include_process:
            blocks = [
                block
                for block in blocks
                if block.get("type") not in _PROCESS_BLOCK_TYPES
            ]
        for block in blocks:
            btype = block.get("type")
            if btype in type_counts:
                type_counts[btype] += 1
        messages.append(
            {
                "seq": int(row.seq),
                "message_id": str(row.message_id or ""),
                "role": str(row.role),
                "timestamp": int(row.created_at),
                "blocks": blocks,
            }
        )

    timestamps = [int(row.created_at) for row in ordered]
    window_lo = min(timestamps) - _EVENT_WINDOW_MARGIN if timestamps else 0.0
    window_hi = max(timestamps) + _EVENT_WINDOW_MARGIN if timestamps else 0.0
    process_events: list[dict[str, Any]] = []
    if include_process:
        for event in events:
            ts = float(event.ts)
            if timestamps and not (window_lo <= ts <= window_hi):
                continue
            process_events.append(_bound_event(event))
            if len(process_events) >= _MAX_EVENTS:
                break

    doc: dict[str, Any] = {
        "schema": 1,
        "thread": {
            "thread_id": str(thread_id),
            "title": str(title or ""),
            "agent_id": str(agent_id),
            "agent_name": str(agent_name or ""),
        },
        "anchor": {"seq": int(anchor_seq), "message_id": str(anchor_message_id or "")},
        "created_at": int(created_at),
        "messages": messages,
        "process_events": process_events,
        "stats": {},
    }

    while process_events and _document_bytes(doc) > _MAX_DOCUMENT_BYTES:
        process_events.pop()
        doc["process_events"] = process_events

    # The old loop only trimmed events, so a large selection with few events
    # could still exceed the byte budget. Drop the oldest messages (keeping
    # the most recent ones) until the document fits, and keep the block type
    # counters in sync with what is actually stored.
    omitted_messages = 0
    while len(messages) > 1 and _document_bytes(doc) > _MAX_DOCUMENT_BYTES:
        removed = messages.pop(0)
        omitted_messages += 1
        for block in removed["blocks"]:
            btype = block.get("type")
            if btype in type_counts:
                type_counts[btype] = max(0, type_counts[btype] - 1)
        doc["messages"] = messages

    # Count dialogue only. Process-only rows stay in the snapshot so the row
    # set is identical in both modes, but they must never inflate the number
    # shown in the selection dialog, the manage tab or the read-only page.
    dialogue_message_count = sum(
        1
        for message in messages
        if any(block.get("type") == "text" for block in message["blocks"])
    )
    doc["stats"] = {
        "message_count": dialogue_message_count,
        "stored_row_count": len(messages),
        "include_process": bool(include_process),
        "omitted_messages": omitted_messages,
        "tool_use_count": type_counts["tool_use"],
        "tool_result_count": type_counts["tool_result"],
        "thinking_count": type_counts["thinking"],
        "process_event_count": len(process_events),
    }
    return doc
