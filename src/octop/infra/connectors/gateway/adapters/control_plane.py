"""Loopback access to the Octop control plane from a gateway adapter.

Gateway adapters run inside the control plane process but are handed only their
stored credentials, so an adapter that needs to call an Octop API mints a
short-lived token from the install's own secret and talks HTTP to itself. That
is still the right shape: the request goes through the same auth, ownership and
validation checks a dashboard click would, instead of reaching into internals.

SQLite is read directly for the secret and the user's token versions because
those reads happen before any request exists; everything else is HTTP.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import httpx

from octop.infra.auth.tokens import PURPOSE_ACCESS, sign_token
from octop.infra.utils.paths import PathLayout

TIMEOUT_S = 30.0
TOKEN_TTL_S = 600
DEFAULT_USER_ID = 1
MAX_TEXT_CHARS = 200_000


def base_url() -> str:
    """Live bind port from ``config.json``; the packaged default otherwise."""
    port = 8088
    try:
        raw = json.loads((PathLayout.from_env().root / "config.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            port = int(raw.get("port") or port)
    except Exception:
        pass
    return f"http://127.0.0.1:{port}"


def _db_path() -> Path:
    """Resolve the control-plane SQLite file the same way the server does.

    ``PathLayout.db`` assumes ``<root>/octop.db``. A dev instance started with
    ``OCTOP_DATABASE_SQLITE_PATH`` (or a config that points elsewhere) would
    then read a file that does not exist, so the env var and ``config.json``
    are checked first.
    """
    override = os.environ.get("OCTOP_DATABASE_SQLITE_PATH", "").strip()
    if override:
        return Path(override)
    layout = PathLayout.from_env()
    try:
        raw = json.loads((layout.root / "config.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            database = raw.get("database")
            if isinstance(database, dict):
                configured = str(database.get("sqlite_path") or "").strip()
                if configured:
                    return Path(configured)
    except Exception:
        pass
    return layout.db


def operator_user_id(creds: dict[str, Any]) -> int:
    raw = creds.get("user_id")
    try:
        value = int(str(raw).strip()) if raw not in (None, "") else DEFAULT_USER_ID
    except (TypeError, ValueError):
        value = DEFAULT_USER_ID
    return value if value > 0 else DEFAULT_USER_ID


def mint_token(user_id: int) -> str:
    con = sqlite3.connect(f"file:{_db_path()}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT v FROM secrets WHERE k='jwt'").fetchone()
        if row is None or not row[0]:
            raise ValueError("找不到控制面的 JWT 密钥（secrets 表缺少 jwt）")
        # The column is a BLOB of raw key bytes; older rows may be TEXT.
        raw_secret = row[0]
        secret = bytes(raw_secret) if isinstance(raw_secret, (bytes, bytearray)) else str(raw_secret).encode("utf-8")
        user = con.execute(
            "SELECT username, role, mfa_version, password_version FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
    finally:
        con.close()
    if user is None:
        raise ValueError(f"用户 {user_id} 不存在")
    uname = str(user[0] or "admin")
    role = str(user[1] or "admin")
    return sign_token(
        secret,
        sub=user_id,
        uname=uname,
        role=role,
        purpose=PURPOSE_ACCESS,
        ttl_seconds=TOKEN_TTL_S,
        mfa_version=int(user[2] or 0),
        password_version=int(user[3] or 0),
    )


def call(
    method: str,
    path: str,
    *,
    user_id: int,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    """Call ``/api<path>`` as ``user_id``; raise :class:`ValueError` with the server's message."""
    url = f"{base_url()}/api{path}"
    headers = {"Authorization": f"Bearer {mint_token(user_id)}", "Accept": "application/json"}
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            resp = client.request(method, url, params=params, json=body, headers=headers)
    except httpx.HTTPError as exc:
        raise ValueError(f"连不上 Octop 控制面（{base_url()}）：{exc}") from exc
    if resp.status_code >= 400:
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = str(payload.get("message") or payload.get("detail") or "")
        except Exception:
            detail = resp.text[:200]
        raise ValueError(f"操作失败（HTTP {resp.status_code}）{detail}".strip())
    if resp.status_code == 204 or not resp.content:
        return None
    try:
        return resp.json()
    except Exception:
        return resp.text


def text(value: Any, *, required: bool, field: str, limit: int = MAX_TEXT_CHARS) -> str:
    out = str(value or "").strip()
    if required and not out:
        raise ValueError(f"{field} 不能为空")
    if len(out) > limit:
        raise ValueError(f"{field} 过长（上限 {limit} 字符，当前 {len(out)}）")
    return out


__all__ = ["base_url", "call", "mint_token", "operator_user_id", "text"]
