"""Smart team composition over the whole expert library.

The keyword table knows eleven intents and five departments. The library holds
over three hundred roles. When the user asks for something the table does not
cover, the honest way to answer is to search the library and let the model
choose — the same path the ``search_experts`` connector takes, but run in the
server instead of inside an agent's tool loop.

This is the slow path: it costs a library scan and a model call. The keyword
path stays the default; the user asks for this one.
"""

from __future__ import annotations

from typing import Any

from octop.infra.db.pool import DatabasePool

#: How many library roles to show the model. Enough to span every department
#: without making the prompt unreadable.
CANDIDATE_LIMIT = 60


def library_candidates(
    db: DatabasePool,
    query: str,
    *,
    limit: int = CANDIDATE_LIMIT,
) -> tuple[list[dict[str, str]], int]:
    """Library roles worth considering for *query*, plus the library total.

    The library search requires every token to hit, so a phrase like
    「登录限流安全」 matches nothing. This widens the net: the whole query is
    tried first, then its parts, then each department in turn. The model sees
    a spread across departments rather than sixty historians, because a
    candidate list of one department is a team that cannot cover anything.
    """
    from octop.infra.agents.experts import library_store

    library_total = sum(int(d["total"]) for d in library_store.departments(db))

    entries, _ = library_store.search(db, query=query, limit=limit)
    if len(entries) >= 2:
        return _spread(entries, limit), library_total

    # The phrase as a whole matched little. Try the parts on their own.
    for part in _split(query):
        found, _ = library_store.search(db, query=part, limit=limit)
        if len(found) >= 2:
            return _spread(found, limit), library_total

    # Still nothing: walk the departments so the model gets a page per
    # department. That is a wider menu, not a better one — the model is
    # looking for a role the user described in their own words.
    picked: list[Any] = []
    for department in library_store.departments(db):
        found, _ = library_store.search(
            db, query="", department=str(department["key"]), limit=6
        )
        picked.extend(found)
    if picked:
        return [_entry_line(entry) for entry in picked[: limit * 2]], library_total
    entries, _ = library_store.search(db, query="", limit=limit)
    return [_entry_line(entry) for entry in entries], library_total


def _split(query: str) -> list[str]:
    """Break a query into the pieces worth searching for separately."""
    text = (query or "").strip()
    if not text:
        return []
    parts = [text]
    for separator in (" ", "，", ",", "、", "。", "/"):
        split: list[str] = []
        for part in parts:
            split.extend(piece for piece in part.split(separator) if piece)
        parts = split
    return [part for part in parts if len(part) >= 2]


def _spread(entries: list[Any], limit: int) -> list[dict[str, str]]:
    """Keep the candidates, ordered by score, at most *limit* of them."""
    return [_entry_line(entry) for entry in entries[:limit]]


def _entry_line(entry: Any) -> dict[str, str]:
    label = entry.label_zh or entry.slug
    summary = (entry.summary_zh or "").strip().replace("\n", " ")[:100]
    return {
        "entry_id": entry.entry_id,
        "slug": entry.slug,
        "label": label,
        "summary": summary,
        "department": entry.department_zh or entry.department_key,
    }


def candidate_lines(candidates: list[dict[str, str]]) -> str:
    """The candidate block the model reads."""
    rows = []
    for item in candidates:
        rows.append(
            f"- {item['entry_id']} | {item['label']} | {item['department']} | {item['summary']}"
        )
    return "\n".join(rows)


async def compose_from_library(
    text: str,
    db: DatabasePool,
    llm: Any,
    *,
    timeout: float = 45.0,
) -> dict[str, object]:
    """Let the model pick a team from the whole library.

    The model may only choose ids that were offered. A team needs at least two
    members; anything less raises so the caller can fall back to the keyword
    table instead of shipping a half-empty draft.
    """
    from langchain_core.messages import HumanMessage, SystemMessage

    from octop.infra.agents.experts.manifest_generator import parse_model_json
    from octop.infra.utils.llm_text import ainvoke_text

    query = (text or "").strip()
    if not query:
        raise ValueError("empty request")

    candidates, total = library_candidates(db, query)
    if len(candidates) < 2:
        raise ValueError("not enough library roles")

    ids = {item["entry_id"] for item in candidates}
    system = (
        "你在为一个对话组建专家团队。只能从给定候选里选择，禁止编造 id。\n"
        '返回 JSON：{"label": 团队名, "reason": 一句话说明为什么这样配, '
        '"leader": 候选 entry_id, "roles": [{"entry_id": 候选 id, "why": 为什么需要这位, '
        '"duty": 负责什么, "handoff": 交给谁·产出什么, "handoff_to": 目标候选 id}]}\n'
        "人数 2-5，按依赖顺序排列，第一位是主理人。\n"
        "注意：entry_id 形如 engineering/engineering-frontend-developer，"
        "必须是候选里原样给出的字符串。"
    )
    human = (
        f"用户需求：{query}\n\n"
        f"候选专家（来自 {total} 位专家库）：\n{candidate_lines(candidates)}"
    )
    raw = await ainvoke_text(
        llm,
        [SystemMessage(content=system), HumanMessage(content=human)],
        timeout=timeout,
    )
    data = parse_model_json(raw)

    roles: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in data.get("roles") or []:
        if not isinstance(item, dict):
            continue
        entry_id = str(item.get("entry_id") or "").strip()
        if entry_id not in ids or entry_id in seen:
            continue
        seen.add(entry_id)
        label = next(
            (c["label"] for c in candidates if c["entry_id"] == entry_id), entry_id
        )
        target = str(item.get("handoff_to") or "").strip()
        roles.append(
            {
                "slug": entry_id,
                "label": label,
                "duty": str(item.get("duty") or "").strip()[:80],
                "handoff": str(item.get("handoff") or "").strip()[:80],
                "why": str(item.get("why") or "").strip()[:120],
                "handoff_to": target if target in ids else "",
                "source": "library",
            }
        )
        if len(roles) == 5:
            break
    if len(roles) < 2:
        raise ValueError("fewer than two valid roles")

    leader = str(data.get("leader") or "").strip()
    if leader not in {role["slug"] for role in roles}:
        leader = roles[0]["slug"]
    return {
        "kind": "library",
        "intent_id": "library",
        "label": str(data.get("label") or "智能推荐").strip()[:40],
        "reason": str(data.get("reason") or "").strip()[:160],
        "leader": leader,
        "roles": roles,
        "size": len(roles),
        "composed_by": "ai",
        "library_total": total,
    }


__all__ = [
    "CANDIDATE_LIMIT",
    "candidate_lines",
    "compose_from_library",
    "library_candidates",
]
