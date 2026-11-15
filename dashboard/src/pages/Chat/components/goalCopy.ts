/** Copy and state mapping for the goal command rail and status bar. */

/** Backend tags command replies with one invisible separator plus "GR:". */
export const GOAL_RECEIPT_PREFIX = "\u2063GR:";

export type ReceiptTone = "info" | "warn" | "danger" | "ok";

export interface GoalAction {
  label: string;
  /** Prefilled into the composer when the button is clicked. */
  command: string;
  /** Open the progress window instead of sending a command. */
  openPanel?: boolean;
}

export interface ReceiptStyle {
  kind: string;
  tone: ReceiptTone;
  title: string;
  actions: GoalAction[];
}

/**
 * Strip every invisible marker, or return null for an ordinary message.
 * A single turn can emit several receipt lines that the transport merges
 * into one message, so slicing at the first marker would leak the next one.
 */
/** Internal goal driver prompts must never appear as user chat messages. */
export function isGoalInternalPrompt(text: string): boolean {
  const value = (text || "").trimStart();
  return (
    value.startsWith("A session goal has just been set. Work on it now.") ||
    value.startsWith("Continue the standing goal.")
  );
}

export function parseGoalReceiptText(text: string): string | null {
  if (!text || !text.includes(GOAL_RECEIPT_PREFIX)) return null;
  return text
    .split(GOAL_RECEIPT_PREFIX)
    .map((part) => part.trim())
    .filter(Boolean)
    .join("\n")
    .trim();
}

/** Infer a receipt kind from the backend reply text, in both UI languages. */
export function inferReceipt(text: string): ReceiptStyle {
  const value = text || "";
  const has = (...words: string[]) => words.some((word) => value.includes(word));

  if (has("当前还有一轮", "A turn is still running")) {
    return {
      kind: "busy",
      tone: "warn",
      title: "这一轮还在执行",
      actions: [
        { label: "替换目标", command: "/goal " },
        { label: "暂停目标", command: "/goal pause" },
        { label: "等待这一轮", command: "/goal wait 60" },
      ],
    };
  }
  if (has("目标已设置", "Goal set:")) {
    return {
      kind: "created",
      tone: "ok",
      title: "目标已设置，第 1 轮开始",
      actions: [
        { label: "暂停", command: "/goal pause" },
        { label: "查看状态", command: "/goal status" },
      ],
    };
  }
  if (has("目标已替换为", "Goal replaced:")) {
    return {
      kind: "replaced",
      tone: "ok",
      title: "目标已替换",
      actions: [
        { label: "查看状态", command: "/goal status" },
        { label: "暂停", command: "/goal pause" },
      ],
    };
  }
  if (has("目标已暂停", "Goal paused")) {
    return {
      kind: "paused",
      tone: "warn",
      title: "目标已暂停",
      actions: [
        { label: "继续", command: "/goal resume" },
        { label: "清除", command: "/goal clear" },
      ],
    };
  }
  if (has("目标已恢复", "Goal resumed")) {
    return {
      kind: "resumed",
      tone: "ok",
      title: "目标已恢复",
      actions: [{ label: "暂停", command: "/goal pause" }],
    };
  }
  if (has("目标已清空", "Goal cleared")) {
    return {
      kind: "cleared",
      tone: "info",
      title: "目标已清空",
      actions: [{ label: "新建目标", command: "/goal " }],
    };
  }
  if (has("用法", "Usage:")) {
    return {
      kind: "usage",
      tone: "info",
      title: "命令用法",
      actions: [{ label: "查看状态", command: "/goal status" }],
    };
  }
  return {
    kind: "info",
    tone: "info",
    title: "目标命令回执",
    actions: [{ label: "查看状态", command: "/goal status" }],
  };
}

/** Raw stop_reason codes are never shown to the user. */
export function stopReasonCopy(reason: string): { title: string; hint: string } {
  switch (reason) {
    case "budget_exhausted":
      return {
        title: "轮次预算用尽",
        hint: "这不是完成。验证门禁仍未通过，可以追加轮次、调整门禁或换一个目标。",
      };
    case "wall_clock_exceeded":
      return { title: "墙钟预算用尽", hint: "目标暂停在预算边界，可以放宽墙钟后继续。" };
    case "token_budget_exhausted":
      return { title: "token 预算用尽", hint: "已停止自动续跑，避免继续消耗额度。" };
    case "no_progress":
      return {
        title: "连续多轮没有任何输出",
        hint: "连续几轮既没有回复文本也没有工具产出，已停止自动续跑。这不是判定目标失败，检查模型接口后可继续。",
      };
    case "gate_failed":
    case "gate_retry_limit":
      return { title: "验证门禁未通过", hint: "查看门禁输出，修好命令或修复它检查的问题。" };
    case "judge_unavailable":
      return {
        title: "判定器故障，目标已阻塞",
        hint: "独立判定连续不可用，已停止自动续跑。这不是你暂停的，也不是任务完成。检查模型接口或验证工作区后可以继续。",
      };
    case "no_out_of_band_evidence":
      return { title: "缺少可验证证据", hint: "需要一条通过的门禁命令或结构化工具结果。" };
    case "paused_by_user":
      return { title: "你暂停了续跑", hint: "已完成的工作保留，继续后从下一轮接着跑。" };
    case "preempted_by_user":
      return { title: "已让位给新消息", hint: "插入的用户消息优先处理，目标暂停，可随时继续。" };
    case "waiting_for_background_work":
      return { title: "正在等待后台工作", hint: "等待不消耗轮次，到时自动恢复判定。" };
    case "manual_complete":
      return { title: "已由你确认完成", hint: "自动续跑已停止。" };
    case "evidence_fallback":
      return {
        title: "按可观察证据判定完成",
        hint: "判定模型返回空响应，本轮工具结果与回复已显示目标产物，因此停止续跑。",
      };
    case "safety_limit":
      return {
        title: "已达到安全上限",
        hint: "轮次或 token 超过硬上限，已自动停止，避免无限续跑。请清除目标或重新设置。",
      };
    case "verifier_blocked":
      return { title: "判定认为目标无法达成", hint: "查看判定说明，调整目标或补充约束后重试。" };
    case "contract_met":
      return { title: "契约达成", hint: "验证门禁通过且独立判定确认完成。" };
    case "text_evidence_complete":
      return { title: "目标已完成", hint: "纯对话目标，独立判定依据本轮回复确认完成。" };
    case "cleared":
      return { title: "目标已清除", hint: "状态已重置，可以直接设置新目标。" };
    default:
      return { title: "目标已停止", hint: reason || "可查看状态后继续或新建目标。" };
  }
}

/** Phase-aware primary actions for the status bar. */
export function phaseActions(
  phase: string,
  armed: boolean,
  waiting = false,
): GoalAction[] {
  if (waiting) {
    return [
      { label: "立即继续", command: "/goal wait off" },
      { label: "改目标", command: "/goal " },
      { label: "清除", command: "/goal clear" },
    ];
  }
  if (phase === "complete") return [{ label: "新建目标", command: "/goal " }];
  if (!armed && phase === "active") {
    return [
      { label: "继续", command: "/goal resume" },
      { label: "改目标", command: "/goal " },
      { label: "清除", command: "/goal clear" },
    ];
  }
  if (phase === "paused") {
    return [
      { label: "继续", command: "/goal resume" },
      { label: "改目标", command: "/goal " },
      { label: "清除", command: "/goal clear" },
    ];
  }
  if (phase === "blocked") {
    return [
      { label: "继续", command: "/goal resume" },
      { label: "改目标", command: "/goal " },
      { label: "清除", command: "/goal clear" },
    ];
  }
  return [
    { label: "改目标", command: "/goal " },
    { label: "暂停", command: "/goal pause" },
    { label: "清除", command: "/goal clear" },
  ];
}

/** The durable phase alone is not enough: a system fault must not read as a
 * user pause, and a conversational completion must read as completion. */
export function phaseChip(phase: string, armed: boolean, stopReason = ""): string {
  if (phase === "complete") return "已完成";
  if (phase === "blocked") {
    if (stopReason === "judge_unavailable") return "判定故障";
    if (stopReason === "gate_retry_limit" || stopReason === "gate_failed") return "门禁未过";
    if (stopReason === "no_progress") return "无产出";
    if (stopReason === "safety_limit") return "已达上限";
    return "已阻塞";
  }
  if (phase === "paused") {
    if (stopReason === "preempted_by_user") return "已让位";
    return "已暂停";
  }
  // Durable phase is still active, but the process-local activation was lost
  // on restart. No round will start until the user resumes.
  if (!armed) return "待继续（未恢复）";
  return "进行中";
}

/** Compact chips shown under the composer while `/goal` is being typed. */
export const GOAL_QUICK_ACTIONS: GoalAction[] = [
  // Status is shown in the progress window; no need to send a chat command.
  { label: "进度", command: "", openPanel: true },
  { label: "暂停", command: "/goal pause" },
  { label: "继续", command: "/goal resume" },
  { label: "等待", command: "/goal wait 60" },
  { label: "清除", command: "/goal clear" },
];

export interface GoalSubcommand {
  name: string;
  hint: string;
  /** Budget verbs read state a running round is about to write, so they wait. */
  needsIdle: boolean;
}

/** State, phase and common operations all have buttons in the progress
 * window. Only budget and gate settings still need a typed command. */
export const GOAL_SUBCOMMANDS: GoalSubcommand[] = [
  { name: "/goal max <n>", hint: "设置轮次预算", needsIdle: true },
  { name: "/goal gate <命令>", hint: "设置验证门禁", needsIdle: true },
  { name: "/goal wall <秒>", hint: "设置墙钟预算", needsIdle: true },
  { name: "/goal tokens <n>", hint: "设置 token 预算", needsIdle: true },
];

/** Open the goal progress panel docked above the composer. */
export function dispatchGoalShowDetails(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent("octop:goal-show-details"));
}

/** Ask the host page to prefill a goal command into the composer. */
export function dispatchGoalCommand(command: string): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent("octop:goal-command", { detail: { command } }),
  );
}
