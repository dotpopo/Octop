export interface ShareCandidate {
  seq: number;
  message_id: string;
  role: string;
  preview: string;
  timestamp: number;
  has_process: boolean;
}

/**
 * Only real dialogue belongs in the selection list: user questions and
 * assistant replies that actually contain text. Tool results and assistant
 * rows that only carry thinking / tool_use have an empty preview and are the
 * execution process, never selectable lines.
 */
export function isVisibleShareCandidate(candidate: ShareCandidate): boolean {
  if (candidate.role === "tool") return false;
  return candidate.preview.trim().length > 0;
}

export type ShareSelection =
  | { mode: "idle" }
  | {
      mode: "selecting";
      threadId: string;
      anchorSeq: number;
      anchorMessageId: string;
      prefixSeqs: number[];
      checkedSeqs: Set<number>;
      candidates: ShareCandidate[];
      totalPrefix: number;
      truncated: boolean;
    }
  | {
      mode: "configuring";
      threadId: string;
      anchorSeq: number;
      checkedSeqs: number[];
      candidates: ShareCandidate[];
    }
  | { mode: "created"; shareId: string; url: string; isPublic: boolean };

export interface OpenAnchor {
  threadId: string;
  anchorSeq: number;
  anchorMessageId: string;
  candidates: ShareCandidate[];
  totalPrefix: number;
  truncated: boolean;
}

export type ShareAction =
  | { type: "OPEN"; anchor: OpenAnchor }
  | { type: "TOGGLE"; seq: number }
  | { type: "SELECT_ALL" }
  | { type: "CLEAR" }
  | { type: "CONFIRM_SELECTION" }
  | {
      type: "CREATED";
      payload: { shareId: string; url: string; isPublic: boolean };
    }
  | { type: "RESET" };

export const initialShareSelection: ShareSelection = { mode: "idle" };

export function shareReducer(
  state: ShareSelection,
  action: ShareAction,
): ShareSelection {
  switch (action.type) {
    case "OPEN": {
      const { threadId, anchorSeq, anchorMessageId, candidates, totalPrefix, truncated } =
        action.anchor;
      const prefixSeqs = candidates
        .map((candidate) => candidate.seq)
        .sort((a, b) => a - b);
      return {
        mode: "selecting",
        threadId,
        anchorSeq,
        anchorMessageId,
        prefixSeqs,
        checkedSeqs: new Set(prefixSeqs),
        candidates,
        totalPrefix,
        truncated,
      };
    }
    case "TOGGLE": {
      if (state.mode !== "selecting") return state;
      // Every process row between this dialogue line and the next one is
      // hidden from the list but belongs to this line. Toggle them together
      // so deselecting a reply never leaves orphaned tool output or thinking
      // in the snapshot.
      const index = state.candidates.findIndex(
        (candidate) => candidate.seq === action.seq,
      );
      const groupSeqs = [action.seq];
      if (index >= 0) {
        for (let i = index + 1; i < state.candidates.length; i += 1) {
          if (isVisibleShareCandidate(state.candidates[i])) break;
          groupSeqs.push(state.candidates[i].seq);
        }
      }
      const next = new Set(state.checkedSeqs);
      const removing = next.has(action.seq);
      for (const seq of groupSeqs) {
        if (removing) next.delete(seq);
        else if (state.prefixSeqs.includes(seq)) next.add(seq);
      }
      return { ...state, checkedSeqs: next };
    }
    case "SELECT_ALL": {
      if (state.mode !== "selecting") return state;
      return { ...state, checkedSeqs: new Set(state.prefixSeqs) };
    }
    case "CLEAR": {
      if (state.mode !== "selecting") return state;
      return { ...state, checkedSeqs: new Set<number>() };
    }
    case "CONFIRM_SELECTION": {
      if (state.mode !== "selecting") return state;
      const checkedSeqs = state.prefixSeqs.filter((seq) =>
        state.checkedSeqs.has(seq),
      );
      return {
        mode: "configuring",
        threadId: state.threadId,
        anchorSeq: state.anchorSeq,
        checkedSeqs,
        candidates: state.candidates,
      };
    }
    case "CREATED":
      return { mode: "created", ...action.payload };
    case "RESET":
      return { mode: "idle" };
    default:
      return state;
  }
}
