/**
 * Deleting a conversation, without the UI.
 *
 * The dialog lives in ``deleteConversation.tsx`` and pulls in antd, which
 * costs twelve seconds to import in the test environment. The chat hook
 * only needs to run the delete, so the two are split: this file has the
 * logic and no component library, and the ``.tsx`` one has the dialog.
 */

import type { TFunction } from "i18next";
import {
  octopThreadsApi,
  type ThreadDeleteResult,
} from "../../../api/modules/octopThreads";
import { apiErrorMessage, parseApiError } from "../../../utils/apiError";

export const MOBILE_BREAKPOINT = 768;

/**
 * ``true`` when the thread was deleted.
 * ``null`` when DELETE returned 409 ``THREAD_TURN_ACTIVE`` — the thread stays,
 * and the confirmation dialog must stay open.
 * ``false`` for any other failure.
 */
export type DeleteConversationResult = boolean | null;

export function deleteResultText(
  t: TFunction,
  compact: boolean,
  result: ThreadDeleteResult | undefined,
): string {
  if (compact && result?.compacted) return t("chat.deleteSessionCompacted");
  if (compact) return t("chat.deleteSessionCompactLater");
  return t("chat.deleteSessionLater");
}

export async function deleteConversation(
  agentId: string,
  threadId: string,
  compact: boolean,
  t: TFunction,
): Promise<DeleteConversationResult> {
  // The message API pulls in antd, which costs seconds to import. Only a
  // delete needs it, so it is loaded here rather than at module scope —
  // otherwise every module that imports this one pays for antd.
  const { message: antMessage } = await import("../../../utils/antdMessage");
  const closeLoading = compact
    ? antMessage.loading(t("chat.deleteSessionCompacting"), 0)
    : undefined;
  try {
    const result = await octopThreadsApi.delete(agentId, threadId, compact);
    if (typeof closeLoading === "function") closeLoading();
    antMessage.success(deleteResultText(t, compact, result));
    return true;
  } catch (error) {
    if (typeof closeLoading === "function") closeLoading();
    if (parseApiError(error)?.code === "THREAD_TURN_ACTIVE") {
      antMessage.error(t("apiErrors.THREAD_TURN_ACTIVE"));
      return null;
    }
    antMessage.error(apiErrorMessage(error, t("sessions.deleteFailed"), t));
    return false;
  }
}
