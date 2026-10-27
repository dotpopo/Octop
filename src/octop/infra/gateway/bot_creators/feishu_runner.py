"""Feishu bot-creator subprocess runner (shared by API and CLI)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from octop.infra.utils.subprocess_io import parse_subprocess_json_lines

ALLOWED_PLATFORMS = frozenset({"feishu", "lark"})

_STATE_FILE_PREFIXES = {"feishu": "octop-feishu-bot", "lark": "octop-lark-bot"}


def _state_file_prefix(platform: str) -> str:
    return _STATE_FILE_PREFIXES.get(platform, "octop-feishu-bot")


def bot_creator_state_file(platform: str = "feishu") -> Path:
    """Where the creator subprocess persists its progress/credentials."""
    return Path(tempfile.gettempdir()) / f"{_state_file_prefix(platform)}-creator-state.json"


def legacy_bot_creator_state_file(platform: str = "feishu") -> Path:
    """Location used by creators that hard-coded ``/tmp`` as the state dir."""
    return Path(
        os.path.abspath(
            os.path.join(os.sep + "tmp", f"{_state_file_prefix(platform)}-creator-state.json")
        )
    )


def bot_creator_state_files(platform: str = "feishu") -> list[Path]:
    files = [bot_creator_state_file(platform)]
    legacy = legacy_bot_creator_state_file(platform)
    if legacy != files[0]:
        files.append(legacy)
    return files


def remove_bot_creator_state(platform: str = "feishu") -> None:
    """Drop stale state files so a new run never inherits the previous result."""
    for path in bot_creator_state_files(platform):
        try:
            path.unlink()
        except OSError:
            pass


def load_bot_creator_state(
    platform: str = "feishu", *, min_mtime: float = 0.0
) -> dict[str, Any] | None:
    """Return the newest creator state file written at/after *min_mtime*."""
    best: dict[str, Any] | None = None
    best_mtime = 0.0
    for path in bot_creator_state_files(platform):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime < min_mtime or mtime <= best_mtime:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            best, best_mtime = data, mtime
    return best


def credentials_from_state(state: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """Pull ``(app_id, app_secret)`` out of a completed creator state file."""
    if not state or state.get("phase") != "done":
        return None, None
    app_id = state.get("app_id")
    app_secret = state.get("app_secret")
    if not app_id or not app_secret:
        return None, None
    return str(app_id), str(app_secret)


def bot_creator_script(name: str) -> Path:
    script = (Path(__file__).resolve().parent / name).resolve()
    expected_parent = script.parent.resolve()
    if not str(script).startswith(str(expected_parent)):
        raise RuntimeError("invalid bot creator script path")
    if not script.is_file():
        raise FileNotFoundError(f"{name} not found")
    return script


def start_feishu_creator(
    *,
    platform: str,
    avatar_url: str | None = None,
    greeting: str | None = None,
) -> subprocess.Popen[bytes]:
    if platform not in ALLOWED_PLATFORMS:
        raise ValueError(f"platform must be one of {sorted(ALLOWED_PLATFORMS)}")
    script_path = bot_creator_script("feishu_bot_creator.py")
    cmd = [sys.executable, str(script_path), "create", "--platform", platform]
    if avatar_url:
        cmd.extend(["--avatar-url", avatar_url])
    if greeting:
        cmd.extend(["--greeting", greeting])
    # NOCA:DangerousSubprocessUseAudit(argv list with shell=False; platform allowlisted, script path validated)
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
        shell=False,
    )


def _qr_url_from_event(ev: dict[str, Any]) -> str | None:
    content = ev.get("content", "")
    if isinstance(content, str) and content.startswith("http"):
        return content
    try:
        qr_data = json.loads(content) if isinstance(content, str) else content
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(qr_data, dict):
        return None
    url = qr_data.get("url")
    return str(url) if url else None


def extract_feishu_credentials(
    lines: list[dict[str, Any]],
) -> tuple[str | None, str | None, str | None]:
    """Return ``(qr_url, app_id, app_secret)`` from creator stdout events."""
    qr_url = None
    app_id = None
    app_secret = None
    for ev in lines:
        if ev.get("action") == "show_qrcode":
            parsed = _qr_url_from_event(ev)
            if parsed:
                qr_url = parsed
        if ev.get("action") == "finish" and ev.get("level") == "success":
            data = ev.get("data", {})
            if isinstance(data, dict):
                app_id = data.get("app_id")
                app_secret = data.get("app_secret")
    return qr_url, app_id, app_secret


def poll_feishu_creator(
    proc: subprocess.Popen[bytes], lines: list[dict[str, Any]]
) -> dict[str, Any]:
    """Read new JSON lines from *proc* and update accumulated *lines*."""
    new_lines = parse_subprocess_json_lines(proc)
    lines.extend(new_lines)
    return_code = proc.poll()
    finished = return_code is not None
    if finished and proc.stdout:
        remaining_bytes = proc.stdout.read()
        if remaining_bytes:
            for line in remaining_bytes.decode("utf-8", errors="replace").strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                try:
                    lines.append(json.loads(line))
                except json.JSONDecodeError:
                    lines.append({"action": "log", "level": "info", "step": "raw", "message": line})
    status = "running"
    if finished:
        status = "finished" if return_code == 0 else "failed"
    qr_url, app_id, app_secret = extract_feishu_credentials(lines)
    return {
        "status": status,
        "events": new_lines,
        "qr_url": qr_url,
        "app_id": app_id,
        "app_secret": app_secret,
        "return_code": return_code,
    }


def stop_feishu_creator(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        proc.kill()
        proc.wait(timeout=5)
