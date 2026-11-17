"""Expert forge tool contract.

The adapter is the only way an expert can create another expert from a chat, so
the tests pin the three things that would silently break it: the tool names the
model sees, the request shape sent to the control plane, and refusing to invent
a persona when the caller gave none.
"""

from __future__ import annotations

from typing import Any

import pytest

from octop.infra.connectors.gateway.adapters import expert_forge


def test_tools_are_named_and_described() -> None:
    tools = expert_forge.list_tools()
    assert [tool["name"] for tool in tools] == ["search_experts", "get_expert", "create_expert"]
    for tool in tools:
        assert tool["description"].strip()
        assert tool["inputSchema"]["type"] == "object"


def test_probe_has_nothing_to_check() -> None:
    assert expert_forge.probe_credentials({}) is None


def test_search_hits_the_library_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []

    def fake_call(method: str, path: str, **kwargs: Any) -> Any:
        calls.append((method, path, kwargs))
        return {
            "total": 1,
            "items": [
                {
                    "entry_id": "engineering/frontend",
                    "slug": "frontend",
                    "label": {"zh": "前端开发者"},
                    "summary": {"zh": "做页面"},
                    "department": {"zh": "工程"},
                }
            ],
        }

    monkeypatch.setattr(expert_forge.cp, "call", fake_call)
    out = expert_forge.call_tool({"user_id": "3"}, "search_experts", {"query": "前端", "limit": 99})
    assert "前端开发者" in out
    method, path, kwargs = calls[0]
    assert (method, path) == ("GET", "/experts/library")
    assert kwargs["user_id"] == 3
    assert kwargs["params"]["limit"] == expert_forge._MAX_LIST


def test_search_explains_an_empty_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(expert_forge.cp, "call", lambda *a, **k: {"total": 0, "items": []})
    out = expert_forge.call_tool({}, "search_experts", {"query": "量子退火"})
    assert "没有匹配" in out


def test_create_from_a_library_role_keeps_the_persona(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    def fake_call(method: str, path: str, **kwargs: Any) -> Any:
        sent.update({"method": method, "path": path, **kwargs})
        return {"agent_id": "a1", "name": "前端小美", "reused": False}

    monkeypatch.setattr(expert_forge.cp, "call", fake_call)
    out = expert_forge.call_tool(
        {},
        "create_expert",
        {"name": "前端小美", "description": "做页面", "entry_id": "engineering/frontend"},
    )
    assert sent["path"] == "/agents/from-library/engineering/frontend"
    assert "file_overrides" not in sent["body"]
    assert '"agent_id": "a1"' in out


def test_create_from_scratch_writes_the_persona(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    def fake_call(method: str, path: str, **kwargs: Any) -> Any:
        sent.update({"method": method, "path": path, **kwargs})
        return {"agent_id": "a2", "name": "选品顾问"}

    monkeypatch.setattr(expert_forge.cp, "call", fake_call)
    expert_forge.call_tool({}, "create_expert", {"name": "选品顾问", "persona": "# 你选品"})
    assert sent["path"] == "/agents/from-expert/default"
    assert sent["body"]["file_overrides"] == [{"name": "SOUL.md", "content": "# 你选品"}]


def test_a_name_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(expert_forge.cp, "call", lambda *a, **k: {})
    with pytest.raises(ValueError):
        expert_forge.call_tool({}, "create_expert", {"name": "  "})


def test_unknown_tool_is_rejected() -> None:
    with pytest.raises(ValueError):
        expert_forge.call_tool({}, "delete_expert", {})
