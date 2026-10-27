"""URL helpers shared across infra and API layers."""

from __future__ import annotations

import re

# 本机 / 局域网主机：这些基本没有 TLS，补 https:// 只会连不上。
_LOCAL_HOST_RE = re.compile(
    r"^(?:localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1\]|\[::\]|"
    r"10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|"
    r"172(?:\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2}|"
    r"[a-z0-9-]+\.local|host\.docker\.internal)"
    r"(?::\d+)?(?:[/?#].*)?$",
    re.IGNORECASE,
)

# Windows 盘符绝对路径：``d:/x``、``D:\x``。
_WINDOWS_DRIVE_RE = re.compile(r"^([A-Za-z]):[/\\]")


def _to_file_url(text: str) -> str:
    """``d:/x`` / ``d:\\x`` / ``/x`` → ``file:///…``."""
    drive = _WINDOWS_DRIVE_RE.match(text)
    if drive:
        rest = text[3:].replace("\\", "/")
        return f"file:///{drive.group(1)}:/{rest}"
    return "file://" + text.replace("\\", "/")


def normalize_nav_url(raw: str) -> str:
    """Normalize address-bar input into a navigable URL.

    - ``baidu.com`` → ``https://baidu.com``
    - ``localhost:8088`` → ``http://localhost:8088``（本机服务通常没有 TLS）
    - ``d:/shared/x.html`` → ``file:///d:/shared/x.html``
    - ``//host`` → ``https://host``
    - 已带 ``http(s)://`` / ``file://`` 的原样返回
    - 其它协议（``ftp://`` 等）返回 ``""``，不放行

    空输入 → ``""``。
    """
    text = raw.strip()
    if not text:
        return ""
    lower = text.lower()
    if lower.startswith(("http://", "https://", "file://")):
        return text
    if "://" in lower:
        return ""
    if text.startswith("//"):
        # Protocol-relative URL (e.g. pasted from a page source): keep the host
        # and force https, instead of producing "https:////host" with an empty
        # host name.
        return f"https://{text[2:]}"
    if _WINDOWS_DRIVE_RE.match(text) or text.startswith("/"):
        return _to_file_url(text)
    if _LOCAL_HOST_RE.match(text):
        return f"http://{text}"
    return f"https://{text}"
