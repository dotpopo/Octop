"""Expert forge — let an expert create another expert mid-conversation.

Without this connector an expert can talk about a role but cannot make one: the
dashboard draw is the only door. Three tools cover the loop a conversation
actually needs — find a role in the library, read enough of it to decide, then
either instantiate that role or forge a new one from the description the user
just gave.
"""

from __future__ import annotations

import json
from typing import Any

from octop.infra.connectors.gateway.adapters import control_plane as cp

_MAX_LIST = 20


TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_experts",
        "description": (
            "在专家库里搜角色（300+ 位，按部门归类）。先用它确认有没有现成的，再决定是"
            "直接启用还是新建。query 可以为空，此时按部门浏览。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词，如「前端」「定价」「安全审计」。"},
                "department": {
                    "type": "string",
                    "description": "部门 key，如 engineering / marketing / finance。可省略。",
                },
                "limit": {"type": "integer", "description": f"返回条数，默认 8，最多 {_MAX_LIST}。"},
            },
            "required": [],
        },
    },
    {
        "name": "get_expert",
        "description": "读某位角色的完整人格，用来判断是否合适、或作为新建专家时的底稿。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entry_id": {
                    "type": "string",
                    "description": "search_experts 返回的 entry_id，如 engineering/engineering-frontend-developer。",
                },
            },
            "required": ["entry_id"],
        },
    },
    {
        "name": "create_expert",
        "description": (
            "为用户新建一位专家。两种用法：给了 entry_id 就在该角色的基础上建（人格直接继承，"
            "可覆盖简介）；不给 entry_id 则按 name + persona 从零建。建好后用户就能在左侧"
            "专家列表里选择它开新会话。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "专家名称，用户可见，最多 40 字。"},
                "description": {"type": "string", "description": "一句话简介，最多 200 字。"},
                "entry_id": {"type": "string", "description": "可选：库中角色的 entry_id。"},
                "persona": {
                    "type": "string",
                    "description": "可选：从零新建时的人格正文（markdown）。建议写清角色、目标、做事方式、输出格式。",
                },
            },
            "required": ["name"],
        },
    },
]


def list_tools() -> list[dict[str, Any]]:
    return TOOLS


def probe_credentials(_creds: dict[str, Any]) -> None:
    """No user input to probe: the adapter signs its own control-plane token."""
    return None


def _limit(args: dict[str, Any]) -> int:
    try:
        value = int(args.get("limit") or 8)
    except (TypeError, ValueError):
        value = 8
    return max(1, min(value, _MAX_LIST))


def _search_experts(user_id: int, args: dict[str, Any]) -> str:
    query = cp.text(args.get("query"), required=False, field="query", limit=200)
    department = cp.text(args.get("department"), required=False, field="department", limit=100)
    payload = cp.call(
        "GET",
        "/experts/library",
        user_id=user_id,
        params={"q": query, "department": department, "limit": _limit(args), "offset": 0},
    )
    items = (payload or {}).get("items") if isinstance(payload, dict) else None
    total = (payload or {}).get("total") if isinstance(payload, dict) else 0
    if not items:
        return f"专家库里没有匹配「{query or department}」的角色，可以换个说法，或直接 create_expert 从零建。"
    lines = [f"命中 {total} 位（显示 {len(items)} 位）："]
    for item in items:
        if not isinstance(item, dict):
            continue
        label = (item.get("label") or {}).get("zh") or item.get("slug")
        summary = (item.get("summary") or {}).get("zh") or ""
        department_zh = (item.get("department") or {}).get("zh") or ""
        lines.append(f"- {label}（{item.get('entry_id')}｜{department_zh}）：{summary}")
    return "\n".join(lines)


def _get_expert(user_id: int, args: dict[str, Any]) -> str:
    entry_id = cp.text(args.get("entry_id"), required=True, field="entry_id", limit=200)
    payload = cp.call("GET", f"/experts/library/{entry_id}", user_id=user_id)
    if not isinstance(payload, dict):
        raise ValueError(f"专家库里没有 {entry_id}")
    label = (payload.get("label") or {}).get("zh") or entry_id
    summary = (payload.get("summary") or {}).get("zh") or ""
    body = str(payload.get("body") or "")
    return f"{label}（{entry_id}）\n{summary}\n\n{body}"


def _create_expert(user_id: int, args: dict[str, Any]) -> str:
    name = cp.text(args.get("name"), required=True, field="name", limit=40)
    description = cp.text(args.get("description"), required=False, field="description", limit=200)
    entry_id = cp.text(args.get("entry_id"), required=False, field="entry_id", limit=200)
    persona = cp.text(args.get("persona"), required=False, field="persona", limit=60_000)
    body: dict[str, Any] = {"name": name}
    if description:
        body["description"] = description
    if persona and not entry_id:
        body["file_overrides"] = [{"name": "SOUL.md", "content": persona}]
    path = f"/agents/from-library/{entry_id}" if entry_id else "/agents/from-expert/default"
    created = cp.call("POST", path, user_id=user_id, body=body)
    if not isinstance(created, dict):
        raise ValueError("创建专家失败：控制面没有返回 agent")
    name_out = created.get("name") or name
    agent_id = created.get("agent_id") or ""
    reuse = "（已存在，直接复用）" if created.get("reused") else ""
    return json.dumps(
        {"agent_id": agent_id, "name": name_out, "reused": bool(created.get("reused"))},
        ensure_ascii=False,
    ) + f"\n已就绪：{name_out}{reuse}。用户可以在专家列表里选它开新会话。"


_DISPATCH = {
    "search_experts": _search_experts,
    "get_expert": _get_expert,
    "create_expert": _create_expert,
}


def call_tool(creds: dict[str, Any], name: str, args: dict[str, Any]) -> str:
    handler = _DISPATCH.get(name)
    if handler is None:
        raise ValueError(f"unknown tool: {name}")
    return handler(cp.operator_user_id(creds), args or {})
