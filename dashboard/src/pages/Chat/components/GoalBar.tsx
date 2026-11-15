import { useCallback, useEffect, useRef, useState } from "react";
import cx from "classnames";
import { useTranslation } from "react-i18next";
import {
  octopThreadsApi,
  type GoalState,
} from "../../../api/modules/octopThreads";
import styles from "./goal.module.less";
import {
  dispatchGoalCommand,
  dispatchGoalShowDetails,
  phaseActions,
  phaseChip,
  stopReasonCopy,
} from "./goalCopy";

interface GoalBarProps {
  agentId: string | null;
  threadId: string | null;
}

interface GoalUpdatedDetail {
  threadId?: string | null;
  goal?: GoalState | null;
}

interface GoalReceiptDetail {
  threadId?: string | null;
  kind?: string;
  stopReason?: string;
  body?: string;
  objective?: string;
  rounds?: number;
}

const EVENT_NAME = "octop:goal-updated";
const RECEIPT_EVENT = "octop:goal-receipt";

/**
 * One-line dock strip above the composer. All details live in the floating
 * progress window; nothing expands inside the transcript (ZCode explicitly
 * rejects fixed expanded cards because they cover the conversation).
 */
export default function GoalBar({ agentId, threadId }: GoalBarProps) {
  const { t } = useTranslation();
  const [goal, setGoal] = useState<GoalState | null>(null);
  const [terminal, setTerminal] = useState<GoalReceiptDetail | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [feedback, setFeedback] = useState("");
  const pendingRef = useRef(false);
  const feedbackTimer = useRef(0);

  const notify = useCallback((text: string) => {
    setFeedback(text);
    window.clearTimeout(feedbackTimer.current);
    feedbackTimer.current = window.setTimeout(() => setFeedback(""), 3200);
  }, []);

  useEffect(() => {
    if (!agentId || !threadId) {
      setGoal(null);
      setTerminal(null);
      return;
    }
    let cancelled = false;
    octopThreadsApi
      .history(agentId, threadId, { limit: 1 })
      .then((detail) => {
        if (!cancelled) setGoal(detail.goal ?? null);
      })
      .catch(() => {
        if (!cancelled) setGoal(null);
      });
    return () => {
      cancelled = true;
    };
  }, [agentId, threadId]);

  useEffect(() => {
    const onUpdated = (event: Event) => {
      const detail = (event as CustomEvent<GoalUpdatedDetail>).detail;
      if (!detail || (detail.threadId && detail.threadId !== threadId)) return;
      setGoal(detail.goal ?? null);
      setEditing(false);
      if (detail.goal && detail.goal.phase !== "complete") setTerminal(null);
    };
    const onReceipt = (event: Event) => {
      const detail = (event as CustomEvent<GoalReceiptDetail>).detail;
      if (!detail || (detail.threadId && detail.threadId !== threadId)) return;
      setTerminal(detail);
    };
    window.addEventListener(EVENT_NAME, onUpdated);
    window.addEventListener(RECEIPT_EVENT, onReceipt);
    return () => {
      window.removeEventListener(EVENT_NAME, onUpdated);
      window.removeEventListener(RECEIPT_EVENT, onReceipt);
    };
  }, [threadId]);

  useEffect(() => () => window.clearTimeout(feedbackTimer.current), []);

  const run = useCallback(
    (command: string) => {
      if (pendingRef.current) return;
      pendingRef.current = true;
      dispatchGoalCommand(command);
      notify(`已填入输入框：${command}。按回车执行。`);
      window.setTimeout(() => {
        pendingRef.current = false;
      }, 400);
    },
    [notify],
  );

  const saveObjective = useCallback(() => {
    const value = draft.trim();
    if (!value) {
      notify("目标不能为空");
      return;
    }
    setEditing(false);
    run(`/goal ${value}`);
  }, [draft, notify, run]);

  if (!goal) return null;

  const phase = goal.phase;
  const armed = goal.armed !== false;
  const barTone =
    phase === "blocked"
      ? styles.barDanger
      : phase === "paused" || !armed
        ? styles.barWarn
        : "";
  const maxRounds = goal.max_rounds ?? 0;
  const pct = maxRounds > 0
    ? Math.min(100, Math.round((goal.rounds / Math.max(1, maxRounds)) * 100))
    : 0;
  const waiting = Boolean(goal.waiting_kind && goal.wait_until);
  const actions = phaseActions(phase, armed, waiting);
  const stop = stopReasonCopy(goal.stop_reason || "");
  const roundLabel = maxRounds > 0
    ? t("chat.goal.round", { rounds: goal.rounds, maxRounds })
    : t("chat.goal.roundUnlimited", { rounds: goal.rounds });

  if (phase === "complete") {
    return (
      <div className={styles.wrapup}>
        <span className={styles.wrapupChip}>
          {phaseChip(phase, armed, goal.stop_reason || "")}
        </span>
        <span className={styles.wrapupText}>
          {t("chat.goal.terminalComplete")}: {goal.objective}
        </span>
        <span className={styles.wrapupText}>{stop.hint}</span>
        <button
          type="button"
          className={styles.footBtn}
          onClick={() => run("/goal ")}
        >
          {t("chat.goal.newGoal")}
        </button>
      </div>
    );
  }

  return (
    <div className={cx(styles.bar, barTone)}>
      <div className={styles.barTop}>
        <span className={styles.icon}>G</span>
        <div className={styles.main}>
          <div className={styles.line}>
            <span className={styles.chip}>
              {phaseChip(phase, armed, goal.stop_reason || "")}
            </span>
            <span className={styles.round}>{roundLabel}</span>
          </div>
          {editing ? (
            <div className={styles.editRow}>
              <textarea
                className={styles.editInput}
                value={draft}
                rows={3}
                autoFocus
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") setEditing(false);
                }}
              />
              <button type="button" className={styles.gbtn} onClick={saveObjective}>
                {t("chat.goal.save")}
              </button>
              <button
                type="button"
                className={styles.gbtn}
                onClick={() => setEditing(false)}
              >
                {t("chat.goal.cancel")}
              </button>
            </div>
          ) : (
            <div className={styles.objective} title={goal.objective}>
              {goal.objective}
            </div>
          )}
        </div>
        <div className={styles.acts}>
          {actions.map((action) => (
            <button
              key={`${action.label}-${action.command}`}
              type="button"
              className={styles.gbtn}
              onClick={() => {
                if (action.label === "改目标" || action.label === "新建目标") {
                  setDraft(goal.objective);
                  setEditing(true);
                  return;
                }
                run(action.command);
              }}
            >
              {action.label}
            </button>
          ))}
        </div>
      </div>
      {maxRounds > 0 ? (
        <div className={styles.prog}>
          <i className={styles.progFill} style={{ width: `${pct}%` }} />
        </div>
      ) : null}
      <div className={styles.foot}>
        <span>
          {goal.stop_reason === "judge_unavailable" ||
          goal.stop_reason === "preempted_by_user"
            ? `${stop.title} ${stop.hint}`
            : !armed
              ? t("chat.goal.disarmedHint")
              : waiting
                ? t("chat.goal.waitingHint")
                : phase === "blocked"
                  ? t("chat.goal.blockedHint")
                  : phase === "paused"
                    ? t("chat.goal.pausedHint")
                    : t("chat.goal.activeHint")}
        </span>
        <button
          type="button"
          className={styles.footBtn}
          onClick={() => dispatchGoalShowDetails()}
        >
          {t("chat.goal.floatOpen")}
        </button>
      </div>
      {terminal && phase === "paused" ? (
        <div className={styles.wrapup}>
          {t("chat.goal.terminalBlocked")}: {terminal.body || stop.hint}
        </div>
      ) : null}
      {feedback ? <div className={styles.feedback}>{feedback}</div> : null}
    </div>
  );
}
