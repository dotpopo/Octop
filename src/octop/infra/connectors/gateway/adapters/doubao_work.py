"""Doubao Work gateway — the user's own Doubao subscription as Octop tools.

Doubao Work has no public model API. Its web client talks to
``https://www.doubao.com/chat/completion`` with a session cookie and a
structured request body; this module speaks that protocol directly, so no
desktop client has to be installed or running.

Credentials are the user's own: a ``sessionid`` cookie copied from a signed-in
Doubao browser session. Every call is charged to that account, which is why
the connector is per-user and why each user stores their own cookie.
"""

from __future__ import annotations

import json
import random
import time
import uuid
from typing import Any

import httpx

BASE_URL = "https://www.doubao.com"

# The web client's identity. Doubao checks these, and a mismatch looks like
# a client it cannot place.
CLIENT_PARAMS: dict[str, str] = {
    "aid": "497858",
    "real_aid": "497858",
    "device_platform": "web",
    "doubao_device_platform": "web",
    "version_code": "20800",
    "language": "zh",
    "samantha_web": "1",
    "use-olympus-account": "1",
    "pkg_type": "release_version",
    "web_platform": "browser",
}

# The web client sends its version and region too. Doubao accepts a request
# without them, but sending them keeps the request indistinguishable from
# the browser's.
CLIENT_VERSION = "3.51.0"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)

# The bot the web client chats with when the account does not say otherwise.
# Doubao hands the real one out in the launch response; this is the value the
# web client uses for the same product.
FALLBACK_BOT_ID = "7338286299411103781"

# The models the web client offers. Each entry is one model the account may
# pick: the key is what the upstream expects, the mode says which product
# the model belongs to.
MODELS: list[dict[str, Any]] = [
    {
        "key": "0",
        "label": "快速",
        "mode_id": "1",
        "agent_mode": 2,
        "item_id": 0,
        "levels": [3, 4, 5],
        "default_level": 4,
    },
    {
        "key": "9",
        "label": "自动（工作）",
        "mode_id": "3",
        "agent_mode": 1,
        "item_id": 9,
        "levels": [3, 8, 5],
        "default_level": 8,
    },
]

DEFAULT_MODEL_KEY = MODELS[0]["key"]

# Upstream error code -> what we tell the user.
#
# 710022004 is Doubao's risk-control answer: the account is asked to pass a
# slider before it may chat again. It is the account's state, not the
# connector's, so the message says so instead of blaming the request.
ERROR_HINTS: dict[int, str] = {
    710020202: "豆包拒绝了这次请求（参数不兼容），请重试或更新连接器。",
    710022004: "豆包账号触发了风控验证，请先在豆包网页端完成滑块验证后再试。",
    710012004: "豆包要求人工验证：请在 https://www.doubao.com/chat/ 发一句话过掉验证后再试。",
    710022002: "豆包暂时限制了请求频率，请稍后再试。",
}

# Risk-control answers. 710022004 always means "verify this account"; 710012004
# is an ordinary rate limit unless the payload carries a decision, and a
# decision means the account has to be verified by hand.
_CHALLENGE_CODE = 710022004
_LIMIT_CODE = 710012004

# The shortest gap between two requests of the same account. Doubao counts
# them per account, and asking again too soon is answered with 710022002.
_MIN_REQUEST_INTERVAL_S = 1.5
_last_request_at = 0.0

TOOLS: list[dict[str, Any]] = [
    {
        "name": "explain_text",
        "description": (
            "Explain a short piece of text in plain language: what it means, "
            "why it matters, and what to do with it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The text to explain"},
                "model": {
                    "type": "string",
                    "description": "Optional model key; omit for the default.",
                },
                "effort": {
                    "type": "integer",
                    "description": "Optional reasoning level; omit for the model's default.",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "summarize_text",
        "description": "Summarize a longer passage into its key points.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The passage to summarize"},
                "model": {"type": "string", "description": "Optional model key"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "translate_text",
        "description": "Translate a passage into the target language.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The passage to translate"},
                "language": {
                    "type": "string",
                    "description": "Target language, e.g. 'English' or '日语'",
                },
                "model": {"type": "string", "description": "Optional model key"},
            },
            "required": ["text", "language"],
        },
    },
    {
        "name": "ask_doubao",
        "description": (
            "Ask Doubao Work anything. Use this for questions that need the "
            "user's Doubao subscription rather than a general model."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The question"},
                "model": {"type": "string", "description": "Optional model key"},
                "effort": {
                    "type": "integer",
                    "description": "Optional reasoning level",
                },
            },
            "required": ["question"],
        },
    },
    {
        "name": "list_doubao_models",
        "description": "List the Doubao Work models this account may use.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def list_tools() -> list[dict[str, Any]]:
    return TOOLS


def call_tool(creds: dict[str, Any], name: str, args: dict[str, Any]) -> str:
    if name == "list_doubao_models":
        return json.dumps(
            [{"key": m["key"], "label": m["label"]} for m in MODELS],
            ensure_ascii=False,
            indent=2,
        )

    if name == "explain_text":
        prompt = _explain_prompt(_text(args, "text"))
        model = _model(args)
        effort = _effort(args, model)
    elif name == "summarize_text":
        prompt = _summarize_prompt(_text(args, "text"))
        model = _model(args)
        effort = _effort(args, model)
    elif name == "translate_text":
        prompt = _translate_prompt(_text(args, "text"), _text(args, "language"))
        model = _model(args)
        effort = _effort(args, model)
    elif name == "ask_doubao":
        prompt = _text(args, "question")
        model = _model(args)
        effort = _effort(args, model)
    else:
        raise ValueError(f"unknown tool: {name}")

    reply = chat(creds, prompt, model_key=model, effort=effort)
    return reply


def probe_credentials(creds: dict[str, Any]) -> None:
    """Fail loudly when the cookie is wrong or the session expired."""
    session = Session(creds)
    session.launch()


def _text(args: dict[str, Any], key: str) -> str:
    value = str(args.get(key) or "").strip()
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _model(args: dict[str, Any]) -> str:
    key = str(args.get("model") or "").strip()
    if not key:
        return DEFAULT_MODEL_KEY
    if not any(m["key"] == key for m in MODELS):
        raise ValueError(f"unknown model: {key}")
    return key


def _effort(args: dict[str, Any], model_key: str) -> int:
    model = _find_model(model_key)
    asked = args.get("effort")
    if asked is None:
        return model["default_level"]
    try:
        level = int(asked)
    except (TypeError, ValueError):
        raise ValueError("effort must be an integer") from None
    if level not in model["levels"]:
        raise ValueError(
            f"effort {level} is not available for {model['label']}; choose one of {model['levels']}"
        )
    return level


def _find_model(key: str) -> dict[str, Any]:
    for model in MODELS:
        if model["key"] == key:
            return model
    raise ValueError(f"unknown model: {key}")


# The prompts are deliberately plain: the web client sends a short
# instruction plus the text, and the answer reads better for it.
def _explain_prompt(text: str) -> str:
    return f"用一句话解释这段内容的含义，并说明它为什么重要：\n{text}"


def _summarize_prompt(text: str) -> str:
    return f"总结下面这段内容的要点，用简洁的条目列出：\n{text}"


def _translate_prompt(text: str, language: str) -> str:
    return f"把下面这段内容翻译成{language}，只输出译文：\n{text}"


class Session:
    """A signed-in Doubao web session."""

    def __init__(self, creds: dict[str, Any]) -> None:
        self._cookie = _cookie_header(creds)
        self._cookies = _cookie_map(creds)
        self._bot_id = FALLBACK_BOT_ID
        self._launched = False
        # A stable id for this session. Doubao checks the device ids against
        # each other, not against a particular browser, so one generated per
        # session is enough.
        self._device_id = _device_id()

    def _cookie_value(self, name: str) -> str:
        return self._cookies.get(name, "")

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Agw-Js-Conv": "str",
            "Origin": BASE_URL,
            "Referer": f"{BASE_URL}/",
            "User-Agent": USER_AGENT,
            "Cookie": self._cookie,
            "Accept": "text/event-stream",
        }

    def _params(self, extra: dict[str, Any] | None = None) -> dict[str, str]:
        params = dict(CLIENT_PARAMS)
        params["pc_version"] = CLIENT_VERSION
        params["doubao_pc_version"] = CLIENT_VERSION
        params["os"] = "windows"
        # The browser identifies the device with three ids. Doubao only checks
        # that they are consistent with each other, so a session that does not
        # carry them gets a generated set instead of a broken request.
        web_id = self._cookie_value("s_v_web_id") or self._device_id
        device_id = self._cookie_value("__tea__ug__uid") or self._device_id
        params["web_id"] = web_id
        params["tea_uuid"] = web_id
        params["device_id"] = device_id
        # The fingerprint is the browser's own id with a "verify_" prefix.
        # The account's cookie may already carry that form.
        fingerprint = self._cookie_value("s_v_web_id")
        params["fp"] = fingerprint if fingerprint.startswith("verify_") else f"verify_{web_id}"
        ttwid = self._cookie_value("ttwid")
        if ttwid:
            params["ttwid"] = ttwid
        params["region"] = "CN"
        params["sys_region"] = "CN"
        params["tz_name"] = _local_timezone()
        if extra:
            params.update({k: str(v) for k, v in extra.items()})
        return params

    def launch(self) -> dict[str, Any]:
        """Ask Doubao who this account is. Also resolves the bot id."""
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                f"{BASE_URL}/alice/user/launch",
                params=self._params(),
                headers=self._headers(),
                json={},
            )
        if response.status_code in (401, 403):
            raise ValueError("豆包 Cookie 无效或已过期，请重新登录豆包网页端并复制新的 Cookie")
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") not in (0, None):
            raise ValueError(f"豆包拒绝了登录校验: {payload.get('msg') or payload.get('code')}")
        data = payload.get("data") or {}
        bot = str(data.get("assistant_bot_id") or "")
        if bot.isdigit():
            self._bot_id = bot
        self._launched = True
        return data

    def chat(self, prompt: str, model_key: str, effort: int) -> str:
        global _last_request_at
        if not self._launched:
            self.launch()
        model = _find_model(model_key)
        body = _build_body(prompt, model, effort, self._bot_id)
        _wait_for_turn()
        _last_request_at = time.monotonic()
        with (
            httpx.Client(timeout=120.0) as client,
            client.stream(
                "POST",
                f"{BASE_URL}/chat/completion",
                params=self._params(),
                headers=self._headers(),
                json=body,
            ) as response,
        ):
            if response.status_code in (401, 403):
                raise ValueError("豆包 Cookie 无效或已过期，请重新登录豆包网页端并复制新的 Cookie")
            response.raise_for_status()
            return _read_reply(response.iter_lines())


def _wait_for_turn() -> None:
    """Hold the next request back so two calls do not land together."""
    global _last_request_at
    wait = _MIN_REQUEST_INTERVAL_S - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)


def chat(
    creds: dict[str, Any], prompt: str, model_key: str = DEFAULT_MODEL_KEY, effort: int = 0
) -> str:
    """Send one message to Doubao and return the reply text."""
    session = Session(creds)
    if not effort:
        effort = _find_model(model_key)["default_level"]
    return session.chat(prompt, model_key, effort)


def _cookie_pairs(raw: str) -> list[tuple[str, str]]:
    """The name/value pairs of a pasted Cookie header."""
    pairs: list[tuple[str, str]] = []
    for part in raw.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name = name.strip()
        if name:
            pairs.append((name, value.strip()))
    return pairs


def _cookie_map(creds: dict[str, Any]) -> dict[str, str]:
    """The pasted cookie as a name → value map."""
    raw = str(creds.get("token") or creds.get("cookie") or "").strip()
    if raw and "=" not in raw:
        # A bare value: treat it as the session id.
        raw = f"sessionid={raw}"
    return dict(_cookie_pairs(raw))


def _device_id() -> str:
    """A device id for this session.

    The browser's device id lives in the page's local storage, which a
    pasted cookie does not carry. Doubao only checks the ids against each
    other, so a generated one works: it must be stable for the session and
    look like the ids the browser sends.
    """
    global _DEVICE_ID
    if _DEVICE_ID is None:
        _DEVICE_ID = str(random.randint(10**17, 10**18 - 1))
    return _DEVICE_ID


_DEVICE_ID: str | None = None


def _local_timezone() -> str:
    """The machine's timezone name, the way the browser reports it."""
    import datetime

    return datetime.datetime.now().astimezone().tzname() or "UTC"


def _cookie_header(creds: dict[str, Any]) -> str:
    """Build the Cookie header from the stored credential.

    The user pastes either a full cookie string or just the sessionid; a bare
    sessionid is enough for the endpoints this connector uses.
    """
    raw = str(creds.get("token") or creds.get("cookie") or "").strip()
    if not raw:
        raise ValueError("请填写豆包 Cookie")
    if "=" not in raw:
        # A bare value: treat it as the session id.
        raw = f"sessionid={raw}"
    parts = []
    for name, value in _cookie_pairs(raw):
        if name in ("sessionid", "ttwid", "s_v_web_id", "odin_tt", "uid_tt", "sid_tt"):
            parts.append(f"{name}={value}")
    if not any(p.startswith("sessionid=") for p in parts):
        raise ValueError("豆包 Cookie 里缺少 sessionid，请从已登录的豆包网页端重新复制")
    return "; ".join(parts)


def _build_body(
    prompt: str,
    model: dict[str, Any],
    effort: int,
    bot_id: str,
) -> dict[str, Any]:
    """The request body Doubao's web client sends.

    The shape matters: a flat ``messages`` array is rejected as an invalid
    parameter. A message carries content blocks, and the conversation is
    created per request (``need_create_conversation``) so nothing is kept.
    """
    text_block = {
        "block_type": 10000,
        "block_id": str(uuid.uuid4()),
        "parent_id": "",
        "content": {
            "text_block": {
                "text": prompt,
                "icon_url": "",
                "icon_url_dark": "",
                "summary": "",
            },
            "pc_event_block": "",
        },
        "meta_info": [],
        "extra_info": {},
        "append_fields": [],
    }
    return {
        "client_meta": {
            "bot_id": bot_id,
            "conversation_id": "",
            "local_conversation_id": f"local_{uuid.uuid4().hex}",
            "last_section_id": "",
            "last_message_index": 0,
            "local_permissions": [],
        },
        "messages": [
            {
                "local_message_id": str(uuid.uuid4()),
                "message_status": 0,
                "content_block": [text_block],
            }
        ],
        "option": {
            "need_create_conversation": True,
            "send_message_scene": "",
            "create_time_ms": int(time.time() * 1000),
            "unique_key": str(uuid.uuid4()),
            "agent_mode": model["agent_mode"],
            "need_deep_think": model["item_id"],
            "model_config": {
                "model_item_key": model["key"],
                "model_extra_params": {},
                "reasoning_effort": effort,
            },
            "aggregate_params": {
                "mention_skill_list": "[]",
                "mention_plugin_list": "[]",
                "mention_ext": "[{}]",
                "conversation_mode": "",
                "mode_id": model["mode_id"],
                "model_item_key": model["key"],
                "agent_mode": str(model["agent_mode"]),
                "reasoning_effort": str(effort),
                "provider_id": "",
            },
            "sse_recv_event_options": {"support_chunk_delta": True},
            "support_lazy_fetch_stream": False,
            "recovery_option": {
                "is_recovery": False,
                "req_create_time_sec": int(time.time()),
                "append_sse_event_scene": 0,
            },
            "message_from": 0,
            "scene_type": 0,
            "collect_id": "",
            "is_audio": False,
            "answer_with_suggest": False,
            "tts_switch": False,
            "click_clear_context": False,
            "from_suggest": False,
            "is_regen": False,
            "is_replace": False,
            "disable_sse_cache": False,
            "select_text_action": "",
            "start_seq": 0,
            "regen_query_id": [],
            "edit_query_id": [],
            "regen_instruction": "",
            "is_ai_playground": False,
            "is_old_user": True,
            "message_storage_type": 0,
            "related_deleted_message_ids": {},
            "connector_info_list": [],
            "general_task_param": {
                "runtime_type": 0,
                "agent_task_param": {},
                "project_id": "",
                "server_do_compare": True,
            },
            "queue_client_state": {
                "queue_enabled": True,
                "queue_is_empty": True,
                "queue_submit_mode": 2,
            },
            "shared_app_id": "",
            "shared_app_name": "",
            "is_from_click_option": False,
            "is_from_click_softlink": False,
            "is_select_text": False,
            "no_replace_for_regen": False,
            "resend_for_regen": False,
        },
        "chat_ability": {},
        "ext": {
            "agent_mode": str(model["agent_mode"]),
            "use_deep_think": str(model["item_id"]),
            "general_task_param": (
                '{"runtime_type":0,"agent_task_param":{},"project_id":"","server_do_compare":true}'
            ),
            "collection_id": "",
            "is_finish": "1",
            "commerce_credit_config_enable": "0",
        },
    }


def _read_reply(lines: Any) -> str:
    """Read the SSE stream and return the assistant's text."""
    parts: list[str] = []
    error_code: int | None = None
    error_message = ""
    payloads: list[dict[str, Any]] = []
    for raw in lines:
        if not raw:
            continue
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "{}":
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        if "error_code" in data and data.get("error_code"):
            error_code = int(data["error_code"])
            error_message = str(data.get("error_msg") or "")
            payloads.append(data)
            break
        text = _reply_text(data)
        if text:
            parts.append(text)
    if error_code is not None:
        hint = ERROR_HINTS.get(error_code, f"豆包返回错误 {error_code}: {error_message}")
        if error_code == _LIMIT_CODE and not _has_decision(payloads):
            # A plain rate limit, not a request for manual verification.
            hint = "豆包暂时限制了请求频率，请稍后再试。"
        raise ValueError(hint)
    reply = "".join(parts).strip()
    if not reply:
        raise ValueError("豆包没有返回内容")
    return reply


def _has_decision(payloads: list[dict[str, Any]]) -> bool:
    """True when the payload carries a risk-control decision.

    Doubao puts the decision in a JSON string on the error. Its presence is
    what separates "this account must be verified" from "too many requests".
    """
    for payload in payloads:
        extra = payload.get("extra")
        if isinstance(extra, dict) and extra.get("decision"):
            return True
    return False


def _reply_text(data: dict[str, Any]) -> str:
    """Pull the assistant's text out of one streamed chunk.

    The stream carries the text twice: as a delta (``text``) and as the
    accumulated content block. Only the delta is appended; the accumulated
    form would repeat the whole answer on every chunk.
    """
    text = data.get("text")
    if isinstance(text, str) and text:
        return text
    patch_ops = data.get("patch_op")
    if isinstance(patch_ops, list):
        for op in patch_ops:
            if not isinstance(op, dict):
                continue
            if op.get("patch_object") != 1:
                continue
            value = op.get("patch_value")
            if not isinstance(value, dict):
                continue
            for block in value.get("content_block") or []:
                if not isinstance(block, dict):
                    continue
                content = block.get("content")
                if not isinstance(content, dict):
                    continue
                text_block = content.get("text_block")
                if isinstance(text_block, dict):
                    # The accumulated form: the caller keeps the last one.
                    chunk = text_block.get("text")
                    if isinstance(chunk, str) and chunk:
                        return ""
    return ""


__all__ = [
    "ERROR_HINTS",
    "MODELS",
    "TOOLS",
    "Session",
    "call_tool",
    "chat",
    "list_tools",
    "probe_credentials",
]
