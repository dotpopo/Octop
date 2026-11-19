import { Button } from "antd";
import type { TFunction } from "i18next";
import { modal } from "../../../utils/antdModal";
import {
  MOBILE_BREAKPOINT,
  type DeleteConversationResult,
} from "./deleteConversationCore";

export type { DeleteConversationResult } from "./deleteConversationCore";
export { deleteConversation } from "./deleteConversationCore";

/**
 * Confirm deleting a conversation.
 *
 * Delete-and-compact shrinks the database file now and pauses the expert.
 * Delete-only leaves that to idle maintenance.
 */
export function confirmDeleteConversation(
  t: TFunction,
  onConfirm: (
    compact: boolean,
  ) =>
    | DeleteConversationResult
    | void
    | Promise<DeleteConversationResult | void>,
): void {
  const mobile =
    typeof window !== "undefined" && window.innerWidth < MOBILE_BREAKPOINT;
  let inflight = false;
  const handle: { destroy?: () => void } = {};
  const choose = (compact: boolean) => {
    if (inflight) return;
    inflight = true;
    // Wait for DELETE. A 409 THREAD_TURN_ACTIVE (`null`) leaves this dialog
    // open; success and other failures close it after the request settles.
    void Promise.resolve()
      .then(() => onConfirm(compact))
      .then((result) => {
        if (result === null) {
          inflight = false;
          return;
        }
        handle.destroy?.();
      })
      .catch(() => {
        handle.destroy?.();
      });
  };
  const buttonStyle = mobile ? { width: "100%" } : undefined;
  const opened = modal.confirm({
    title: t("chat.deleteSessionTitle"),
    icon: null,
    width: mobile ? Math.min(400, Math.max(280, window.innerWidth - 32)) : 480,
    content: (
      <div>
        <p style={{ marginBottom: 8 }}>{t("chat.deleteSessionBody")}</p>
        <p style={{ marginBottom: 8 }}>
          {t("chat.deleteSessionAndCompactHint")}
        </p>
        <p style={{ margin: 0 }}>{t("chat.deleteSessionOnlyHint")}</p>
      </div>
    ),
    footer: (
      <div
        style={{
          display: "flex",
          flexDirection: mobile ? "column-reverse" : "row",
          justifyContent: "flex-end",
          gap: 8,
          marginTop: 16,
        }}
      >
        <Button style={buttonStyle} onClick={() => handle.destroy?.()}>
          {t("common.cancel")}
        </Button>
        <Button style={buttonStyle} onClick={() => choose(false)}>
          {t("chat.deleteSessionOnly")}
        </Button>
        <Button
          danger
          type="primary"
          style={buttonStyle}
          onClick={() => choose(true)}
        >
          {t("chat.deleteSessionAndCompact")}
        </Button>
      </div>
    ),
  });
  handle.destroy = opened.destroy;
}
