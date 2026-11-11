import { useEffect, useState } from "react";
import {
  octopThreadsApi,
  type GoalState,
} from "../../../api/modules/octopThreads";

interface GoalBarProps {
  agentId: string | null;
  threadId: string | null;
}

interface GoalUpdatedDetail {
  threadId?: string | null;
  goal?: GoalState | null;
}

const PHASE_STYLE: Record<GoalState["phase"], { label: string; color: string; bg: string }> = {
  active: { label: "ACTIVE", color: "#1d6b4f", bg: "#e3f1ea" },
  paused: { label: "PAUSED", color: "#8a6a1e", bg: "#f6efd9" },
  blocked: { label: "BLOCKED", color: "#9a3b2a", bg: "#f7e5e0" },
  complete: { label: "COMPLETE", color: "#4a5568", bg: "#e9edf2" },
};

const EVENT_NAME = "octop:goal-updated";

/** Thin goal status strip above the composer. Click to expand verifier notes. */
export default function GoalBar({ agentId, threadId }: GoalBarProps) {
  const [goal, setGoal] = useState<GoalState | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!agentId || !threadId) {
      setGoal(null);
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
    };
    window.addEventListener(EVENT_NAME, onUpdated);
    return () => window.removeEventListener(EVENT_NAME, onUpdated);
  }, [threadId]);

  if (!goal) return null;
  const phase = PHASE_STYLE[goal.phase] ?? PHASE_STYLE.active;

  return (
    <div
      style={{
        borderTop: "1px solid rgba(128,128,128,0.16)",
        borderBottom: "1px solid rgba(128,128,128,0.16)",
        borderLeft: `3px solid ${phase.color}`,
        background: "rgba(128,128,128,0.035)",
        padding: "7px 14px",
        fontSize: 12,
        lineHeight: 1.5,
      }}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={() => setExpanded((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") setExpanded((v) => !v);
        }}
        style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer" }}
      >
        <span
          style={{
            fontFamily: "ui-monospace, Consolas, monospace",
            fontSize: 10,
            letterSpacing: "0.08em",
            color: phase.color,
            background: phase.bg,
            padding: "1px 6px",
            borderRadius: 2,
            flexShrink: 0,
          }}
        >
          {phase.label}
        </span>
        <span
          title={goal.objective}
          style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
        >
          {goal.objective}
        </span>
        <span style={{ fontFamily: "ui-monospace, Consolas, monospace", color: "#888", flexShrink: 0 }}>
          {goal.rounds}/{goal.max_rounds}
        </span>
        <span style={{ color: "#aaa", flexShrink: 0 }}>{expanded ? "▴" : "▾"}</span>
      </div>

      {expanded && (
        <div style={{ marginTop: 8, paddingLeft: 2, color: "#777", display: "grid", gap: 4 }}>
          {goal.objective && <div style={{ whiteSpace: "pre-wrap" }}>目标：{goal.objective}</div>}
          {goal.remaining && <div>仍缺少：{goal.remaining}</div>}
          {goal.last_reason && <div>判定说明：{goal.last_reason}</div>}
          <div style={{ fontFamily: "ui-monospace, Consolas, monospace", fontSize: 11 }}>
            /goal status · /goal pause · /goal resume · /goal clear · /goal max &lt;n&gt;
          </div>
        </div>
      )}
    </div>
  );
}
