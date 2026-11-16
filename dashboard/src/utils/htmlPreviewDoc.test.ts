import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";

import {
  buildHtmlPreviewDocument,
  HTML_STATE_MESSAGE_KEY,
} from "./htmlPreviewDoc";

/**
 * A stand-in for the real checklist page: its own script reads ``localStorage``
 * while parsing (that is how annotations get restored) and writes through it.
 * The real page builds keys as ``am-<kind>:${location.pathname}``.
 */
const PAGE = `<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>checklist</title></head>
<body>
<script>
  window.__readAtParse = localStorage.getItem("am-remark:/shared/a.html");
  window.__write = function (key, value) { localStorage.setItem(key, value); };
  window.__remove = function (key) { localStorage.removeItem(key); };
</script>
</body>
</html>`;

function loadDoc(srcdoc: string): JSDOM {
  return new JSDOM(srcdoc, {
    runScripts: "dangerously",
    url: "https://octop.invalid/",
  });
}

type PreviewWindow = Window & {
  __readAtParse: string | null;
  __write: (k: string, v: string) => void;
  __remove: (k: string) => void;
  localStorage: { getItem: (k: string) => string | null };
};

/** Collect the snapshots the shim posts back to its parent. */
function capture(dom: JSDOM): Record<string, string>[] {
  const seen: Record<string, string>[] = [];
  dom.window.addEventListener("message", (event) => {
    const data = (event as MessageEvent).data as Record<string, unknown> | null;
    if (data && data[HTML_STATE_MESSAGE_KEY]) {
      seen.push(data.state as Record<string, string>);
    }
  });
  return seen;
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("buildHtmlPreviewDocument", () => {
  it("injects the shim before the document's own scripts", () => {
    const doc = buildHtmlPreviewDocument(PAGE, { a: "1" });
    const shimIdx = doc.indexOf("data-octop-html-state");
    const pageIdx = doc.indexOf("__readAtParse");
    expect(shimIdx).toBeGreaterThan(-1);
    expect(shimIdx).toBeLessThan(pageIdx);
    // 必须落在 <head> 之后，保证 DOM 解析顺序不变
    expect(shimIdx).toBeGreaterThan(doc.indexOf("<head>"));
  });

  it("seeds the shim so a reopened document restores its annotations", () => {
    const seed = {
      "am-remark:/shared/a.html":
        '[{"key":"b1","kind":"suggestion","note":"改这里"}]',
      "am-reply:/shared/a.html": '{"asks":{}}',
    };
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, seed));
    // 页面脚本在解析阶段就读到了服务端存的那份快照
    expect((dom.window as PreviewWindow).__readAtParse).toBe(
      seed["am-remark:/shared/a.html"],
    );
  });

  it("mirrors writes back to the parent so they can be persisted", async () => {
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, { existing: "kept" }));
    const seen = capture(dom);
    const win = dom.window as PreviewWindow;

    win.__write(
      "am-remark:/shared/a.html",
      '[{"key":"b1","kind":"keep","note":"OK"}]',
    );
    await tick();
    expect(seen.length).toBeGreaterThan(0);
    // 全量快照：新值 + 之前 seed 进来的旧值都在（key 已归一化）
    expect(seen[seen.length - 1]["am-remark"]).toBe(
      '[{"key":"b1","kind":"keep","note":"OK"}]',
    );
    expect(seen[seen.length - 1].existing).toBe("kept");

    win.__remove("existing");
    await tick();
    expect(seen[seen.length - 1].existing).toBeUndefined();
  });

  it("escapes a closing script tag in the seed", () => {
    const doc = buildHtmlPreviewDocument(PAGE, {
      evil: "</script><script>alert(1)</script>",
    });
    // 种子 JSON 里不能出现未转义的 </script>，否则会提前截断脚本块
    const shim = doc.slice(doc.indexOf("<script data-octop-html-state"));
    const injected = shim.slice(0, shim.indexOf("</script>"));
    expect(injected).not.toContain("</script><script>");
    expect(injected).toContain("\\u003c/script");
  });

  it("keeps non-URL keys intact", () => {
    const seed = {
      "/usr/local/x": "posix",
      "am-remark:C:\\shared\\a.html": "windows",
      "form:1": "numbered",
    };
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, seed));
    const win = dom.window as PreviewWindow;
    // 不是 URL 派生后缀的 key 必须原样保留，否则会串数据
    expect(win.localStorage.getItem("/usr/local/x")).toBe("posix");
    expect(win.localStorage.getItem("am-remark:C:\\shared\\a.html")).toBe(
      "windows",
    );
    expect(win.localStorage.getItem("form:1")).toBe("numbered");
  });
});

describe("storage key canonicalisation", () => {
  // 页面用 `${prefix}:${location.pathname}` 拼 key，而 srcdoc iframe 的
  // pathname 因浏览器而异（Chrome="srcdoc"）。不归一化的话，本地写的批注
  // 远程浏览器读不到 —— 这正是"只有本地能看到"的原因。
  it("maps every pathname spelling onto one key", () => {
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, {}));
    const win = dom.window as PreviewWindow;

    for (const spelling of [
      "am-reply:srcdoc",
      "am-reply:/",
      "am-reply:/knowledge-bases",
      "am-reply:",
      "am-reply",
    ]) {
      win.__write(spelling, "same-value");
    }
    // 五种写法都应归并到同一个 key
    expect(win.localStorage.getItem("am-reply:srcdoc")).toBe("same-value");
    expect(win.localStorage.getItem("am-reply")).toBe("same-value");
  });

  it("migrates a legacy srcdoc-suffixed snapshot on load", () => {
    // 服务端里已存在旧格式 key（本地浏览器写的 am-reply:srcdoc）
    const legacy = { "am-reply:srcdoc": '{"comments":{"B":"1111112233"}}' };
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, legacy));
    const win = dom.window as PreviewWindow;
    // 归一化后，用任何一种写法都能读到同一条批注
    expect(win.localStorage.getItem("am-reply:srcdoc")).toBe(
      '{"comments":{"B":"1111112233"}}',
    );
    expect(win.localStorage.getItem("am-reply:/anything")).toBe(
      '{"comments":{"B":"1111112233"}}',
    );
  });

  it("keeps remark and reply stores separate", () => {
    const dom = loadDoc(buildHtmlPreviewDocument(PAGE, {}));
    const win = dom.window as PreviewWindow;
    win.__write("am-remark:srcdoc", "marks");
    win.__write("am-reply:srcdoc", "replies");
    expect(win.localStorage.getItem("am-remark:srcdoc")).toBe("marks");
    expect(win.localStorage.getItem("am-reply:srcdoc")).toBe("replies");
  });
});

describe("in-page anchors", () => {
  it("injects a handler that scrolls instead of reloading the srcdoc frame", () => {
    const doc = buildHtmlPreviewDocument(PAGE, {});
    expect(doc).toContain("data-octop-html-anchors");
    expect(doc).toContain("history.replaceState");
    expect(doc).toContain('a[href]');
  });
});
