import { useCallback, useEffect, useRef, useState } from "react";

/**
 * The text the user has selected in the page.
 *
 * `range` is kept so the caller can position a panel over the selection
 * instead of guessing where it is.
 */
export interface PageSelection {
  text: string;
  rect: { top: number; left: number; width: number; height: number };
}

const MAX_SELECTION_LENGTH = 8000;

/** Read the current selection and where it sits on screen. */
function readSelection(): PageSelection | null {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0)
    return null;
  const text = selection.toString().trim();
  if (!text) return null;
  const range = selection.getRangeAt(0);
  const rect = range.getBoundingClientRect();
  if (!rect || (rect.width === 0 && rect.height === 0)) return null;
  return {
    text:
      text.length > MAX_SELECTION_LENGTH
        ? text.slice(0, MAX_SELECTION_LENGTH)
        : text,
    rect: {
      top: rect.top,
      left: rect.left,
      width: rect.width,
      height: rect.height,
    },
  };
}

export interface PageSelectionState {
  selection: PageSelection | null;
  /** Hide the panel; the next selection shows it again. */
  dismiss: () => void;
}

/**
 * Watch for a text selection in the page.
 *
 * A selection is reported once it settles: the events fire on every mouse
 * move during a drag, and a panel that follows the cursor while the user is
 * still selecting is in the way. `settleMs` is the quiet period before the
 * selection is reported.
 */
export function usePageSelection(settleMs = 120): PageSelectionState {
  const [selection, setSelection] = useState<PageSelection | null>(null);
  const timer = useRef<number | null>(null);
  const lastText = useRef<string>("");

  const clear = useCallback(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
    lastText.current = "";
    setSelection(null);
  }, []);

  useEffect(() => {
    const schedule = () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => {
        timer.current = null;
        const current = readSelection();
        if (!current) {
          // The selection went away: the panel must go with it.
          if (lastText.current) {
            lastText.current = "";
            setSelection(null);
          }
          return;
        }
        if (current.text === lastText.current) return;
        lastText.current = current.text;
        setSelection(current);
      }, settleMs);
    };

    const onMouseUp = () => schedule();
    const onKeyUp = (event: KeyboardEvent) => {
      // Shift+arrow extends a selection without a mouse.
      if (event.shiftKey || event.key === "Shift") schedule();
    };
    const onSelectionChange = () => schedule();

    document.addEventListener("mouseup", onMouseUp, true);
    document.addEventListener("keyup", onKeyUp, true);
    document.addEventListener("selectionchange", onSelectionChange);
    window.addEventListener("blur", clear);

    return () => {
      document.removeEventListener("mouseup", onMouseUp, true);
      document.removeEventListener("keyup", onKeyUp, true);
      document.removeEventListener("selectionchange", onSelectionChange);
      window.removeEventListener("blur", clear);
      if (timer.current !== null) window.clearTimeout(timer.current);
    };
  }, [settleMs, clear]);

  const dismiss = useCallback(() => {
    lastText.current = "";
    setSelection(null);
  }, []);

  return { selection, dismiss };
}
