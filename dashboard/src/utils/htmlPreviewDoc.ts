/**
 * Build the ``srcdoc`` for a sandboxed HTML preview with a localStorage bridge.
 *
 * Why this exists
 * ---------------
 * The preview iframe is sandboxed **without** ``allow-same-origin`` on purpose:
 * the dashboard keeps its JWT in ``localStorage``, so a same-origin frame
 * running uploaded HTML could read the token. But an opaque origin also means
 * ``localStorage`` throws, so any page that stores annotations/checkboxes there
 * loses them on every reload.
 *
 * This injects a shim *before* the document's own scripts:
 *   - ``localStorage`` / ``sessionStorage`` become in-memory maps seeded with a
 *     server-persisted snapshot,
 *   - every mutation posts the full snapshot to the parent, which debounces and
 *     saves it, so annotations survive reloads and are shared.
 */

export const HTML_STATE_MESSAGE_KEY = "__octopKbHtmlState";

const SHIM_TEMPLATE = (seedJson: string) => `
<script data-octop-html-state>
(function () {
  var KEY = ${JSON.stringify(HTML_STATE_MESSAGE_KEY)};

  // 页面用 \`\${prefix}:\${location.pathname}\` 当存储 key，而 srcdoc iframe 的
  // pathname 各浏览器取值不同（Chrome 是 "srcdoc"，别的可能返回父页路径或空）。
  // 直接把这段 URL 派生后缀剥掉，让同一份批注在任何浏览器/设备上都是同一个
  // key —— 否则本地写的批注远程读不到。
  function canonKey(k) {
    k = String(k);
    var i = k.indexOf(":");
    if (i <= 0) return k;
    var tail = k.slice(i + 1);
    var p = "";
    try { p = location.pathname || ""; } catch (e) {}
    if (tail === "srcdoc" || tail === p || tail === "" || tail.charAt(0) === "/") {
      return k.slice(0, i);
    }
    return k;
  }

  var m = new Map();
  Object.entries(${seedJson}).forEach(function (e) { m.set(canonKey(e[0]), e[1]); });
  function snapshot() {
    var out = {};
    m.forEach(function (v, k) { out[k] = v; });
    return out;
  }
  function push() {
    try { parent.postMessage({ [KEY]: 1, state: snapshot() }, "*"); } catch (e) {}
  }
  var api = {
    getItem: function (k) { k = canonKey(k); return m.has(k) ? m.get(k) : null; },
    setItem: function (k, v) { m.set(canonKey(k), String(v)); push(); },
    removeItem: function (k) { m.delete(canonKey(k)); push(); },
    clear: function () { m.clear(); push(); },
    key: function (i) { var ks = Array.from(m.keys()); return i < ks.length ? ks[i] : null; }
  };
  Object.defineProperty(api, "length", { get: function () { return m.size; } });
  // A second call would throw on non-configurable properties; the shim simply
  // stays off and the page behaves exactly as it does today.
  try { Object.defineProperty(window, "localStorage", { configurable: true, get: function () { return api; } }); } catch (e) {}
  try { Object.defineProperty(window, "sessionStorage", { configurable: true, get: function () { return api; } }); } catch (e) {}
  // 关标签页时再推一次：父页的 pagehide 之前先把自己的快照发出去，
  // 否则最后一条批注可能停在 postMessage 队列里没被消费。
  window.addEventListener("pagehide", push);
  window.addEventListener("beforeunload", push);
})();
</script>`;

/** Escape ``<`` so the seed JSON cannot terminate the script block early. */
function safeJson(value: Record<string, string>): string {
  return JSON.stringify(value ?? {}).replace(/</g, "\\u003c");
}

/**
 * Keep in-page ``#anchor`` links inside the srcdoc frame.
 *
 * A fragment click in a ``srcdoc`` iframe navigates the frame to
 * ``about:srcdoc#id``, which Chrome treats as a document reload: the preview
 * flashes and loses its scroll position (a table-of-contents click can look
 * like an endless refresh). Scroll the target ourselves and rewrite the hash
 * with ``history.replaceState``, which never reloads.
 */
const ANCHOR_SHIM = `
<script data-octop-html-anchors>
(function () {
  function jump(rawId) {
    var id = rawId;
    try { id = decodeURIComponent(rawId); } catch (e) {}
    if (!id) return false;
    var el = document.getElementById(id);
    if (!el) {
      var named = document.getElementsByName(id)[0];
      el = named || null;
    }
    if (!el) return false;
    try { el.scrollIntoView({ block: "start" }); } catch (e) { el.scrollIntoView(); }
    try { history.replaceState(null, "", "#" + id); } catch (e) {}
    return true;
  }
  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var node = event.target;
    if (!node || node.nodeType !== 1) return;
    var link = node.closest ? node.closest('a[href]') : null;
    if (!link) return;
    var href = link.getAttribute("href") || "";
    if (href.charAt(0) !== "#") return;
    if (jump(href.slice(1))) event.preventDefault();
  }, true);
})();
</script>`;

/** Inject the bridge right after ``<head>`` (or at the top as a fallback). */
export function buildHtmlPreviewDocument(
  html: string,
  seed: Record<string, string>,
): string {
  const shim = SHIM_TEMPLATE(safeJson(seed)) + ANCHOR_SHIM;
  const lower = html.toLowerCase();

  const headIdx = lower.indexOf("<head");
  if (headIdx >= 0) {
    const close = lower.indexOf(">", headIdx);
    if (close >= 0) {
      return `${html.slice(0, close + 1)}${shim}${html.slice(close + 1)}`;
    }
  }
  const htmlIdx = lower.indexOf("<html");
  if (htmlIdx >= 0) {
    const close = lower.indexOf(">", htmlIdx);
    if (close >= 0) {
      return `${html.slice(0, close + 1)}${shim}${html.slice(close + 1)}`;
    }
  }
  const doctypeEnd = lower.indexOf(">");
  if (lower.startsWith("<!doctype") && doctypeEnd >= 0) {
    return `${html.slice(0, doctypeEnd + 1)}${shim}${html.slice(doctypeEnd + 1)}`;
  }
  return shim + html;
}
