import { always, eventually, now } from "@antithesishq/bombadil";
import { actions, extract, registerCustomAction } from "@antithesishq/bombadil/browser";

// Defaults give us the crashes we care about most: uncaught exceptions,
// unhandled rejections, console errors and 4xx/5xx responses.
export * from "@antithesishq/bombadil/browser/defaults";

// The dashboard draws a splash before the login form. With no action that
// always exists, Bombadil captures an empty action set at t=0 and exits with
// "no actions available". This waits out the boot and is a no-op afterwards.
const settle = registerCustomAction("settle", async (_document, _window) => {
  await new Promise((resolve) => setTimeout(resolve, 1500));
});

export const settleAction = actions(() => [settle()]);

const rootChildren = extract(
  (state) => state.document.getElementById("root")?.childElementCount ?? 0,
);

const onMissingPage = extract((state) =>
  (state.document.body?.innerText ?? "").includes("页面不存在"),
);

const overflowPx = extract((state) => {
  const el = state.document.documentElement;
  return el ? el.scrollWidth - el.clientWidth : 0;
});

// A route transition may unmount the tree for a frame. Anything longer than
// two seconds is a white screen, which is how the knowledge preview broke.
export const appNeverStaysBlank = always(
  now(() => rootChildren.current === 0).implies(
    eventually(() => rootChildren.current > 0).within(2, "seconds"),
  ),
);

// Clicking around must not fall through the router into the 404 shell.
export const neverLandsOnMissingPage = always(() => !onMissingPage.current);

// Our UI spec forbids horizontal scrolling at the default viewport. The
// knowledge cards used to overflow when filenames were long.
export const noHorizontalOverflow = always(() => overflowPx.current <= 1);
