"""Workspace browser default home URL.

The dashboard's browser panel used to hard-code ``https://cloud.tencent.com``
in the frontend, so every user/device showed the same URL with no way to
change it. This router persists one server-side value instead, so a change
applies to every workspace browser opened afterwards.

  GET /api/browser/default-url → {"url": "...", "default": "..."}
  PUT /api/browser/default-url ← {"url": "..."}  (empty resets)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from octop.api.deps import current_user, get_server
from octop.infra.errors import ErrorCode, OctopError
from octop.infra.utils.url import normalize_nav_url

router = APIRouter()

DEFAULT_HOME_URL = "https://cloud.tencent.com"
_SETTING_KEY = "browser.default_url"


def _current(server: Any) -> str:
    raw = server.services.settings_repo.get(_SETTING_KEY)
    text = str(raw or "").strip()
    return text or DEFAULT_HOME_URL


@router.get(
    "/browser/default-url",
    summary="Default home URL for the workspace browser",
)
async def get_default_url(
    _: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    return {"url": _current(server), "default": DEFAULT_HOME_URL}


class DefaultUrlBody(BaseModel):
    url: str = Field(
        ...,
        description="Home URL for new workspace browser panels. Empty resets to the built-in default.",
    )


@router.put(
    "/browser/default-url",
    summary="Set the workspace browser default home URL",
)
async def set_default_url(
    body: DefaultUrlBody,
    _: Any = Depends(current_user),
    server: Any = Depends(get_server),
) -> dict[str, Any]:
    raw = (body.url or "").strip()
    if not raw:
        server.services.settings_repo.set(_SETTING_KEY, "")
        return {"url": DEFAULT_HOME_URL, "default": DEFAULT_HOME_URL}

    # 用与地址栏同一套归一化：``baidu.com`` → ``https://baidu.com``，
    # ``localhost:8088`` → ``http://localhost:8088``，盘符路径 → ``file://``。
    url = normalize_nav_url(raw)
    if not url:
        raise OctopError(
            ErrorCode.BROWSER_URL_INVALID,
            f"unsupported url: {raw!r}",
        )
    server.services.settings_repo.set(_SETTING_KEY, url)
    return {"url": url, "default": DEFAULT_HOME_URL}
