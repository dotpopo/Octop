import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ChevronUp } from "lucide-react";
import {
  octopThreadsApi,
  type GoalState,
} from "../../../api/modules/octopThreads";
import styles from "./goal.module.less";
import {
  GOAL_SUBCOMMANDS,
  dispatchGoalCommand,
  phaseActions,
  phaseChip,
  stopReasonCopy,
} from "./goalCopy";

interface RoundRow {
  round: number;
  body: string;
}

interface ReceiptDetail {
  threadId?: string | null;
  kind?: string | null;
  body?: string | null;
  round?: number | null;
}

type PanelMode = "collapsed" | "mini" | "panel";

/**
 * ZCode-style status panel: collapsed pill, compact mini view, or full panel.
 * It lives in the top-right corner and is never part of the transcript.
 */
export default function GoalFloatingPanel({
  agentId,
  threadId,
}: {
  agentId: string | null;
  threadId: string | null;
}) {
  const { t } = useTranslation();
  const [goal, setGoal] = useState<GoalState | null>(null);
  const [rounds, setRounds] = useState<RoundRow[]>([]);
  const [receipts, setReceipts] = useState<string[]>([]);
  const [mode, setMode] = useState<PanelMode>("collapsed");
  const [unread, setUnread] = useState(false);
  // DSH hides the bar on complete/clear. A dismissed panel stays gone until a
  // new goal or a new receipt for THIS thread arrives.
  const [dismissed, setDismissed] = useState(false);
  const goalIdRef = useRef("");
  const dismissTimer = useRef(0);
  const completionSeenRef = useRef("");
  const recheckRef = useRef(0);
  const [configDraft, setConfigDraft] = useState({
    max: "", tokens: "", wall: "",
  });

  // Live plan rewritten every round by write_todos or the verifier.
  const planRows = useMemo(() => {
    try {
      const parsed = JSON.parse(goal?.plan || "[]");
      return Array.isArray(parsed)
        ? parsed.filter((row) => row && typeof row === "object")
        : [];
    } catch {
      return [];
    }
  }, [goal?.plan]);

  // Hooks must run before any conditional return below.
  useEffect(() => {
    if (!goal) return;
    setConfigDraft({
      max: String(goal.max_rounds ?? 0),
      tokens: String(goal.max_tokens ?? 0),
      wall: String(goal.max_seconds ?? 0),
    });
  }, [goal?.max_rounds, goal?.max_tokens, goal?.max_seconds]);
  const steps = useMemo(() => {
    if (!goal?.contract) return [];
    try {
      const raw = JSON.parse(goal.contract) as { steps?: unknown };
      const value = typeof raw?.steps === "string" ? raw.steps : "";
      return value
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    } catch {
      return [];
    }
  }, [goal?.contract]);

  /**
   * Durable state is the source of truth. hub pushes are not always delivered
   * to this socket, so re-read on turn boundaries instead of polling.
   */
  const loadGoal = useCallback(
    (hydrate: boolean) => {
      if (!agentId || !threadId) return;
      octopThreadsApi
        .history(agentId, threadId, { limit: 1 })
        .then((detail) => {
          const loaded = detail.goal ?? null;
          setGoal(loaded);
          if (!loaded) {
            window.clearTimeout(dismissTimer.current);
            setDismissed(true);
            setRounds([]);
            setReceipts([]);
            setUnread(false);
            goalIdRef.current = "";
            completionSeenRef.current = "";
            return;
          }
          const id = `${threadId}:${loaded.goal_id || loaded.objective || ""}`;
          if (id !== goalIdRef.current) {
            goalIdRef.current = id;
            setRounds([]);
            setReceipts([]);
          }
          if (loaded.phase === "complete") {
            if (hydrate) {
              // hermes: a terminal goal seen on mount is the same as no goal.
              setDismissed(true);
            } else if (completionSeenRef.current !== id) {
              completionSeenRef.current = id;
              setDismissed(false);
              window.clearTimeout(dismissTimer.current);
              dismissTimer.current = window.setTimeout(
                () => setDismissed(true),
                8_000,
              );
            }
          } else {
            completionSeenRef.current = "";
            window.clearTimeout(dismissTimer.current);
            setDismissed(false);
            // A round can take longer than the fixed checkpoints. Keep
            // re-reading only while the goal is running, with a hard bound.
            if (!hydrate && loaded.phase === "active" && recheckRef.current < 8) {
              recheckRef.current += 1;
              window.setTimeout(() => loadGoal(false), 4_000);
            } else if (loaded.phase !== "active") {
              recheckRef.current = 0;
            }
          }
        })
        .catch(() => {});
    },
    [agentId, threadId],
  );

  useEffect(() => {
    // A goal belongs to exactly one thread. Any state left over from the
    // previous conversation must disappear before the new history arrives.
    setGoal(null);
    setRounds([]);
    setReceipts([]);
    setUnread(false);
    setMode("collapsed");
    setDismissed(false);
    goalIdRef.current = "";
    completionSeenRef.current = "";
    recheckRef.current = 0;
    window.clearTimeout(dismissTimer.current);
    if (agentId && threadId) loadGoal(true);
  }, [agentId, threadId, loadGoal]);

  useEffect(() => {
    const onSync = () => loadGoal(false);
    window.addEventListener("octop:goal-sync", onSync);
    return () => window.removeEventListener("octop:goal-sync", onSync);
  }, [loadGoal]);

  useEffect(() => {
    // Events are dispatched on window, so they are visible to every mounted
    // panel. Drop anything that is not explicitly addressed to THIS thread.
    // A missing thread id is ignored too, never treated as "current".
    const belongs = (id: string | null | undefined) =>
      Boolean(threadId) && Boolean(id) && id === threadId;
    const onUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{
        threadId?: string | null;
        goal?: GoalState | null;
      }>).detail;
      if (!detail || !belongs(detail.threadId)) return;
      const next = detail.goal ?? null;
      const id = `${threadId}:${next?.goal_id || next?.objective || ""}`;
      if (id !== goalIdRef.current) {
        goalIdRef.current = id;
        setRounds([]);
        setReceipts([]);
        window.clearTimeout(dismissTimer.current);
        if (!next) {
          // /goal clear or backend reset: gone immediately, no lingering chip.
          setDismissed(true);
        } else {
          setDismissed(false);
          if (next.phase === "complete") {
            // hermes DONE_LINGER_MS: show the result for 8s, then disappear.
            dismissTimer.current = window.setTimeout(
              () => setDismissed(true),
              8_000,
            );
          }
        }
      }
      setGoal(next);
    };
    const onReceipt = (event: Event) => {
      const d = (event as CustomEvent<ReceiptDetail>).detail;
      if (!d || !belongs(d.threadId)) return;
      const body = String(d.body || "").trim();
      if (!body) return;
      if (d.kind === "round") {
        const n = Number(d.round || 0);
        setRounds((prev) =>
          prev.some((row) => row.round === n)
            ? prev
            : [...prev, { round: n, body }].slice(-24),
        );
      } else {
        setReceipts((prev) => [...prev, body].slice(-6));
      }
      if (mode === "collapsed") setUnread(true);
    };
    const onShow = () => {
      setDismissed(false);
      setMode("panel");
      setUnread(false);
    };
    const onOpen = () => {
      setDismissed(false);
      setMode("mini");
      setUnread(false);
    };
    window.addEventListener("octop:goal-updated", onUpdated);
    window.addEventListener("octop:goal-receipt", onReceipt);
    window.addEventListener("octop:goal-show-details", onShow);
    window.addEventListener("octop:goal-open", onOpen);
    return () => {
      window.removeEventListener("octop:goal-updated", onUpdated);
      window.removeEventListener("octop:goal-receipt", onReceipt);
      window.removeEventListener("octop:goal-show-details", onShow);
      window.removeEventListener("octop:goal-open", onOpen);
    };
  }, [mode]);

  useEffect(() => () => window.clearTimeout(dismissTimer.current), []);

  const open = useCallback(() => {
    setMode("mini");
    setUnread(false);
  }, []);

  const clearGoal = useCallback(() => {
    window.clearTimeout(dismissTimer.current);
    setDismissed(true);
    dispatchGoalCommand("/goal clear");
  }, []);

  if (dismissed) return null;
  if (!goal && rounds.length === 0 && receipts.length === 0) return null;

  const phase = goal?.phase || "active";
  const armed = goal?.armed !== false;
  const stop = stopReasonCopy(goal?.stop_reason || "");
  const maxRounds = goal?.max_rounds ?? 0;
  const currentStep = Math.max(0, goal?.current_step ?? 0);
  // Live plan is authoritative. Only fall back to a user-written numbered
  // objective when no round has produced a plan yet.
  const displayRows: Array<{ text: string; state: string; round: number }> =
    planRows.length > 0
      ? planRows.map((row) => ({
          text: String(row.text || ""),
          state:
            row.status === "completed" ? "done"
              : row.status === "in_progress" ? "active" : "todo",
          round: Number(row.round || 0),
        }))
      : steps.map((text, index) => ({
          text,
          state:
            phase === "complete" || index + 1 < currentStep ? "done"
              : index + 1 === currentStep ? "active" : "todo",
          round: 0,
        }));
  const doneCount = displayRows.filter((row) => row.state === "done").length;
  const pct = displayRows.length > 0
    ? phase === "complete"
      ? 100
      : Math.round((doneCount / displayRows.length) * 100)
    : goal && maxRounds > 0
      ? Math.min(100, Math.round((goal.rounds / Math.max(1, maxRounds)) * 100))
      : 0;
  const roundLabel = maxRounds > 0
    ? t("chat.goal.round", { rounds: goal?.rounds ?? rounds.length, maxRounds })
    : t("chat.goal.roundUnlimited", { rounds: goal?.rounds ?? rounds.length });
  const stepLabel = displayRows.length > 0
    ? t("chat.goal.planProgress", {
        done: doneCount,
        total: displayRows.length,
      })
    : roundLabel;
  const actions = phaseActions(phase, armed, Boolean(goal?.waiting_kind));
  // Legacy goals created before the default cap existed can be far past it.
  // They are disarmed and no longer running, but must not read as "in progress".
  const safetyExceeded = Boolean(
    goal
    && goal.phase !== "complete"
    && ((goal.rounds ?? 0) >= 100 || (goal.tokens_used ?? 0) >= 2_000_000),
  );
  const chip = safetyExceeded
    ? t("chat.goal.safetyChip")
    : phaseChip(phase, armed, goal?.stop_reason || "");
  const lastReason = (goal?.last_reason || "").includes("judge output unparsable")
    ? t("chat.goal.judgeParseNote")
    : goal?.last_reason || "";

  const header = (
    <div className={styles.floatHead}>
      <span className={styles.floatTitle}>{t("chat.goal.floatTitle")}</span>
      <span className={styles.floatChip}>{chip}</span>
      {mode === "panel" ? (
        <button
          type="button"
          className={styles.floatModeBtn}
          onClick={() => setMode("mini")}
          title={t("chat.goal.floatCollapse")}
          aria-expanded="true"
        >
          <ChevronUp size={14} aria-hidden />
        </button>
      ) : (
        <button
          type="button"
          className={styles.floatModeBtn}
          onClick={() => setMode("panel")}
          title={t("chat.goal.floatExpand")}
          aria-expanded="false"
        >
          <ChevronDown size={14} aria-hidden />
        </button>
      )}
      <button
        type="button"
        className={styles.floatClose}
        onClick={() => setDismissed(true)}
        title={t("chat.goal.floatDismiss")}
      >
        ×
      </button>
    </div>
  );

  return (
    <div className={styles.floatRoot}>
      {mode === "collapsed" ? (
        <button type="button" className={styles.floatTrigger} onClick={open}>
          <span className={styles.floatDot} />
          {t("chat.goal.floatOpen")}
          {unread ? <span className={styles.floatUnread} /> : null}
        </button>
      ) : (
        <div
          className={`${styles.floatPanel} ${mode === "mini" ? styles.floatMini : ""}`}
          role="dialog"
          aria-label={t("chat.goal.floatTitle")}
        >
          {header}
          <div className={styles.floatObjective} title={goal?.objective}>
            {goal?.objective || t("chat.goal.floatNoGoal")}
          </div>
          {maxRounds > 0 || displayRows.length > 0 ? (
            <div className={styles.floatMeter}>
              <i style={{ width: `${pct}%` }} />
            </div>
          ) : null}
          <div className={styles.floatMeta}>
            {safetyExceeded
              ? `${stepLabel} · ${t("chat.goal.safetyChip")}`
              : stepLabel}
            {goal?.stop_reason ? ` · ${stop.title}` : ""}
          </div>
          {safetyExceeded ? (
            <div className={styles.floatSafety}>
              {t("chat.goal.floatSafety", {
                rounds: goal?.rounds ?? 0,
                tokens: (goal?.tokens_used ?? 0).toLocaleString(),
              })}
            </div>
          ) : null}

          {mode === "panel" ? (
            <>
              {displayRows.length > 0 ? (
                <div className={styles.floatSection}>
                  <p className={styles.sectionTitle}>
                    {t("chat.goal.floatSteps")}
                    {goal?.plan_round ? (
                      <span className={styles.floatPlanRound}>
                        {t("chat.goal.floatPlanRound", { round: goal.plan_round })}
                      </span>
                    ) : null}
                  </p>
                  {goal?.next_action ? (
                    <p className={styles.floatNext}>
                      {t("chat.goal.floatNextAction")}: {goal.next_action}
                    </p>
                  ) : null}
                  {displayRows.map((row, index) => (
                    <div
                      className={styles.floatStep}
                      data-state={row.state}
                      key={`${index}-${row.text.slice(0, 12)}`}
                    >
                      <span className={styles.floatStepNum}>
                        {row.state === "done" ? "✓" : index + 1}
                      </span>
                      <span className={styles.floatStepText} title={row.text}>
                        {row.text}
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
              {goal ? (
                <div className={styles.floatSection}>
                  <p className={styles.sectionTitle}>{t("chat.goal.sectionBudget")}</p>
                  <div className={styles.floatBudgets}>
                    <span>
                      <b>{goal.rounds}</b> {t("chat.goal.budgetRounds")}
                    </span>
                    <span>
                      <b>{(goal.tokens_used ?? 0).toLocaleString()}</b>{" "}
                      {t("chat.goal.budgetTokens", { max: goal.max_tokens ?? 0 })}
                    </span>
                    <span>
                      <b>{goal.elapsed_seconds ?? 0}</b> {t("chat.goal.budgetWall")}
                    </span>
                  </div>
                  {goal.remaining || goal.last_reason ? (
                    <p className={styles.floatWhy}>
                      {t("chat.goal.sectionNow")}: {goal.remaining || ""}{" "}
                      {lastReason}
                    </p>
                  ) : null}
                </div>
              ) : null}
              <div className={styles.floatSection}>
                <p className={styles.sectionTitle}>{t("chat.goal.floatRounds")}</p>
                {rounds.length === 0 ? (
                  <p className={styles.floatEmpty}>{t("chat.goal.floatNoRounds")}</p>
                ) : (
                  rounds.map((row) => (
                    <div className={styles.floatRound} key={row.round}>
                      <span className={styles.floatRoundNum}>{row.round}</span>
                      <span className={styles.floatRoundText} title={row.body}>
                        {row.body}
                      </span>
                    </div>
                  ))
                )}
              </div>
              {goal?.stop_reason ? (
                <div className={styles.floatWhy}>
                  {stop.title} {stop.hint}
                </div>
              ) : null}
              {receipts.length > 0 ? (
                <div className={styles.floatSection}>
                  <p className={styles.sectionTitle}>{t("chat.goal.floatReceipts")}</p>
                  {receipts.slice(-3).map((line, index) => (
                    <p
                      className={styles.floatReceipt}
                      key={`${index}-${line.slice(0, 12)}`}
                    >
                      {line}
                    </p>
                  ))}
                </div>
              ) : null}
              <div className={styles.floatSection}>
                <p className={styles.sectionTitle}>
                  {t("chat.goal.sectionSettings")}
                </p>
                <div className={styles.floatConfig}>
                  <label>
                    {t("chat.goal.cfgMax")}
                    <input
                      type="number"
                      min="1"
                      max="100"
                      value={configDraft.max}
                      onChange={(event) =>
                        setConfigDraft((prev) => ({ ...prev, max: event.target.value }))
                      }
                    />
                  </label>
                  <label>
                    {t("chat.goal.cfgTokens")}
                    <input
                      type="number"
                      min="0"
                      step="10000"
                      value={configDraft.tokens}
                      onChange={(event) =>
                        setConfigDraft((prev) => ({ ...prev, tokens: event.target.value }))
                      }
                    />
                  </label>
                  <label>
                    {t("chat.goal.cfgWall")}
                    <input
                      type="number"
                      min="1"
                      step="60"
                      value={configDraft.wall}
                      onChange={(event) =>
                        setConfigDraft((prev) => ({ ...prev, wall: event.target.value }))
                      }
                    />
                  </label>
                </div>
                <button
                  type="button"
                  className={styles.floatAction}
                  onClick={() =>
                    dispatchGoalCommand(
                      `/goal config max=${Number(configDraft.max) || 30} tokens=${Number(configDraft.tokens) || 0} wall=${Number(configDraft.wall) || 1800}`,
                    )
                  }
                >
                  {t("chat.goal.floatSaveConfig")}
                </button>
                <p className={styles.floatEmpty}>
                  {t("chat.goal.floatConfigHint")}
                </p>
              </div>
              <div className={styles.floatSection}>
                <p className={styles.sectionTitle}>
                  {t("chat.goal.sectionBudgetCommands")}
                </p>
                <p className={styles.floatEmpty}>
                  {t("chat.goal.floatCommandsHint")}
                </p>
                {GOAL_SUBCOMMANDS.map((item) => {
                  const blocked = item.needsIdle && phase === "active";
                  return (
                    <button
                      key={item.name}
                      type="button"
                      className={styles.floatCommand}
                      disabled={blocked}
                      title={blocked ? t("chat.goal.waitIdle") : item.hint}
                      onClick={() => dispatchGoalCommand(item.name)}
                    >
                      <span>{item.name}</span>
                      <span>{blocked ? t("chat.goal.waitIdle") : item.hint}</span>
                    </button>
                  );
                })}
              </div>
            </>
          ) : null}

          <div className={styles.floatActions}>
            {actions.map((action) => (
              <button
                key={`${action.label}-${action.command}`}
                type="button"
                className={styles.floatAction}
                onClick={() => dispatchGoalCommand(action.command)}
              >
                {action.label}
              </button>
            ))}
            {phase === "complete" ? (
              <button
                type="button"
                className={styles.floatAction}
                onClick={clearGoal}
              >
                {t("chat.goal.floatClear")}
              </button>
            ) : (
              <button
                type="button"
                className={styles.floatAction}
                onClick={() => dispatchGoalCommand("/goal done")}
              >
                {t("chat.goal.floatMarkDone")}
              </button>
            )}
            <button
              type="button"
              className={styles.floatAction}
              onClick={() => setDismissed(true)}
            >
              {t("chat.goal.floatDismiss")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
