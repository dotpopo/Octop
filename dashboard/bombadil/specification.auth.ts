// Authenticated variant. `token.txt` is generated locally and must never be
// committed; see docs/agent-notes/bombadil.md.
import token from "./token.txt" with { type: "text" };
import { always, eventually, now } from "@antithesishq/bombadil";
import { actions, extract, registerCustomAction } from "@antithesishq/bombadil/browser";

export * from "@antithesishq/bombadil/browser/defaults";

const signIn = registerCustomAction("signIn", async (_document, window) => {
  window.localStorage.setItem("auth_token", token.trim());
  window.location.href = "/chat";
  await new Promise((resolve) => setTimeout(resolve, 2000));
});

export const signInAction = actions(() => [signIn()]);

const settle = registerCustomAction("settle", async () => {
  await new Promise((resolve) => setTimeout(resolve, 1500));
});

export const settleAction = actions(() => [settle()]);

const rootChildren = extract(
  (state) => state.document.getElementById("root")?.childElementCount ?? 0,
);
const hasComposer = extract((state) =>
  Boolean(state.document.querySelector("textarea")),
);
const onMissingPage = extract((state) =>
  (state.document.body?.innerText ?? "").includes("页面不存在"),
);
const overflowPx = extract((state) => {
  const el = state.document.documentElement;
  return el ? el.scrollWidth - el.clientWidth : 0;
});

export const appNeverStaysBlank = always(
  now(() => rootChildren.current === 0).implies(
    eventually(() => rootChildren.current > 0).within(2, "seconds"),
  ),
);

export const neverLandsOnMissingPage = always(() => !onMissingPage.current);

export const noHorizontalOverflow = always(() => overflowPx.current <= 1);

export const chatKeepsComposer = always(
  now(() => hasComposer.current).implies(
    eventually(() => hasComposer.current),
  ),
);
