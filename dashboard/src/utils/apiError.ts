import type { TFunction } from "i18next";

export interface ParsedApiError {
  code?: string;
  message?: string;
  details?: Record<string, unknown>;
}

/** Parse Octop API error envelope from a thrown request() Error. */
export function parseApiError(error: unknown): ParsedApiError | null {
  if (!(error instanceof Error)) return null;
  const raw = error.message;
  const jsonStart = raw.indexOf("{");
  if (jsonStart < 0) return null;
  try {
    const body = JSON.parse(raw.slice(jsonStart)) as {
      error?: {
        code?: string;
        message?: string;
        details?: Record<string, unknown>;
      };
      detail?: unknown;
      message?: string;
    };
    if (body.error && typeof body.error === "object") {
      return {
        code: typeof body.error.code === "string" ? body.error.code : undefined,
        message:
          typeof body.error.message === "string"
            ? body.error.message
            : undefined,
        details:
          body.error.details && typeof body.error.details === "object"
            ? body.error.details
            : undefined,
      };
    }
    if (typeof body.detail === "string" && body.detail.trim()) {
      return { message: body.detail };
    }
    if (typeof body.message === "string" && body.message.trim()) {
      return { message: body.message };
    }
  } catch {
    return null;
  }
  return null;
}

const NOT_FOUND_ERROR_CODES = new Set([
  "NOT_FOUND",
  "KNOWLEDGE_NOT_FOUND",
  "SKILL_PACKAGE_NOT_FOUND",
]);

/** True when a failed ``request`` / ``requestBlob`` looks like HTTP 404 / NOT_FOUND. */
export function isNotFoundApiError(error: unknown): boolean {
  const parsed = parseApiError(error);
  if (parsed?.code && NOT_FOUND_ERROR_CODES.has(parsed.code)) return true;
  const msg = error instanceof Error ? error.message : String(error ?? "");
  return /\b404\b/i.test(msg) || /not found/i.test(msg);
}

/**
 * 把服务端返回的原始文本净化成适合展示的一行提示。
 *
 * 反向代理（Cloudflare / nginx）出错时会返回整页 HTML，直接显示出来就是
 * 一堆 `<!DOCTYPE html>...`，用户完全看不懂。这里统一识别并换成可读文案；
 * 普通文本则原样保留（过长时截断）。
 *
 * 放在这一层是因为错误文本有多条来源：fetch 封装、XMLHttpRequest 上传、
 * WebSocket 回调等。只有在这里兜底，才能保证「不管从哪条路来」都干净。
 */
export function sanitizeServerText(raw: string, status?: number): string {
  const text = String(raw ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (!text) return "";
  if (/^<(?:!doctype|html|body|head|title)/i.test(text)) {
    return status !== undefined && status >= 500
      ? gatewayStatusText(status)
      : "服务返回了非预期的响应";
  }
  return text.length > 200 ? `${text.slice(0, 200)}…` : text;
}

/** 5xx 的通用文案（拿不到有用正文时用）。 */
export function gatewayStatusText(status: number): string {
  return status >= 502 && status <= 504
    ? "服务暂时不可达，请稍后重试（网关错误）"
    : "服务端出错了，请稍后重试";
}

/** 从 `Request failed: 502 ...` / `Upload failed: 502 ...` 里取状态码。 */
export function statusFromErrorMessage(message: string): number | undefined {
  const matched = /\b(?:Request|Upload) failed:\s*(\d{3})\b/.exec(message);
  return matched ? Number(matched[1]) : undefined;
}

/**
 * Turn a failed API call into user-facing text.
 * When `t` is provided, known `apiErrors.<CODE>` keys take precedence.
 */
export function apiErrorMessage(
  error: unknown,
  fallback: string,
  t?: TFunction,
): string {
  const parsed = parseApiError(error);
  if (parsed?.code && t) {
    const key = `apiErrors.${parsed.code}`;
    const translated = t(key, parsed.details ?? {});
    if (translated !== key) {
      const reason = parsed.details?.reason;
      if (typeof reason === "string" && reason.trim()) {
        const base = translated.replace(/[。.]\s*$/, "");
        return `${base}：${reason.trim()}`;
      }
      // Prefer server detail when it carries more than the generic code message.
      if (
        parsed.message &&
        parsed.message.trim() &&
        parsed.message.trim() !== translated.trim()
      ) {
        return sanitizeServerText(parsed.message) || fallback;
      }
      return translated;
    }
  }
  if (parsed?.message) return sanitizeServerText(parsed.message) || fallback;
  if (error instanceof Error && error.message.trim()) {
    const status = statusFromErrorMessage(error.message);
    const dashIdx = error.message.indexOf(" - ");
    if (dashIdx >= 0) {
      const tail = error.message.slice(dashIdx + 3).trim();
      if (tail) return sanitizeServerText(tail, status) || fallback;
    }
    // 正文拿不到但状态码是 5xx：给通用文案，
    // 别把 "Upload failed: 502 -" 这种只剩壳子的字符串丢给用户。
    if (status !== undefined && status >= 500) return gatewayStatusText(status);
    return sanitizeServerText(error.message, status) || fallback;
  }
  // Plain string errors (e.g. WebSocket onError callbacks that pass a raw
  // backend-supplied message rather than throwing an Error instance).
  if (typeof error === "string" && error.trim()) {
    return sanitizeServerText(error) || fallback;
  }
  return fallback;
}

/** Probe responses carry `error_code` beside a raw `error` string. Prefer the locale copy. */
export function probeErrorMessage(
  result: {
    error?: string;
    error_code?: string;
    details?: Record<string, unknown>;
  },
  fallback: string,
  t?: TFunction,
): string {
  if (result.error_code && t) {
    const key = `apiErrors.${result.error_code}`;
    const translated = t(key, result.details ?? {});
    if (translated !== key) return translated;
  }
  if (result.error?.trim()) return result.error.trim();
  return fallback;
}

/** Resolve a desktop/browser WebSocket error payload for display. */
export function wsStreamErrorMessage(
  error: { code?: string; message: string; details?: Record<string, unknown> },
  fallback: string,
  t?: TFunction,
): string {
  if (error.code && t) {
    const key = `apiErrors.${error.code}`;
    const translated = t(key, { ...(error.details ?? {}), defaultValue: "" });
    if (translated && translated !== key) return translated;
  }
  if (error.message.trim()) return error.message;
  return fallback;
}
