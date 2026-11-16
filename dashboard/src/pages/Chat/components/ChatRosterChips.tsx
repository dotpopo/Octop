import { useCallback, useEffect, useMemo, useState } from "react";
import { Popover, Tooltip } from "antd";
import { Pin, Plus, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import {
  threadMembersApi,
  type ThreadMember,
} from "../../../api/modules/threadMembers";
import ExpertAgentAvatar, { type ChatAgentOption } from "./ExpertAgentAvatar";
import styles from "../index.module.less";

interface ChatRosterChipsProps {
  threadId?: string | null;
  experts?: ChatAgentOption[];
}

/**
 * Experts standing in this conversation.
 *
 * A chip is the whole promise of the feature: what is in the room is visible,
 * and one click takes it out. The roster lives on the server, so reloading the
 * page or opening the thread on another device shows the same set.
 */
export default function ChatRosterChips({
  threadId,
  experts = [],
}: ChatRosterChipsProps) {
  const { t } = useTranslation();
  const [members, setMembers] = useState<ThreadMember[]>([]);
  const [max, setMax] = useState(10);
  const [open, setOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!threadId) {
      setMembers([]);
      return;
    }
    try {
      const data = await threadMembersApi.list(threadId);
      setMembers(data.members);
      setMax(data.max);
    } catch {
      // Keep the previous list; a transient failure must not empty the bar.
    }
  }, [threadId]);

  useEffect(() => {
    void load();
  }, [load]);

  const known = useMemo(
    () => new Map(experts.map((expert) => [expert.agent_id, expert])),
    [experts],
  );
  const memberIds = useMemo(
    () => new Set(members.map((member) => member.agent_id)),
    [members],
  );
  const candidates = useMemo(() => {
    const seen = new Set<string>();
    const out: ChatAgentOption[] = [];
    for (const expert of experts) {
      if (!expert.is_owner && !expert.is_shared) continue;
      if (memberIds.has(expert.agent_id) || seen.has(expert.agent_id)) continue;
      seen.add(expert.agent_id);
      out.push(expert);
    }
    return out;
  }, [experts, memberIds]);

  const summon = async (agentId: string) => {
    if (!threadId) return;
    setBusyId(agentId);
    try {
      const result = await threadMembersApi.summon(threadId, agentId);
      setMembers((prev) =>
        prev.some((m) => m.agent_id === agentId)
          ? prev.map((m) => (m.agent_id === agentId ? result.member : m))
          : [...prev, result.member],
      );
      setOpen(false);
    } catch (error) {
      const text =
        error instanceof Error && error.message
          ? error.message
          : t("chat.roster.summonFailed");
      message.error(text);
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (member: ThreadMember) => {
    if (!threadId) return;
    setBusyId(member.agent_id);
    const snapshot = members;
    setMembers((prev) => prev.filter((m) => m.agent_id !== member.agent_id));
    try {
      await threadMembersApi.remove(threadId, member.agent_id);
    } catch {
      setMembers(snapshot);
      message.error(t("chat.roster.removeFailed"));
    } finally {
      setBusyId(null);
    }
  };

  const togglePin = async (member: ThreadMember) => {
    if (!threadId) return;
    const next = member.pinned_at === null;
    try {
      const result = await threadMembersApi.setPinned(
        threadId,
        member.agent_id,
        next,
      );
      setMembers((prev) =>
        prev.map((m) => (m.agent_id === member.agent_id ? result.member : m)),
      );
    } catch {
      message.error(t("chat.roster.pinFailed"));
    }
  };

  if (!threadId || experts.length === 0) return null;

  const picker = (
    <div className={styles.rosterList}>
      {candidates.length === 0 ? (
        <div className={styles.rosterEmpty}>{t("chat.roster.allSummoned")}</div>
      ) : (
        candidates.map((expert) => (
          <button
            key={expert.agent_id}
            type="button"
            className={styles.rosterOption}
            data-agent-id={expert.agent_id}
            disabled={busyId === expert.agent_id || members.length >= max}
            onClick={() => void summon(expert.agent_id)}
          >
            <ExpertAgentAvatar
              iconName={expert.icon_name}
              iconUrl={expert.icon_url}
              color={expert.color}
              size={22}
            />
            <span className={styles.rosterOptionName}>{expert.name}</span>
            {members.length >= max ? (
              <span className={styles.rosterOptionHint}>
                {t("chat.roster.full", { max })}
              </span>
            ) : null}
          </button>
        ))
      )}
    </div>
  );

  return (
    <div className={styles.rosterBar}>
      {members.map((member) => {
        const expert = known.get(member.agent_id);
        const name = expert?.name ?? member.agent_id;
        return (
          <span key={member.agent_id} className={styles.rosterChip}>
            <ExpertAgentAvatar
              iconName={expert?.icon_name}
              iconUrl={expert?.icon_url}
              color={expert?.color}
              size={18}
            />
            <span className={styles.rosterChipName}>{name}</span>
            <Tooltip
              title={
                member.pinned_at === null
                  ? t("chat.roster.pin")
                  : t("chat.roster.unpin")
              }
            >
              <button
                type="button"
                className={styles.rosterChipIcon}
                data-pinned={member.pinned_at !== null ? "1" : undefined}
                aria-label={t("chat.roster.pin")}
                onClick={() => void togglePin(member)}
              >
                <Pin size={11} />
              </button>
            </Tooltip>
            <button
              type="button"
              className={styles.rosterChipIcon}
              aria-label={t("chat.roster.remove", { name })}
              disabled={busyId === member.agent_id}
              onClick={() => void remove(member)}
            >
              <X size={12} />
            </button>
          </span>
        );
      })}
      <Popover
        open={open}
        onOpenChange={setOpen}
        trigger="click"
        placement="topLeft"
        content={picker}
      >
        <button type="button" className={styles.rosterAdd}>
          <Plus size={12} />
          <span>{t("chat.roster.summon")}</span>
        </button>
      </Popover>
    </div>
  );
}
