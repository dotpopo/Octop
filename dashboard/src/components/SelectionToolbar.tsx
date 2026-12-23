import { useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "antd";
import { CopyOutlined, HighlightOutlined } from "@ant-design/icons";

import type { PageSelection } from "../hooks/usePageSelection";
import styles from "./SelectionToolbar.module.less";

/** Where the toolbar sits relative to the selection, in pixels. */
const GAP = 8;
const MARGIN = 12;

export interface SelectionToolbarProps {
  selection: PageSelection;
  onExplain: () => void;
  onCopy: () => void;
  onClose: () => void;
}

/**
 * The action bar that opens over a selection.
 *
 * Selecting text only opens this; nothing is sent anywhere until one of the
 * actions is chosen. A selection the reader never meant to ask about costs
 * nothing.
 */
export function SelectionToolbar({
  selection,
  onExplain,
  onCopy,
  onClose,
}: SelectionToolbarProps) {
  const { t } = useTranslation();

  const position = useMemo(() => {
    const { rect } = selection;
    // Under the selection, and back up when there is no room below.
    const width = 190;
    let top = rect.top + rect.height + GAP;
    if (top + 44 > window.innerHeight - MARGIN) {
      top = Math.max(MARGIN, rect.top - 44 - GAP);
    }
    let left = rect.left;
    if (left + width > window.innerWidth - MARGIN) {
      left = window.innerWidth - width - MARGIN;
    }
    if (left < MARGIN) left = MARGIN;
    return { top, left };
  }, [selection]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      className={styles.toolbar}
      style={{ top: position.top, left: position.left }}
      role="toolbar"
      aria-label={t("selection.toolbar.label", "Selection actions")}
    >
      <Button
        type="text"
        size="small"
        icon={<HighlightOutlined />}
        onClick={onExplain}
        className={styles.action}
      >
        {t("selection.toolbar.explain", "Explain")}
      </Button>
      <Button
        type="text"
        size="small"
        icon={<CopyOutlined />}
        onClick={onCopy}
        className={styles.action}
      >
        {t("selection.toolbar.copy", "Copy")}
      </Button>
      <button
        type="button"
        className={styles.close}
        onClick={onClose}
        aria-label={t("selection.toolbar.close", "Close")}
      >
        ×
      </button>
    </div>
  );
}
