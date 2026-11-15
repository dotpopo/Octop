import { useCallback, useEffect, useState } from "react";
import {
  Button,
  Checkbox,
  Input,
  Modal,
  Select,
  Switch,
  Tag,
} from "antd";
import { useTranslation } from "react-i18next";
import { message as antMessage } from "@/utils/antdMessage";
import { routerBasename } from "@/utils/publicUrl";
import { copyText } from "@/utils/copyText";
import { useShare } from "./ShareProvider";
import { isVisibleShareCandidate } from "./selection";
import * as shareApi from "./api";
import type { ShareSummary, ShareUser } from "./api";
import styles from "./ShareDialog.module.less";

type ShareTab = "create" | "manage";

/** Fixed-width local timestamp so two shares never look identical in a list. */
function formatShareTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const date = new Date(seconds * 1000);
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
  );
}

interface ShareDialogProps {
  threadId: string | null;
  agentId: string | null;
}

export default function ShareDialog({ threadId, agentId }: ShareDialogProps) {
  const { t } = useTranslation();
  const { state, dispatch } = useShare();

  const [activeTab, setActiveTab] = useState<ShareTab>("create");
  const [allowedUserIds, setAllowedUserIds] = useState<number[]>([]);
  const [isPublic, setIsPublic] = useState(false);
  const [includeProcess, setIncludeProcess] = useState(false);
  const [title, setTitle] = useState("");
  const [userOptions, setUserOptions] = useState<ShareUser[]>([]);
  const [searchingUsers, setSearchingUsers] = useState(false);
  const [shares, setShares] = useState<ShareSummary[]>([]);
  const [manageLoading, setManageLoading] = useState(false);
  const [creating, setCreating] = useState(false);

  const open = state.mode !== "idle";
  const selecting = state.mode === "selecting" ? state : null;
  const configuring = state.mode === "configuring" ? state : null;
  const created = state.mode === "created" ? state : null;

  const close = useCallback(() => dispatch({ type: "RESET" }), [dispatch]);

  const handleUserSearch = useCallback(async (q: string) => {
    setSearchingUsers(true);
    try {
      const res = await shareApi.searchUsers(q);
      setUserOptions(res.users);
    } catch {
      setUserOptions([]);
    } finally {
      setSearchingUsers(false);
    }
  }, []);

  useEffect(() => {
    if (state.mode === "selecting") {
      setActiveTab("create");
      setAllowedUserIds([]);
      setIsPublic(false);
      setTitle("");
      setUserOptions([]);
    } else if (state.mode === "configuring") {
      void handleUserSearch("");
    }
  }, [state.mode, handleUserSearch]);

  const loadShares = useCallback(async () => {
    if (!threadId) return;
    setManageLoading(true);
    try {
      const res = await shareApi.listShares(threadId);
      setShares(res.shares);
    } catch {
      antMessage.error(t("chat.share.loadSharesFailed"));
    } finally {
      setManageLoading(false);
    }
  }, [threadId, t]);

  useEffect(() => {
    if (open && activeTab === "manage") void loadShares();
  }, [open, activeTab, loadShares]);

  const shareUrl = useCallback((shareId: string) => {
    const base = routerBasename() ?? "";
    return `${window.location.origin}${base}/share/${encodeURIComponent(shareId)}`;
  }, []);

  const handleCopy = useCallback(
    async (url: string) => {
      const ok = await copyText(url);
      if (ok) antMessage.success(t("chat.share.copied"));
      else antMessage.error(t("chat.share.copyFailed"));
    },
    [t],
  );

  const roleLabel = useCallback(
    (role: string) => {
      if (role === "human") return t("chat.share.roleHuman");
      if (role === "ai") return t("chat.share.roleAi");
      if (role === "tool") return t("chat.share.roleTool");
      return role;
    },
    [t],
  );

  const handleCreate = useCallback(async () => {
    if (!configuring || !threadId || !agentId) return;
    const anchor = configuring.candidates.find(
      (candidate) => candidate.seq === configuring.anchorSeq,
    );
    if (!anchor) {
      antMessage.error(t("chat.share.createFailed"));
      return;
    }
    setCreating(true);
    try {
      const res = await shareApi.createShare({
        thread_id: threadId,
        agent_id: agentId,
        anchor_message_id: anchor.message_id,
        anchor_seq: configuring.anchorSeq,
        selected_seqs: configuring.checkedSeqs,
        title: title.trim() || undefined,
        is_public: isPublic,
        allowed_user_ids: isPublic ? [] : allowedUserIds,
        include_process: includeProcess,
      });
      dispatch({
        type: "CREATED",
        payload: {
          shareId: res.share_id,
          url: res.url,
          isPublic: res.is_public,
        },
      });
    } catch {
      antMessage.error(t("chat.share.createFailed"));
    } finally {
      setCreating(false);
    }
  }, [
    configuring,
    threadId,
    agentId,
    title,
    isPublic,
    includeProcess,
    allowedUserIds,
    dispatch,
    t,
  ]);

  const handleTogglePublic = useCallback(
    async (row: ShareSummary, value: boolean) => {
      try {
        const updated = await shareApi.updateShare(row.share_id, {
          is_public: value,
          // A public link needs no allowlist. Clear it on the server too so
          // the row never keeps a stale user list from its private days.
          ...(value ? { allowed_user_ids: [] } : {}),
        });
        setShares((prev) =>
          prev.map((item) =>
            item.share_id === row.share_id
              ? {
                  ...item,
                  is_public: updated.is_public,
                  allowed_user_ids: updated.allowed_user_ids,
                }
              : item,
          ),
        );
      } catch {
        antMessage.error(t("chat.share.updateFailed"));
      }
    },
    [t],
  );

  const handleRevoke = useCallback(
    async (row: ShareSummary) => {
      try {
        await shareApi.revokeShare(row.share_id);
        setShares((prev) =>
          prev.map((item) =>
            item.share_id === row.share_id
              ? { ...item, revoked_at: Math.floor(Date.now() / 1000) }
              : item,
          ),
        );
      } catch {
        antMessage.error(t("chat.share.revokeFailed"));
      }
    },
    [t],
  );

  const renderCreate = () => {
    if (selecting) {
      const visibleCandidates = selecting.candidates.filter(
        isVisibleShareCandidate,
      );
      const visibleChecked = visibleCandidates.filter((candidate) =>
        selecting.checkedSeqs.has(candidate.seq),
      ).length;
      return (
        <div className={styles.section}>
          <div className={styles.headRow}>
            <div className={styles.sectionTitle}>
              {t("chat.share.selectTitle")}
            </div>
            <Tag>
              {t("chat.share.selectCount", {
                turns: selecting.candidates.filter(
                  (candidate) => candidate.role === "human",
                ).length,
                total: visibleCandidates.length,
                checked: visibleChecked,
              })}
            </Tag>
          </div>
          {selecting.truncated ? (
            <div className={styles.hint}>
              {t("chat.share.truncatedNotice", {
                total: selecting.totalPrefix,
                count: selecting.candidates.length,
              })}
            </div>
          ) : null}
          <div className={styles.hint}>{t("chat.share.toolRowsHint")}</div>
          <div className={styles.toolRow}>
            <Button size="small" onClick={() => dispatch({ type: "SELECT_ALL" })}>
              {t("chat.share.selectAll")}
            </Button>
            <Button size="small" onClick={() => dispatch({ type: "CLEAR" })}>
              {t("chat.share.clear")}
            </Button>
          </div>
          <div className={styles.candidateList}>
            {visibleCandidates.map((candidate, index) => {
              const locked = candidate.seq > selecting.anchorSeq;
              return (
                <div className={styles.candidateRow} key={candidate.seq}>
                  <Checkbox
                    checked={selecting.checkedSeqs.has(candidate.seq)}
                    disabled={locked}
                    onChange={() =>
                      dispatch({ type: "TOGGLE", seq: candidate.seq })
                    }
                  />
                  <Tag>{roleLabel(candidate.role)}</Tag>
                  <span className={styles.candidatePreview}>
                    {candidate.preview}
                  </span>
                  <span className={styles.candidateSeq}>
                    {t("chat.share.seqLabel", { seq: index + 1 })}
                  </span>
                </div>
              );
            })}
          </div>
          <div className={styles.footerRow}>
            <Button onClick={close}>{t("chat.share.cancel")}</Button>
            <Button
              type="primary"
              disabled={selecting.checkedSeqs.size === 0}
              onClick={() => dispatch({ type: "CONFIRM_SELECTION" })}
            >
              {t("chat.share.next")}
            </Button>
          </div>
        </div>
      );
    }

    if (configuring) {
      return (
        <div className={styles.section}>
          <div className={styles.sectionTitle}>
            {t("chat.share.configSummary", {
              count: configuring.candidates.filter(
                (candidate) =>
                  isVisibleShareCandidate(candidate) &&
                  configuring.checkedSeqs.includes(candidate.seq),
              ).length,
            })}
          </div>
          <div className={styles.switchRow}>
            <Switch checked={includeProcess} onChange={setIncludeProcess} />
            <span>{t("chat.share.processToggle")}</span>
          </div>
          <div className={styles.hint}>{t("chat.share.processHint")}</div>
          <div className={styles.switchRow}>
            <Switch
              checked={isPublic}
              onChange={(value) => {
                setIsPublic(value);
                // A public link is not restricted to a user list, so drop
                // any selection made while the dialog was private.
                if (value) setAllowedUserIds([]);
              }}
            />
            <span>{t("chat.share.publicToggle")}</span>
          </div>
          <div className={styles.hint}>{t("chat.share.publicHint")}</div>
          {!isPublic ? (
            <>
              <label className={styles.fieldLabel}>
                {t("chat.share.userSearchLabel")}
              </label>
              <Select
                mode="multiple"
                showSearch
                filterOption={false}
                className={styles.userSelect}
                placeholder={t("chat.share.userSearchPlaceholder")}
                value={allowedUserIds}
                loading={searchingUsers}
                notFoundContent={t("chat.share.userSearchEmpty")}
                options={userOptions.map((user) => ({
                  value: user.id,
                  label: t("chat.share.userOption", {
                    name: user.display_name,
                    username: user.username,
                  }),
                }))}
                onSearch={(q: string) => void handleUserSearch(q)}
                onChange={(next: unknown) =>
                  setAllowedUserIds(Array.isArray(next) ? (next as number[]) : [])
                }
              />
            </>
          ) : null}
          <label className={styles.fieldLabel}>
            {t("chat.share.titleLabel")}
          </label>
          <Input
            value={title}
            placeholder={t("chat.share.titlePlaceholder")}
            onChange={(event) => setTitle(event.target.value)}
          />
          <div className={styles.footerRow}>
            <Button onClick={close}>{t("chat.share.cancel")}</Button>
            <Button type="primary" loading={creating} onClick={() => void handleCreate()}>
              {t("chat.share.createButton")}
            </Button>
          </div>
        </div>
      );
    }

    if (created) {
      return (
        <div className={styles.section}>
          <div className={styles.sectionTitle}>
            {t("chat.share.createdTitle")}
          </div>
          <Input readOnly value={created.url} />
          <div className={styles.toolRow}>
            <Tag color={created.isPublic ? "green" : "default"}>
              {created.isPublic
                ? t("chat.share.publicTag")
                : t("chat.share.privateTag")}
            </Tag>
            <Button type="primary" onClick={() => void handleCopy(created.url)}>
              {t("chat.share.copyLink")}
            </Button>
          </div>
          <div className={styles.footerRow}>
            <Button onClick={close}>{t("chat.share.done")}</Button>
          </div>
        </div>
      );
    }

    return null;
  };

  const renderManage = () => (
    <div className={styles.section}>
      <div className={styles.headRow}>
        <div className={styles.sectionTitle}>{t("chat.share.manageTitle")}</div>
        <Button size="small" loading={manageLoading} onClick={() => void loadShares()}>
          {t("chat.share.refresh")}
        </Button>
      </div>
      {shares.length === 0 ? (
        <div className={styles.emptyText}>{t("chat.share.manageEmpty")}</div>
      ) : (
        <div className={styles.shareList}>
          {shares.map((row, index) => (
            <div className={styles.shareRow} key={row.share_id}>
              <div className={styles.shareRowMain}>
                {/* Newest-first list, so count from the oldest: an existing
                    share keeps its number when a newer one is created. */}
                <span className={styles.shareOrdinal}>
                  #{shares.length - index}
                </span>
                <span className={styles.shareTitle}>
                  {row.title || row.share_id}
                </span>
                <Tag>
                  {t("chat.share.shareMessages", { count: row.message_count })}
                </Tag>
                <Tag color={row.revoked_at ? "default" : "green"}>
                  {row.revoked_at
                    ? t("chat.share.revoked")
                    : t("chat.share.active")}
                </Tag>
                <span className={styles.shareTime}>
                  {t("chat.share.createdAt", {
                    time: formatShareTime(row.created_at),
                  })}
                </span>
              </div>
              <div className={styles.shareRowActions}>
                <Switch
                  checked={row.is_public}
                  disabled={Boolean(row.revoked_at)}
                  onChange={(value) => void handleTogglePublic(row, value)}
                />
                <span>{t("chat.share.publicShort")}</span>
                <Button
                  size="small"
                  onClick={() => void handleCopy(row.url ?? shareUrl(row.share_id))}
                >
                  {t("chat.share.copyLink")}
                </Button>
                <Button
                  size="small"
                  danger
                  disabled={Boolean(row.revoked_at)}
                  onClick={() => void handleRevoke(row)}
                >
                  {t("chat.share.revoke")}
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <Modal
      open={open}
      onCancel={close}
      footer={null}
      width={640}
      title={t("chat.share.title")}
      maskClosable={false}
    >
      <div className={styles.tabs}>
        <Button
          type={activeTab === "create" ? "primary" : "default"}
          onClick={() => setActiveTab("create")}
        >
          {t("chat.share.tabCreate")}
        </Button>
        <Button
          type={activeTab === "manage" ? "primary" : "default"}
          onClick={() => setActiveTab("manage")}
        >
          {t("chat.share.tabManage")}
        </Button>
      </div>
      {activeTab === "create" ? renderCreate() : renderManage()}
    </Modal>
  );
}
