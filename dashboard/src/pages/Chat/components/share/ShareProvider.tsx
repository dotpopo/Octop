import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import {
  initialShareSelection,
  shareReducer,
  type ShareAction,
  type ShareSelection,
} from "./selection";
import { getCandidates } from "./api";

export interface ShareContextValue {
  state: ShareSelection;
  openShare: (seq: number, messageId: string) => Promise<void>;
  dispatch: Dispatch<ShareAction>;
}

export interface ShareController {
  openShare: (seq: number, messageId: string) => Promise<void>;
}

const ShareContext = createContext<ShareContextValue | null>(null);

export function useShare(): ShareContextValue {
  const ctx = useContext(ShareContext);
  if (!ctx) throw new Error("useShare must be used within ShareProvider");
  return ctx;
}

interface ShareProviderProps {
  threadId: string | null;
  controllerRef?: { current: ShareController | null };
  children: ReactNode;
}

export function ShareProvider({
  threadId,
  controllerRef,
  children,
}: ShareProviderProps) {
  const [state, dispatch] = useReducer(shareReducer, initialShareSelection);

  const openShare = useCallback(
    async (seq: number, messageId: string) => {
      if (!threadId) return;
      const res = await getCandidates(threadId, messageId, seq);
      dispatch({
        type: "OPEN",
        anchor: {
          threadId,
          anchorSeq: Number.isFinite(res.anchor_seq) ? res.anchor_seq : seq,
          anchorMessageId: messageId,
          candidates: res.candidates,
          totalPrefix: res.total_prefix ?? res.candidates.length,
          truncated: res.truncated ?? false,
        },
      });
    },
    [threadId],
  );

  useEffect(() => {
    if (!controllerRef) return;
    controllerRef.current = { openShare };
    return () => {
      controllerRef.current = null;
    };
  }, [controllerRef, openShare]);

  const value = useMemo<ShareContextValue>(
    () => ({ state, openShare, dispatch }),
    [state, openShare],
  );

  return <ShareContext.Provider value={value}>{children}</ShareContext.Provider>;
}
