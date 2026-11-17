/**
 * Put text into the composer from outside its subtree.
 *
 * The transcript and the composer are separate trees, so a message-level
 * affordance (the team verdict's next step, for example) cannot hand a string
 * to the input by props without threading a callback through every layer. The
 * page already listens for ``octop:goal-command`` on ``window`` for the same
 * reason; this is the same channel with a narrower job: fill, never send.
 */

export const COMPOSER_PREFILL_EVENT = "octop:composer-prefill";

export function requestComposerPrefill(text: string): void {
  const value = text.trim();
  if (!value) return;
  window.dispatchEvent(
    new CustomEvent(COMPOSER_PREFILL_EVENT, { detail: { text: value } }),
  );
}

export function readComposerPrefill(event: Event): string {
  const detail = (event as CustomEvent<{ text?: string }>).detail;
  return String(detail?.text || "").trim();
}
