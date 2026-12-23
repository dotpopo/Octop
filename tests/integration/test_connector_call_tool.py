"""Integration tests for calling a connector tool directly."""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
async def env(env_with_agent):
    yield env_with_agent


async def _create_doubao_instance(c, auth, *, display_name="豆包"):
    r = await c.post(
        "/api/connector-instances",
        headers=auth,
        json={
            "kind": "doubao-work",
            "display_name": display_name,
            "credentials": {"token": "sessionid=abc"},
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_call_tool_uses_the_callers_own_instance(env):
    c, _, auth, _ = env
    await _create_doubao_instance(c, auth)

    captured: dict[str, object] = {}

    class _Resp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"code": 0, "data": {"assistant_bot_id": "7338286299411103781"}}

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self) -> list[str]:
            return ['data: {"text":"闭包是一个函数。"}']

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    class _Client:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            return None

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def post(self, url: str, **_kwargs: object) -> _Resp:
            captured["launch_url"] = url
            return _Resp()

        def stream(self, method: str, url: str, **kwargs: object) -> _Resp:
            captured["url"] = url
            captured["headers"] = kwargs.get("headers")
            captured["json"] = kwargs.get("json")
            return _Resp()

    with patch(
        "octop.infra.connectors.gateway.adapters.doubao_work.httpx.Client",
        _Client,
    ):
        r = await c.post(
            "/api/connectors/call-tool",
            headers=auth,
            json={
                "kind": "doubao-work",
                "tool": "explain_text",
                "arguments": {"text": "闭包"},
            },
        )

    assert r.status_code == 200, r.text
    assert r.json()["text"] == "闭包是一个函数。"
    # The caller's own cookie was used, not somebody else's.
    headers = captured["headers"]
    assert isinstance(headers, dict)
    assert "sessionid=abc" in headers["Cookie"]


async def test_call_tool_without_an_instance_is_refused(env):
    c, _, auth, _ = env
    r = await c.post(
        "/api/connectors/call-tool",
        headers=auth,
        json={"kind": "doubao-work", "tool": "explain_text", "arguments": {"text": "x"}},
    )
    assert r.status_code == 404


async def test_call_tool_refuses_a_disabled_instance(env):
    c, _, auth, _ = env
    inst = await _create_doubao_instance(c, auth)
    r = await c.patch(
        f"/api/connector-instances/{inst['instance_id']}",
        headers=auth,
        json={"status": "disabled"},
    )
    assert r.status_code == 200

    r2 = await c.post(
        "/api/connectors/call-tool",
        headers=auth,
        json={"kind": "doubao-work", "tool": "explain_text", "arguments": {"text": "x"}},
    )
    assert r2.status_code == 403


async def test_call_tool_refuses_a_kind_that_is_not_a_gateway(env):
    c, _, auth, _ = env
    r = await c.post(
        "/api/connectors/call-tool",
        headers=auth,
        json={"kind": "notion", "tool": "anything", "arguments": {}},
    )
    assert r.status_code == 400
