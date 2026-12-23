import { useCallback, useEffect, useState } from "react";

import { SelectionExplainPanel } from "./SelectionExplainPanel";
import { SelectionToolbar } from "./SelectionToolbar";
import {
  usePageSelection,
  type PageSelection,
} from "../hooks/usePageSelection";

/**
 * Opens a small action bar over whatever the user has selected.
 *
 * Mounted once, at the app shell, so a selection is picked up wherever the
 * user reads: a chat, a document, a log.
 *
 * Selecting text only opens the bar. Nothing is requested until an action is
 * chosen, so a selection the reader did not mean to ask about costs
 * nothing — and the reader may not want an answer at all.
 */
export function SelectionExplainHost() {
  const { selection, dismiss } = usePageSelection();
  const [active, setActive] = useState<PageSelection | null>(null);
  const [explaining, setExplaining] = useState(false);

  // A new selection replaces the old one; the same text keeps the bar where
  // it is instead of reopening it under the cursor.
  useEffect(() => {
    if (!selection) {
      setActive(null);
      setExplaining(false);
      return;
    }
    setExplaining(false);
    setActive((current) =>
      current && current.text === selection.text ? current : selection,
    );
  }, [selection]);

  const close = useCallback(() => {
    setActive(null);
    setExplaining(false);
    dismiss();
  }, [dismiss]);

  const explain = useCallback(() => {
    setExplaining(true);
  }, []);

  const copy = useCallback(() => {
    if (!active) return;
    void navigator.clipboard?.writeText(active.text);
    close();
  }, [active, close]);

  if (!active) return null;

  if (explaining) {
    return <SelectionExplainPanel selection={active} onClose={close} />;
  }

  return (
    <SelectionToolbar
      selection={active}
      onExplain={explain}
      onCopy={copy}
      onClose={close}
    />
  );
}
