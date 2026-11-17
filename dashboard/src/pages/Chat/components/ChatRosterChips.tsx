import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Popover, Tooltip } from "antd";
import { Pin, Plus, Users, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import {
  threadMembersApi,
  type ThreadMember,
} from "../../../api/modules/threadMembers";
import { octopThreadsApi } from "../../../api/modules/octopThreads";
import ExpertAgentAvatar, { type ChatAgentOption } from "./ExpertAgentAvatar";
import TeamSummonDialog from "./TeamSummonDialog";
import styles from "../index.module.less";

interface ChatRosterChipsProps {
  threadId?: string | null;
  agentId?: string | null;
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
  agentId,
  experts = [],
}: ChatRosterChipsProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [members, setMembers] = useState<ThreadMember[]>([]);
  const [max, setMax] = useState(10);
  const [open, setOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [teamOpen, setTeamOpen] = useState(false);
  const [nameHints, setNameHints] = useState<Record<string, string>>({});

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

  const toggle = (agentId: string) => {
    setSelected((prev) =>
      prev.includes(agentId) ? prev.filter((id) => id !== agentId) : [...prev, agentId],
    );
  };

  const mergeIncoming = useCallback(
    (incoming: ThreadMember[], names: Record<string, string> = {}) => {
      if (Object.keys(names).length) {
        setNameHints((prev) => ({ ...prev, ...names }));
      }
      setMembers((prev) => {
        const next = [...prev];
        for (const member of incoming) {
          const index = next.findIndex((item) => item.agent_id === member.agent_id);
          if (index >= 0) next[index] = member;
          else next.push(member);
        }
        return next;
      });
    },
    [],
  );

  const confirmSelection = async () => {
    if (selected.length === 0) return;
    if (!threadId && !agentId) return;
    setConfirming(true);
    try {
      // A fresh conversation has no thread yet, so create one first; the
      // roster is stored per thread and cannot exist before it.
      const created = threadId
        ? null
        : await octopThreadsApi.create(agentId!, { rebind: false });
      const targetThreadId = threadId ?? created!.thread_id;
      const result = await threadMembersApi.summonBatch(targetThreadId, selected);
      mergeIncoming([...result.added, ...result.skipped]);
      if (result.failed.length) {
        const names = result.failed.map(
          (item) => known.get(item.id)?.name ?? item.id,
        );
        message.error(t("chat.roster.partialFailed", { names: names.join("、") }));
      }
      setSelected([]);
      setOpen(false);
      if (!threadId && created) {
        navigate(`/chat/${agentId}/${created.thread_id}`);
      }
    } catch {
      message.error(t("chat.roster.summonFailed"));
    } finally {
      setConfirming(false);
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

  if (experts.length === 0) return null;

  const capReached = members.length + selected.length >= max;
  const picker = (
    <div className={styles.rosterList}>
      {candidates.length === 0 ? (
        <div className={styles.rosterEmpty}>{t("chat.roster.allSummoned")}</div>
      ) : (
        candidates.map((expert) => {
          const isSelected = selected.includes(expert.agent_id);
          return (
            <button
              key={expert.agent_id}
              type="button"
              className={styles.rosterOption}
              data-agent-id={expert.agent_id}
              data-selected={isSelected ? "1" : undefined}
              aria-pressed={isSelected}
              disabled={!isSelected && capReached}
              onClick={() => toggle(expert.agent_id)}
            >
              <ExpertAgentAvatar
                iconName={expert.icon_name}
                iconUrl={expert.icon_url}
                color={expert.color}
                size={26}
              />
              <span className={styles.rosterOptionName}>{expert.name}</span>
              {!isSelected && capReached ? (
                <span className={styles.rosterOptionHint}>
                  {t("chat.roster.full", { max })}
                </span>
              ) : null}
            </button>
          );
        })
      )}
      <div className={styles.rosterFooter}>
        <span className={styles.rosterCount}>
          {t("chat.roster.selected", { count: selected.length })}
        </span>
        <button
          type="button"
          className={styles.rosterFooterGhost}
          onClick={() => setSelected([])}
          disabled={selected.length === 0}
        >
          {t("chat.roster.clear")}
        </button>
        <button
          type="button"
          className={styles.rosterFooterPrimary}
          onClick={() => void confirmSelection()}
          disabled={selected.length === 0 || confirming}
        >
          {t("chat.roster.confirm")}
        </button>
      </div>
    </div>
  );

  return (
    <div className={styles.rosterBar}>
      {members.map((member) => {
        const expert = known.get(member.agent_id);
        const name = nameHints[member.agent_id] ?? expert?.name ?? member.agent_id;
        return (
          <span key={member.agent_id} className={styles.rosterChip}>
            <ExpertAgentAvatar
              iconName={expert?.icon_name}
              iconUrl={expert?.icon_url}
              color={expert?.color}
              size={24}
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
      <button
        type="button"
        className={styles.rosterAdd}
        onClick={() => setTeamOpen(true)}
      >
        <Users size={12} />
        <span>{t("chat.roster.team")}</span>
      </button>
      <TeamSummonDialog
        open={teamOpen}
        threadId={threadId}
        agentId={agentId}
        onClose={() => setTeamOpen(false)}
        onSummoned={mergeIncoming}
      />
    </div>
  );
}
