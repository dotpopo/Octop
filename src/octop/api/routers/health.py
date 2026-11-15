"""Liveness probe (no auth)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from octop.api.deps import get_server

router = APIRouter()


@router.get("", summary="Health check")
async def health(server: Any = Depends(get_server)) -> dict[str, Any]:
    """Liveness probe: database reachability, user count, and loaded agents. No auth required."""
    bound = server.database_bound
    users = server.user_manager.count() if server.user_manager is not None else 0
    agents = (
        len(server.app_runtime.agent_registry.list_rows()) if server.app_runtime is not None else 0
    )
    # agent 在后台逐个启动：agents_running 是数据库行数（含还没加载的），
    # agents_ready 才是真正能接请求的数量。两者在启动窗口内会不同。
    ready = (
        server.app_runtime.agent_registry.loaded_agent_count()
        if server.app_runtime is not None
        else 0
    )
    channels: list[dict[str, Any]] = []
    runtime = getattr(server, "app_runtime", None)
    gateway = getattr(runtime, "gateway", None) if runtime is not None else None
    report = getattr(gateway, "channel_health", None)
    if callable(report):
        channels = report()
    return {
        "ok": True,
        "started_at": server._started_at,
        "db": bound,
        "users_loaded": users,
        "agents_running": agents,
        "agents_ready": ready,
        "channels": channels,
    }
