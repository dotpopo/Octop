/**
 * Ensure a navigable URL — mirrors backend `octop.infra.utils.url.normalize_nav_url`
 * so the address bar and the server never disagree (e.g. one side accepts
 * `file://` while the other does not).
 *
 * - `baidu.com` → `https://baidu.com`
 * - `localhost:8088` → `http://localhost:8088`（本机服务通常没有 TLS）
 * - `d:/shared/x.html` → `file:///d:/shared/x.html`
 * - `//host` → `https://host`
 * - 已带 `http(s)://` / `file://` 的原样返回
 * - 其它协议（`ftp://` 等）返回 `""`，不放行
 */
const LOCAL_HOST_RE =
  /^(?:localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1\]|\[::\]|10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172(?:\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2}|[a-z0-9-]+\.local|host\.docker\.internal)(?::\d+)?(?:[/?#].*)?$/i;

const WINDOWS_DRIVE_RE = /^([A-Za-z]):[/\\]/;

function toFileUrl(text: string): string {
  const drive = WINDOWS_DRIVE_RE.exec(text);
  if (drive) {
    const rest = text.slice(3).replace(/\\/g, "/");
    return `file:///${drive[1]}:/${rest}`;
  }
  return `file://${text.replace(/\\/g, "/")}`;
}

export function normalizeUrl(raw: string): string {
  const text = raw.trim();
  if (!text) return "";
  const lower = text.toLowerCase();
  if (
    lower.startsWith("http://") ||
    lower.startsWith("https://") ||
    lower.startsWith("file://")
  ) {
    return text;
  }
  if (lower.includes("://")) return "";
  if (text.startsWith("//")) return `https://${text.slice(2)}`;
  if (WINDOWS_DRIVE_RE.test(text) || text.startsWith("/")) {
    return toFileUrl(text);
  }
  if (LOCAL_HOST_RE.test(text)) return `http://${text}`;
  return `https://${text}`;
}
