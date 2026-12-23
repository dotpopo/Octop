import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Spin, Typography } from "antd";
import { CloseOutlined } from "@ant-design/icons";

import { textExplainApi } from "../api/modules/textExplain";
import type { PageSelection } from "../hooks/usePageSelection";
import styles from "./SelectionExplainPanel.module.less";

/** Where the panel sits relative to the selection, in pixels. */
const PANEL_GAP = 8;
const PANEL_WIDTH = 380;
const PANEL_MAX_HEIGHT = 420;
const VIEWPORT_MARGIN = 12;

type PanelState = "idle" | "loading" | "done" | "error";

export interface SelectionExplainPanelProps {
  selection: PageSelection;
  onClose: () => void;
}

/**
 * The explain panel that opens over a selection.
 *
 * The reply comes from the user's own Doubao Work connector, so the
 * account that pays is the account the user set up.
 */
export function SelectionExplainPanel({
  selection,
  onClose,
}: SelectionExplainPanelProps) {
  const { t } = useTranslation();
  const [state, setState] = useState<PanelState>("idle");
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const panelRef = useRef<HTMLDivElement | null>(null);
  const requestId = useRef(0);

  const position = useMemo(() => {
    const { rect } = selection;
    const width = Math.min(
      PANEL_WIDTH,
      window.innerWidth - VIEWPORT_MARGIN * 2,
    );
    const height = Math.min(
      PANEL_MAX_HEIGHT,
      window.innerHeight - VIEWPORT_MARGIN * 2,
    );
    // Prefer just under the selection; flip above when there is no room.
    let top = rect.top + rect.height + PANEL_GAP;
    if (top + height > window.innerHeight - VIEWPORT_MARGIN) {
      top = rect.top - height - PANEL_GAP;
    }
    if (top < VIEWPORT_MARGIN) top = VIEWPORT_MARGIN;
    // Keep the panel on screen when the selection is near an edge.
    let left = rect.left;
    if (left + width > window.innerWidth - VIEWPORT_MARGIN) {
      left = window.innerWidth - width - VIEWPORT_MARGIN;
    }
    if (left < VIEWPORT_MARGIN) left = VIEWPORT_MARGIN;
    return { top, left, width, height };
  }, [selection]);

  const explain = useCallback(async () => {
    const current = ++requestId.current;
    setState("loading");
    setError("");
    try {
      const result = await textExplainApi.explain({ text: selection.text });
      if (current !== requestId.current) return;
      setAnswer(result.text ?? "");
      setState("done");
    } catch (err) {
      if (current !== requestId.current) return;
      setError(err instanceof Error ? err.message : String(err));
      setState("error");
    }
  }, [selection.text]);

  useEffect(() => {
    void explain();
    return () => {
      // A newer request supersedes this one.
      requestId.current += 1;
    };
  }, [explain]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      ref={panelRef}
      className={styles.panel}
      style={{ top: position.top, left: position.left, width: position.width }}
      role="dialog"
      aria-label={t("selection.explain.title", "Explain")}
    >
      <div className={styles.header}>
        <span className={styles.title}>
          {t("selection.explain.title", "Explain")}
        </span>
        <Button
          type="text"
          size="small"
          icon={<CloseOutlined />}
          onClick={onClose}
          aria-label={t("selection.explain.close", "Close")}
        />
      </div>
      <div className={styles.selected} title={selection.text}>
        {selection.text}
      </div>
      <div className={styles.body}>
        {state === "loading" ? (
          <div className={styles.loading}>
            <Spin size="small" />
            <span>{t("selection.explain.loading", "Explaining...")}</span>
          </div>
        ) : null}
        {state === "error" ? (
          <Typography.Text type="danger" className={styles.error}>
            {error}
          </Typography.Text>
        ) : null}
        {state === "done" ? (
          <div className={styles.answer}>{answer}</div>
        ) : null}
      </div>
    </div>
  );
}
