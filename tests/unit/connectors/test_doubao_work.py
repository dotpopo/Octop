"""Unit tests for the Doubao Work gateway adapter.

The adapter speaks Doubao's web protocol directly, so the tests pin the
parts of it that are easy to break: the request shape Doubao rejects when
it is wrong, the credential parsing, and how upstream errors are reported.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from octop.infra.connectors.gateway.adapters import doubao_work


class _Resp:
    def __init__(self, status_code: int = 200, payload: Any = None, lines: list[str] | None = None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"code": 0, "data": {}}
        self._lines = lines or []

    def json(self) -> Any:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_lines(self) -> list[str]:
        return self._lines

    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return b""


def _install_httpx_mock(
    monkeypatch: pytest.MonkeyPatch,
    captured: dict[str, object],
    *,
    chat_lines: list[str] | None = None,
    launch_payload: Any = None,
) -> None:
    class _Client:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            return None

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def post(
            self, url: str, *, params: Any = None, headers: Any = None, json: Any = None
        ) -> _Resp:
            captured["launch_params"] = params
            captured["launch_headers"] = headers
            payload = (
                launch_payload
                if launch_payload is not None
                else {
                    "code": 0,
                    "data": {"assistant_bot_id": "7338286299411103781"},
                }
            )
            return _Resp(200, payload)

        def stream(self, method: str, url: str, **kwargs: Any) -> _Resp:
            captured["url"] = url
            captured["method"] = method
            captured["params"] = kwargs.get("params")
            captured["headers"] = kwargs.get("headers")
            captured["json"] = kwargs.get("json")
            return _Resp(200, None, chat_lines or [])

    monkeypatch.setattr(
        "octop.infra.connectors.gateway.adapters.doubao_work.httpx.Client",
        _Client,
    )


def _sse(*payloads: dict[str, Any]) -> list[str]:
    return [f"data: {json.dumps(item)}" for item in payloads]


def _reply_chunks(*texts: str) -> list[str]:
    """The stream shape Doubao sends: the text arrives as deltas."""
    return _sse(*[{"text": text} for text in texts])


# --- tools -----------------------------------------------------------------


def test_list_tools_exposes_the_selection_useful_ones() -> None:
    names = {tool["name"] for tool in doubao_work.list_tools()}
    assert "explain_text" in names
    assert "summarize_text" in names
    assert "translate_text" in names
    assert "ask_doubao" in names


def test_unknown_tool_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown tool"):
        doubao_work.call_tool({"token": "sessionid=x"}, "nope", {})


# --- credentials -----------------------------------------------------------


def test_a_bare_value_is_read_as_the_session_id() -> None:
    header = doubao_work._cookie_header({"token": "abc123"})
    assert header == "sessionid=abc123"


def test_the_cookie_keeps_only_the_parts_doubao_needs() -> None:
    header = doubao_work._cookie_header({"token": "sessionid=abc; ttwid=xyz; irrelevant=drop-me"})
    assert "sessionid=abc" in header
    assert "ttwid=xyz" in header
    assert "irrelevant" not in header


def test_a_cookie_without_a_session_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="sessionid"):
        doubao_work._cookie_header({"token": "other=1"})


def test_a_missing_cookie_is_rejected() -> None:
    with pytest.raises(ValueError, match="Cookie"):
        doubao_work._cookie_header({})


# --- the request Doubao expects -------------------------------------------


def test_the_request_carries_the_shape_doubao_accepts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A flat messages array is rejected upstream as an invalid parameter."""
    captured: dict[str, object] = {}
    _install_httpx_mock(
        monkeypatch,
        captured,
        chat_lines=_reply_chunks("闭包是一个函数记住自己作用域的能力。"),
    )

    doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "闭包"})

    body = captured["json"]
    assert isinstance(body, dict)
    # The conversation is created per request, so nothing is kept server-side.
    assert body["option"]["need_create_conversation"] is True
    assert body["client_meta"]["conversation_id"] == ""
    # The text travels as a content block, not as a plain message string.
    blocks = body["messages"][0]["content_block"]
    assert blocks[0]["block_type"] == 10000
    assert "闭包" in blocks[0]["content"]["text_block"]["text"]
    # The client identity the web client uses.
    params = captured["params"]
    assert params["aid"] == "497858"
    assert params["web_platform"] == "browser"
    # The device ids are present and consistent: Doubao refuses a request
    # whose ids do not match each other.
    assert params["device_id"]
    assert params["web_id"] == params["tea_uuid"]
    assert params["fp"].startswith("verify_")
    headers = captured["headers"]
    assert headers["Agw-Js-Conv"] == "str"
    assert "sessionid=abc" in headers["Cookie"]


def test_the_reply_is_read_out_of_the_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    _install_httpx_mock(
        monkeypatch,
        captured,
        chat_lines=_reply_chunks("闭包", "是一个函数。"),
    )

    reply = doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "闭包"})
    assert reply == "闭包是一个函数。"


def test_the_accumulated_content_block_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Doubao sends the whole answer again in every content-block patch."""
    captured: dict[str, object] = {}
    _install_httpx_mock(
        monkeypatch,
        captured,
        chat_lines=_sse(
            {"text": "闭包"},
            {
                "message_id": "1",
                "patch_op": [
                    {
                        "patch_object": 1,
                        "patch_type": 1,
                        "patch_value": {
                            "content_block": [
                                {
                                    "block_type": 10000,
                                    "content": {"text_block": {"text": "闭包是一个函数。"}},
                                }
                            ]
                        },
                    }
                ],
            },
            {"text": "是一个函数。"},
        ),
    )

    reply = doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "闭包"})
    assert reply == "闭包是一个函数。"


def test_the_bot_id_comes_from_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    _install_httpx_mock(
        monkeypatch,
        captured,
        chat_lines=_reply_chunks("ok"),
        launch_payload={"code": 0, "data": {"assistant_bot_id": "424242"}},
    )

    doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "x"})

    body = captured["json"]
    assert body["client_meta"]["bot_id"] == "424242"


# --- upstream errors -------------------------------------------------------


def test_a_risk_control_answer_asks_for_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    _install_httpx_mock(
        monkeypatch,
        captured,
        chat_lines=[
            'data: {"error_code":710022004,"error_msg":"rate limited",'
            '"extra":{"decision":"{\\"type\\":\\"verify\\"}"}}'
        ],
    )

    with pytest.raises(ValueError, match="验证"):
        doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "x"})


def test_an_empty_reply_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    _install_httpx_mock(monkeypatch, captured, chat_lines=[])

    with pytest.raises(ValueError, match="没有返回内容"):
        doubao_work.call_tool({"token": "sessionid=abc"}, "explain_text", {"text": "x"})


# --- model selection -------------------------------------------------------


def test_an_unknown_model_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown model"):
        doubao_work.call_tool(
            {"token": "sessionid=abc"},
            "explain_text",
            {"text": "x", "model": "nope"},
        )


def test_an_effort_the_model_does_not_offer_is_rejected() -> None:
    with pytest.raises(ValueError, match="effort"):
        doubao_work.call_tool(
            {"token": "sessionid=abc"},
            "explain_text",
            {"text": "x", "model": "0", "effort": 8},
        )


def test_listing_models_returns_the_keys_and_labels() -> None:
    listed = json.loads(doubao_work.call_tool({"token": "sessionid=abc"}, "list_doubao_models", {}))
    assert listed
    assert {"key", "label"} <= set(listed[0])
