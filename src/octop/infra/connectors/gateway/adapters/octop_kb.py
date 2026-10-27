"""Octop built-in knowledge-base gateway — read *and* write.

Octop ships a single knowledge tool, ``search_knowledge``
(``octop/infra/knowledge/tools.py``), and it is read-only. Agents therefore can
retrieve passages but can never *file* anything into a knowledge base. This
adapter fills that gap: it talks to the local control plane over loopback HTTP
so the agent can create documents, append notes and reindex.

Credentials are not required: the adapter mints its own short-lived control
plane token from the install's own ``secrets`` table, so the connector needs no
user input beyond an optional default knowledge base.
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

import httpx

from octop.infra.utils.paths import PathLayout

_TIMEOUT_S = 30.0
_TOKEN_TTL_S = 600
_DEFAULT_USER_ID = 1
_MAX_TEXT_CHARS = 200_000


TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_knowledge_bases",
        "description": (
            "List the Octop knowledge bases the connector user can see. Call this first "
            "when you do not know which knowledge base to file into."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_documents",
        "description": "List documents in one knowledge base, optionally under a folder path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kb_id": {"type": "string", "description": "Knowledge base ID."},
                "path": {
                    "type": "string",
                    "description": "Optional folder path to narrow the listing.",
                },
            },
            "required": ["kb_id"],
        },
    },
    {
        "name": "read_document",
        "description": (
            "Read the raw editable text of a markdown or plain-text document. "
            "Binary documents (PDF/DOCX/PPTX) are not readable this way."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kb_id": {"type": "string"},
                "doc_id": {"type": "string"},
            },
            "required": ["kb_id", "doc_id"],
        },
    },
    {
        "name": "write_text_document",
        "description": (
            "Create a NEW markdown or plain-text document in a knowledge base and index it. "
            "Use this to file notes, summaries or research output. If a document with the "
            "same name already exists, use update_document instead."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kb_id": {"type": "string", "description": "Target knowledge base ID."},
                "name": {
                    "type": "string",
                    "description": "File name, with or without extension (max 200 chars).",
                },
                "content": {"type": "string", "description": "Full document body."},
                "format": {
                    "type": "string",
                    "enum": ["md", "txt"],
                    "description": "Text format, default md.",
                },
                "path": {
                    "type": "string",
                    "description": "Optional parent folder path, without the filename.",
                },
            },
            "required": ["kb_id", "name", "content"],
        },
    },
    {
        "name": "update_document",
        "description": (
            "Replace the body of an existing markdown or plain-text document and reindex it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kb_id": {"type": "string"},
                "doc_id": {"type": "string"},
                "content": {"type": "string", "description": "New full document body."},
            },
            "required": ["kb_id", "doc_id", "content"],
        },
    },
    {
        "name": "reindex_document",
        "description": (
            "Rebuild the search index of one document, or of a whole knowledge base "
            "when doc_id is omitted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kb_id": {"type": "string"},
                "doc_id": {
                    "type": "string",
                    "description": "Omit to reindex every document in the knowledge base.",
                },
            },
            "required": ["kb_id"],
        },
    },
]


def list_tools() -> list[dict[str, Any]]:
    return TOOLS


def call_tool(creds: dict[str, Any], name: str, args: dict[str, Any]) -> str:
    user_id = _user_id(creds)
    if name == "list_knowledge_bases":
        return _list_bases(user_id)
    if name == "list_documents":
        return _list_documents(user_id, args)
    if name == "read_document":
        return _read_document(user_id, args)
    if name == "write_text_document":
        return _write_text_document(user_id, args)
    if name == "update_document":
        return _update_document(user_id, args)
    if name == "reindex_document":
        return _reindex(user_id, args)
    raise ValueError(f"unknown tool: {name}")


def probe_credentials(creds: dict[str, Any]) -> None:
    """Reach the control plane and list knowledge bases. Raises when unusable."""
    _list_bases(_user_id(creds))


# --------------------------------------------------------------------------
# Control plane access
# --------------------------------------------------------------------------


def _user_id(creds: dict[str, Any]) -> int:
    raw = creds.get("user_id")
    try:
        value = int(str(raw).strip()) if raw not in (None, "") else _DEFAULT_USER_ID
    except (TypeError, ValueError):
        value = _DEFAULT_USER_ID
    return value if value > 0 else _DEFAULT_USER_ID


def _layout() -> PathLayout:
    return PathLayout.from_env()


def _base_url() -> str:
    """Read the live bind port from config.json; fall back to the default."""
    port = 8088
    try:
        raw = json.loads((_layout().root / "config.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            port = int(raw.get("port") or port)
    except Exception:
        pass
    return f"http://127.0.0.1:{port}"


def _token(user_id: int) -> str:
    """Mint a short-lived control-plane token from the install's own JWT secret."""
    import jwt

    db = _layout().db
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT v FROM secrets WHERE k='jwt'").fetchone()
        if row is None or not row[0]:
            raise ValueError("找不到控制面的 JWT 密钥（secrets 表缺少 jwt）")
        secret = row[0]
        name_row = con.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
        uname = str(name_row[0]) if name_row and name_row[0] else "admin"
        role_row = con.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        role = str(role_row[0]) if role_row and role_row[0] else "admin"
    finally:
        con.close()

    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "uname": uname,
            "role": role,
            "iat": now,
            "exp": now + _TOKEN_TTL_S,
        },
        secret,
        algorithm="HS256",
    )


def _request(
    method: str,
    path: str,
    *,
    user_id: int,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    url = f"{_base_url()}/api/knowledge-bases{path}"
    headers = {
        "Authorization": f"Bearer {_token(user_id)}",
        "Accept": "application/json",
    }
    try:
        with httpx.Client(timeout=_TIMEOUT_S) as client:
            resp = client.request(method, url, params=params, json=body, headers=headers)
    except httpx.HTTPError as exc:
        raise ValueError(f"连不上 Octop 控制面（{_base_url()}）：{exc}") from exc

    if resp.status_code >= 400:
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = str(payload.get("message") or payload.get("detail") or "")
        except Exception:
            detail = resp.text[:200]
        raise ValueError(f"知识库操作失败（HTTP {resp.status_code}）{detail}".strip())

    if resp.status_code == 204 or not resp.content:
        return None
    try:
        return resp.json()
    except Exception:
        return resp.text


def _text(value: Any, *, required: bool, field: str, limit: int = _MAX_TEXT_CHARS) -> str:
    out = str(value or "").strip()
    if required and not out:
        raise ValueError(f"{field} 不能为空")
    if len(out) > limit:
        raise ValueError(f"{field} 过长（上限 {limit} 字符，当前 {len(out)}）")
    return out


def _ok(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------


def _list_bases(user_id: int) -> str:
    rows = _request("GET", "", user_id=user_id)
    bases = rows if isinstance(rows, list) else []
    if not bases:
        return "当前没有任何可见的知识库。"
    lines = [f"共 {len(bases)} 个知识库："]
    for item in bases:
        if not isinstance(item, dict):
            continue
        kb_id = item.get("id") or item.get("kb_id") or ""
        name = item.get("name") or ""
        desc = item.get("description") or ""
        count = item.get("document_count")
        suffix = f"，{count} 个文档" if count is not None else ""
        lines.append(f"- {name}（id={kb_id}{suffix}）{desc}")
    return "\n".join(lines)


def _list_documents(user_id: int, args: dict[str, Any]) -> str:
    kb_id = _text(args.get("kb_id"), required=True, field="kb_id", limit=200)
    params: dict[str, Any] = {}
    path = _text(args.get("path"), required=False, field="path", limit=500)
    if path:
        params["path"] = path
    rows = _request("GET", f"/{kb_id}/documents", user_id=user_id, params=params or None)
    docs = rows if isinstance(rows, list) else (rows or {}).get("documents", [])
    if not docs:
        return f"知识库 {kb_id} 里没有文档。"
    lines = [f"知识库 {kb_id} 共 {len(docs)} 个文档："]
    for item in docs:
        if not isinstance(item, dict):
            continue
        label = item.get("path") or item.get("filename") or ""
        if item.get("is_dir"):
            lines.append(f"- [文件夹] {label}")
            continue
        detail = []
        if item.get("content_type"):
            detail.append(str(item["content_type"]))
        if item.get("chunk_count") is not None:
            detail.append(f"{item['chunk_count']} 块")
        if item.get("status") and item["status"] != "ready":
            detail.append(f"状态={item['status']}")
        suffix = f"，{'，'.join(detail)}" if detail else ""
        lines.append(f"- {label}（id={item.get('id') or ''}{suffix}）")
    return "\n".join(lines)


def _read_document(user_id: int, args: dict[str, Any]) -> str:
    kb_id = _text(args.get("kb_id"), required=True, field="kb_id", limit=200)
    doc_id = _text(args.get("doc_id"), required=True, field="doc_id", limit=200)
    payload = _request("GET", f"/{kb_id}/documents/{doc_id}/content", user_id=user_id)
    if isinstance(payload, dict):
        # The endpoint returns the body under ``text``; keep ``content`` as a fallback.
        for key in ("text", "content"):
            value = payload.get(key)
            if isinstance(value, str):
                return value
    return _ok(payload)


def _write_text_document(user_id: int, args: dict[str, Any]) -> str:
    kb_id = _text(args.get("kb_id"), required=True, field="kb_id", limit=200)
    name = _text(args.get("name"), required=True, field="name", limit=200)
    content = _text(args.get("content"), required=False, field="content")
    fmt = str(args.get("format") or "md").strip().lower()
    if fmt not in ("md", "txt"):
        fmt = "md"
    body: dict[str, Any] = {"name": name, "format": fmt, "content": content}
    path = _text(args.get("path"), required=False, field="path", limit=500)
    if path:
        body["path"] = path
    created = _request("POST", f"/{kb_id}/documents/text", user_id=user_id, body=body)
    doc_id = created.get("id") if isinstance(created, dict) else None
    return f"已写入知识库 {kb_id}：{name}（doc_id={doc_id}），索引已排队。"


def _update_document(user_id: int, args: dict[str, Any]) -> str:
    kb_id = _text(args.get("kb_id"), required=True, field="kb_id", limit=200)
    doc_id = _text(args.get("doc_id"), required=True, field="doc_id", limit=200)
    content = _text(args.get("content"), required=False, field="content")
    _request(
        "PUT",
        f"/{kb_id}/documents/{doc_id}/content",
        user_id=user_id,
        body={"content": content},
    )
    return f"已更新文档 {doc_id}（知识库 {kb_id}），索引已排队。"


def _reindex(user_id: int, args: dict[str, Any]) -> str:
    kb_id = _text(args.get("kb_id"), required=True, field="kb_id", limit=200)
    doc_id = _text(args.get("doc_id"), required=False, field="doc_id", limit=200)
    if doc_id:
        _request(
            "POST", f"/{kb_id}/documents/{doc_id}/reindex", user_id=user_id, body={}
        )
        return f"已重建文档 {doc_id} 的索引。"
    _request("POST", f"/{kb_id}/reindex", user_id=user_id, body={})
    return f"已重建知识库 {kb_id} 的全部索引。"
