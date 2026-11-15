import { memo, useState } from "react";
import cx from "classnames";
import styles from "./goal.module.less";
import {
  GOAL_QUICK_ACTIONS,
  dispatchGoalCommand,
  dispatchGoalShowDetails,
  inferReceipt,
  type GoalAction,
  type ReceiptTone,
} from "./goalCopy";

/**
 * Structured hint shown when the composer holds a bare `/goal`. Replaces the
 * old behaviour of dumping the entire usage string into the input.
 */
export const GoalCommandHint = memo(function GoalCommandHint({
  title,
  body,
  onPick,
}: {
  title: string;
  body: string;
  onPick: (command: string) => void;
}) {
  return (
    <div className={styles.hint}>
      <div className={styles.hintHead}>
        <span className={styles.hintTitle}>{title}</span>
        <span className={styles.hintBody}>{body}</span>
      </div>
      <div className={styles.hintChips}>
        {GOAL_QUICK_ACTIONS.map((action) => (
          <button
            key={action.command}
            type="button"
            className={styles.hintChip}
            title={action.openPanel ? title : action.command}
            onClick={() =>
              action.openPanel
                ? dispatchGoalShowDetails()
                : onPick(action.command)
            }
          >
            {action.label}
          </button>
        ))}
      </div>
    </div>
  );
});

/** A user-entered /goal command, visually distinct from an assistant reply. */
export const GoalCommandChip = memo(function GoalCommandChip({
  text,
}: {
  text: string;
}) {
  const trimmed = text.trim();
  const token = trimmed.startsWith("/goal") ? "/goal" : trimmed.split(/\s/, 1)[0];
  const rest = trimmed.slice(token.length).trim();
  return (
    <div className={styles.commandRow}>
      <div className={styles.commandBubble} title={trimmed}>
        <span className={styles.commandToken}>{token}</span>
        {rest ? <span className={styles.commandText}>{rest}</span> : null}
      </div>
    </div>
  );
});

const TONE_CLASS: Record<ReceiptTone, string> = {
  info: "",
  ok: styles.receiptOk,
  warn: styles.receiptWarn,
  danger: styles.receiptDanger,
};

/** System reply to a /goal command. Never rendered as assistant prose. */
export const GoalReceiptCard = memo(function GoalReceiptCard({
  text,
}: {
  text: string;
}) {
  const [feedback, setFeedback] = useState("");
  const style = inferReceipt(text);
  const mark = style.tone === "danger" ? "!" : style.tone === "warn" ? "SYS" : "OK";

  const run = (action: GoalAction) => {
    if (action.openPanel) {
      dispatchGoalShowDetails();
      return;
    }
    dispatchGoalCommand(action.command);
    setFeedback(`已填入输入框：${action.command}。按回车执行。`);
    window.setTimeout(() => setFeedback(""), 3200);
  };

  // A one-line dock notice, not a card in the middle of the transcript.
  // Progress lives in the expandable panel above the composer.
  return (
    <div className={cx(styles.receipt, TONE_CLASS[style.tone])}>
      <span className={styles.receiptMark} title="系统回执，不是助手回复">
        {mark}
      </span>
      <span className={styles.receiptTitle}>{style.title}</span>
      <span className={styles.receiptDesc} title={text}>
        {text.replace(/\s+/g, " ").trim()}
      </span>
      <div className={styles.receiptActions}>
        {style.actions.map((action, index) => (
          <button
            key={`${action.command}-${index}`}
            type="button"
            className={cx(styles.action, index === 0 && styles.actionPrimary)}
            onClick={() => run(action)}
          >
            {action.label}
          </button>
        ))}
        <button
          type="button"
          className={styles.action}
          onClick={() => dispatchGoalShowDetails()}
        >
          查看进度
        </button>
      </div>
      {feedback ? <span className={styles.receiptFeedback}>{feedback}</span> : null}
    </div>
  );
});
