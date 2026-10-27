import { useEffect, useMemo, useRef, useState } from "react";

import {
  HTML_STATE_MESSAGE_KEY,
  buildHtmlPreviewDocument,
} from "../utils/htmlPreviewDoc";

type StateMap = Record<string, string>;

interface HtmlPreviewFrameProps {
  /** Raw HTML source of the document. */
  html: string;
  /** Load the previously persisted localStorage snapshot (annotations, …). */
  loadState?: () => Promise<StateMap>;
  /** Persist a new snapshot. Called debounced after the page mutates storage. */
  saveState?: (state: StateMap) => Promise<unknown>;
}

/**
 * Sandboxed HTML preview that keeps the page's ``localStorage`` working.
 *
 * The frame keeps an opaque origin (no ``allow-same-origin``) so uploaded HTML
 * cannot touch the dashboard's cookies/JWT; the injected shim mirrors storage
 * into the parent, which saves it server-side.
 */
export default function HtmlPreviewFrame({
  html,
  loadState,
  saveState,
}: HtmlPreviewFrameProps) {
  const [seed, setSeed] = useState<StateMap | null>(null);
  const saveRef = useRef(saveState);
  saveRef.current = saveState;
  const frameRef = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!loadState) {
      setSeed({});
      return;
    }
    void (async () => {
      try {
        const state = await loadState();
        if (!cancelled) setSeed(state && typeof state === "object" ? state : {});
      } catch {
        if (!cancelled) setSeed({});
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loadState]);

  useEffect(() => {
    let timer: number | null = null;
    let pending: StateMap | null = null;

    const write = (next: StateMap) => {
      const save = saveRef.current;
      if (next && save) void save(next).catch(() => {});
    };

    const flush = () => {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
      const next = pending;
      pending = null;
      if (next) write(next);
    };

    const onMessage = (event: MessageEvent) => {
      // 只接受本预览 iframe 发来的快照，别被别的窗口覆盖。
      if (frameRef.current && event.source !== frameRef.current.contentWindow) {
        return;
      }
      const data = event.data as Record<string, unknown> | null;
      if (!data || typeof data !== "object" || !data[HTML_STATE_MESSAGE_KEY]) {
        return;
      }
      pending = (data.state ?? {}) as StateMap;
      if (timer !== null) window.clearTimeout(timer);
      timer = window.setTimeout(flush, 800);
    };

    // 关标签页 / 切后台时立刻落盘：debounce 还没跑完就离开会丢最后一条批注。
    const onLeave = () => flush();
    window.addEventListener("message", onMessage);
    window.addEventListener("pagehide", onLeave);
    document.addEventListener("visibilitychange", onLeave);

    return () => {
      window.removeEventListener("message", onMessage);
      window.removeEventListener("pagehide", onLeave);
      document.removeEventListener("visibilitychange", onLeave);
      // 关闭预览时把最后一次改动写回去，避免丢最后一条批注。
      flush();
    };
  }, []);

  const doc = useMemo(
    () => (seed ? buildHtmlPreviewDocument(html, seed) : ""),
    [html, seed],
  );

  if (seed === null) return null;

  return (
    <iframe
      ref={frameRef}
      title="HTML preview"
      srcDoc={doc}
      sandbox="allow-scripts allow-popups allow-forms allow-downloads"
      style={{
        width: "100%",
        height: "100%",
        border: "none",
        background: "#fff",
      }}
    />
  );
}
