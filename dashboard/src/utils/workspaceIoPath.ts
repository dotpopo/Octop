/**
 * Shared path helpers for dashboard → workspace download / file / preview APIs.
 *
 * Rule: host-absolute paths stay absolute (``file://…``) so
 * ``BackendWorkspace`` materialize failback can find virtual ``root_dir`` nests.
 * Only canonicalize for dock tab keys / list identity — not for I/O URLs.
 */

/**
 * Windows 盘符前缀：``/d:/``、``d:``、``/d/``、``d/`` 都算。
 * 冒号经常被省略（``file://d/shared/x``），所以分开处理。
 */
const WINDOWS_DRIVE_PREFIX_RE = /^\/?([A-Za-z])(?::)?\//;

/**
 * Strip ``file://`` from *raw* and return a host path.
 *
 * Windows drive letters survive in every spelling:
 *   file:///d:/shared/x → d:/shared/x
 *   file://d:/shared/x  → d:/shared/x
 *   file://d/shared/x   → d:/shared/x   (冒号被省掉了)
 *   file:///Users/x     → /Users/x      (POSIX 原样)
 *
 * 直接用 ``new URL(src).pathname`` 会把盘符丢掉（``file://d/x`` 的
 * netloc 是 ``d``，pathname 只剩 ``/x``），Windows 上就找不到文件。
 */
export function fileUrlToPath(raw: string): string {
  const trimmed = raw.trim();
  // 反斜杠形式（file://D:\shared\x）也要能进：先统一成正斜杠，
  // 和 normalizeIoPath 对普通路径的处理保持一致。
  const body = trimmed.slice("file://".length).replace(/\\/g, "/");
  if (body.startsWith("//")) {
    return body.slice(1);
  }
  const drive = WINDOWS_DRIVE_PREFIX_RE.exec(body);
  if (drive) {
    const rest = body.slice(drive[0].length).replace(/^\/+/, "");
    return rest ? `${drive[1]}:/${rest}` : `${drive[1]}:/`;
  }
  return body.startsWith("/") || /^[A-Za-z]:/.test(body) ? body : `/${body}`;
}

/** Normalize ``file://`` and backslashes; keep abs vs relative shape. */
export function normalizeIoPath(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (trimmed.toLowerCase().startsWith("file://")) {
    return fileUrlToPath(trimmed);
  }
  return trimmed.replace(/\\/g, "/");
}

/**
 * True for host filesystem absolutes (``/…``, ``file://``, drive letter).
 * Leading ``/outbound`` / ``/inbound`` are workspace keys, not host abs.
 */
export function isHostAbsolutePath(path: string): boolean {
  const raw = path.trim().replace(/\\/g, "/");
  if (!raw) return false;
  if (raw.toLowerCase().startsWith("file://")) return true;
  if (
    raw === "/outbound" ||
    raw === "/inbound" ||
    raw.startsWith("/outbound/") ||
    raw.startsWith("/inbound/")
  ) {
    return false;
  }
  if (/^[A-Za-z]:/.test(raw) || raw.startsWith("\\\\")) return true;
  return raw.startsWith("/");
}

/**
 * Strip only the virtual root prefix ``/workspace/…``.
 * Does not touch host paths that contain a ``workspace`` directory segment.
 */
export function stripVirtualWorkspaceRoot(posix: string): string {
  const p = posix.replace(/\\/g, "/");
  if (p === "/workspace") return "";
  if (p.startsWith("/workspace/")) return p.slice("/workspace/".length);
  return p;
}

/**
 * Path form for agent workspace download / file APIs
 * (absolute → ``file://``, legacy ``/outbound`` → relative).
 */
export function toWorkspaceApiPath(resolvedPath: string): string {
  const raw = resolvedPath.trim();
  if (!raw) return raw;
  if (raw.toLowerCase().startsWith("file://")) {
    return raw;
  }
  const posix = raw.replace(/\\/g, "/");
  if (
    posix.startsWith("/outbound/") ||
    posix.startsWith("/inbound/") ||
    posix === "/outbound" ||
    posix === "/inbound"
  ) {
    return posix.replace(/^\//, "");
  }
  if (posix.startsWith("/") || /^[A-Za-z]:/.test(raw)) {
    return posix.startsWith("/") ? `file://${posix}` : `file:///${posix}`;
  }
  return posix;
}

/**
 * Dock / chat download API path.
 *
 * Host-absolute tool paths are **not** collapsed to workspace-relative keys —
 * that would break virtual ``root_dir`` nests. Relative keys pass through.
 */
export function toDockWorkspaceApiPath(raw: string): string {
  const normalized = normalizeIoPath(raw);
  if (!normalized) return "";
  return toWorkspaceApiPath(normalized);
}
