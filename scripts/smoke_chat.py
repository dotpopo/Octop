"""One-turn chat smoke gate.

Connects to a running Octop instance over the dashboard chat WebSocket,
sends one user turn, and fails unless assistant text streams back and the
turn closes cleanly. This is the guard for the incident where every turn
died inside the harness bridge: a health check alone would have stayed green.

Usage:
    uv run python scripts/smoke_chat.py --port 8089 --prompt "回复 ok"

Auth: mints a short-lived access token from the control-plane SQLite file
(`secrets.jwt` + the first enabled admin). No password, no browser needed.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

import jwt
from websockets.sync.client import connect


def _db_path(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    candidate = Path(r"D:\2026\Octop\data\octop.db")
    if candidate.exists():
        return candidate
    raise SystemExit("cannot find octop.db; pass --db")


def _mint_token(db: Path, ttl: int) -> tuple[str, int]:
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        row = conn.execute("SELECT v FROM secrets WHERE k = 'jwt'").fetchone()
        if row is None:
            raise SystemExit("secrets.jwt missing in the control-plane DB")
        secret = bytes(row[0])
        user = conn.execute(
            "SELECT id, username, role, mfa_version, password_version "
            "FROM users WHERE disabled = 0 ORDER BY (role = 'admin') DESC, id LIMIT 1"
        ).fetchone()
    if user is None:
        raise SystemExit("no enabled user in the control-plane DB")
    uid, uname, role, mfa_version, password_version = user
    now = int(time.time())
    payload = {
        "sub": str(uid),
        "uname": uname,
        "role": role,
        "purpose": "access",
        "iat": now,
        "exp": now + ttl,
        "mfa_version": int(mfa_version or 0),
        "password_version": int(password_version or 0),
    }
    return jwt.encode(payload, secret, algorithm="HS256"), int(uid)


def _api(base: str, path: str, token: str, method: str = "GET") -> dict:
    req = urllib.request.Request(
        base + path,
        headers={"Authorization": f"Bearer {token}"},
        method=method,
        data=b"" if method == "POST" else None,
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _new_thread(base: str, token: str, agent_id: str) -> str | None:
    try:
        data = _api(base, f"/api/agents/{agent_id}/threads?rebind=false", token, "POST")
    except Exception:
        return None
    tid = data.get("thread_id") or data.get("id") or (data.get("thread") or {}).get("id")
    return str(tid) if tid else None


def _pick_agent(base: str, token: str, wanted: str | None, db: Path, uid: int) -> list[str]:
    """Candidate agent ids: the user's own agents first, then whatever the API lists."""
    out: list[str] = []
    if wanted:
        out.append(wanted)
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            rows = conn.execute(
                "SELECT agent_id FROM agents WHERE user_id = ? AND enabled = 1 "
                "ORDER BY updated_at DESC LIMIT 5",
                (uid,),
            ).fetchall()
        out.extend(str(r[0]) for r in rows if r[0])
    except sqlite3.Error:
        pass
    try:
        data = _api(base, "/api/agents", token)
        rows = data if isinstance(data, list) else data.get("agents") or data.get("items") or []
        out.extend(str(r.get("id")) for r in rows if r.get("id"))
    except Exception:
        pass
    seen: list[str] = []
    for item in out:
        if item not in seen:
            seen.append(item)
    if not seen:
        raise SystemExit("no agent available to chat with")
    return seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8089)
    ap.add_argument("--db", default=None)
    ap.add_argument("--agent", default=None)
    ap.add_argument("--prompt", default="只回复两个字：收到")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()

    base = f"http://{args.host}:{args.port}"
    db = _db_path(args.db)
    token, uid = _mint_token(db, ttl=600)
    candidates = _pick_agent(base, token, args.agent, db, uid)

    last_error = "no candidate agent"
    for agent_id in candidates:
        url = f"ws://{args.host}:{args.port}/api/agents/{agent_id}/chat/ws?token={token}"
        text_parts: list[str] = []
        errors: list[str] = []
        closed = False
        deadline = time.time() + args.timeout
        try:
            with connect(url, open_timeout=15, close_timeout=5, max_size=None) as ws:
                frame_out: dict[str, object] = {"type": "user_turn", "text": args.prompt}
                tid = _new_thread(base, token, agent_id)
                if tid:
                    frame_out["thread_id"] = tid
                ws.send(json.dumps(frame_out))
                while time.time() < deadline and not closed:
                    try:
                        raw = ws.recv(timeout=max(1, deadline - time.time()))
                    except TimeoutError:
                        break
                    try:
                        frame = json.loads(raw)
                    except (TypeError, ValueError):
                        continue
                    kind = frame.get("type")
                    if kind == "token":
                        piece = (
                            frame.get("content")
                            or frame.get("text")
                            or frame.get("delta")
                            or ""
                        )
                        if piece:
                            text_parts.append(str(piece))
                    elif kind == "error":
                        errors.append(str(frame.get("message") or "unknown error"))
                    elif kind == "done":
                        closed = True
                        if text_parts:
                            break
        except Exception as exc:  # handshake 403 means "no access to this agent"
            last_error = f"{type(exc).__name__}: {exc}"
            print(f"agent={agent_id} connect_failed {last_error[:120]}")
            continue

        answer = "".join(text_parts).strip()
        print(
            f"agent={agent_id} frames_text_len={len(answer)} "
            f"done={closed} errors={len(errors)}"
        )
        if answer:
            print("reply:", answer[:200].replace("\n", " "))
        for err in errors[:3]:
            print("error:", err)
        if errors and not answer:
            return 2
        if not answer:
            last_error = "no assistant text"
            continue
        if not closed:
            print("SMOKE WARN: turn never reached done")
            return 3
        print("SMOKE OK")
        return 0

    print(f"SMOKE FAIL: {last_error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
