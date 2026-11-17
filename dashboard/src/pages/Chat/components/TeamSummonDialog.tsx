import { useEffect, useMemo, useState } from "react";
import { Button, Input, Modal, Spin } from "antd";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import { threadMembersApi, type ThreadMember } from "../../../api/modules/threadMembers";
import {
  expertAgentApi,
  expertLabelsApi,
  teamTemplatesApi,
  type ComposedRole,
  type ExpertLabel,
  type TeamTemplate,
} from "../../../api/modules/teamTemplates";

interface TeamSummonDialogProps {
  open: boolean;
  threadId?: string | null;
  agentId?: string | null;
  onClose: () => void;
  onSummoned: (members: ThreadMember[], names: Record<string, string>) => void;
}

interface Draft {
  key: string;
  title: string;
  reason: string;
  roles: ComposedRole[];
  leader?: string;
  source?: "ai" | "rules";
}

/**
 * Summoning a team in two moves: pick a ready-made shape, or describe the job
 * and take the draft it offers. Nothing is created until the draft is
 * confirmed, and the confirmation text says how many experts will answer.
 */
export default function TeamSummonDialog({
  open,
  threadId,
  agentId,
  onClose,
  onSummoned,
}: TeamSummonDialogProps) {
  const { t } = useTranslation();
  const [templates, setTemplates] = useState<TeamTemplate[]>([]);
  const [labels, setLabels] = useState<ExpertLabel[]>([]);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [text, setText] = useState("");
  const [composing, setComposing] = useState(false);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    void Promise.all([teamTemplatesApi.list(), expertLabelsApi.list()])
      .then(([list, experts]) => {
        if (!alive) return;
        setTemplates(list.templates ?? []);
        setLabels(experts);
      })
      .catch(() => {
        if (alive) message.error(t("chat.roster.teamLoadFailed"));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [open, t]);

  useEffect(() => {
    if (!open) {
      setDraft(null);
      setText("");
    }
  }, [open]);

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of labels) map.set(item.id, item.label?.zh || item.id);
    return (slug: string) => map.get(slug) ?? slug;
  }, [labels]);

  const openTemplate = (template: TeamTemplate) => {
    const roles: ComposedRole[] = template.member_slugs.map((slug) => {
      const hop = template.handoffs.find((item) => item.from === slug);
      return {
        slug,
        label: nameOf(slug),
        duty: "",
        handoff: hop ? `→ ${nameOf(hop.to)} · ${hop.artifact}` : "",
      };
    });
    setDraft({
      key: template.id,
      title: template.label.zh,
      reason: template.scene,
      roles,
      leader: template.leader_slug,
    });
  };

  const composeDraft = async () => {
    const query = text.trim();
    if (!query) return;
    setComposing(true);
    try {
      const result = await teamTemplatesApi.compose(query, agentId);
      setDraft({
        key: `compose:${result.intent_id ?? "none"}`,
        title: result.label ?? t("chat.roster.teamDraftTitle"),
        reason: result.reason ?? "",
        roles: result.roles.map((role) => ({
          slug: role.slug,
          label: role.label,
          duty: role.duty,
          handoff: role.handoff,
          why: role.why,
        })),
        source: result.composed_by,
      });
    } catch {
      message.error(t("chat.roster.teamComposeFailed"));
    } finally {
      setComposing(false);
    }
  };

  const confirm = async () => {
    if (!draft || !threadId || draft.roles.length === 0) return;
    setConfirming(true);
    try {
      const resolved = await Promise.all(
        draft.roles.map((role) => expertAgentApi.ensure(role.slug, role.label)),
      );
      const agentIds = Array.from(new Set(resolved.map((item) => item.agent_id)));
      const result = await threadMembersApi.summonBatch(threadId, agentIds);
      const names: Record<string, string> = {};
      for (const item of resolved) names[item.agent_id] = item.name;
      onSummoned([...result.added, ...result.skipped], names);
      if (result.failed.length) {
        message.warning(t("chat.roster.teamPartialFailed", { count: result.failed.length }));
      } else {
        message.success(t("chat.roster.teamSummoned", { count: agentIds.length }));
      }
      onClose();
    } catch {
      message.error(t("chat.roster.teamSummonFailed"));
    } finally {
      setConfirming(false);
    }
  };

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={620}
      title={t("chat.roster.teamTitle")}
      destroyOnHidden
    >
      {draft ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 15 }}>{draft.title}</div>
            {draft.reason ? (
              <div style={{ color: "var(--fn-text-tertiary)", fontSize: 12, marginTop: 4 }}>
                {draft.reason}
              </div>
            ) : null}
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {draft.roles.map((role, index) => (
              <div
                key={role.slug}
                style={{
                  padding: "8px 10px",
                  border: "1px solid var(--fn-border-secondary)",
                  borderRadius: 8,
                  background: "var(--fn-bg-primary)",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ color: "var(--fn-text-tertiary)", width: 14 }}>{index + 1}</span>
                  <span style={{ fontWeight: 600, fontSize: 13 }}>{role.label}</span>
                  {draft.leader === role.slug ? (
                    <span
                      style={{
                        padding: "0 6px",
                        borderRadius: 999,
                        background: "var(--fn-bg-secondary)",
                        color: "var(--fn-color-brand)",
                        fontSize: 11,
                      }}
                    >
                      {t("chat.roster.teamLeader")}
                    </span>
                  ) : null}
                </div>
                {role.why || role.duty ? (
                  <div
                    style={{
                      marginLeft: 22,
                      marginTop: 2,
                      color: "var(--fn-text-secondary)",
                      fontSize: 12,
                    }}
                  >
                    {role.why || role.duty}
                  </div>
                ) : null}
                {role.handoff ? (
                  <div
                    style={{
                      marginLeft: 22,
                      marginTop: 2,
                      color: "var(--fn-text-tertiary)",
                      fontSize: 11,
                    }}
                  >
                    {`→ ${role.handoff}`}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
          <div style={{ color: "var(--fn-text-tertiary)", fontSize: 12 }}>
            {t("chat.roster.teamCost", { count: draft.roles.length })}
          </div>
          {draft.source ? (
            <div style={{ color: "var(--fn-text-tertiary)", fontSize: 11 }}>
              {draft.source === "ai"
                ? t("chat.roster.teamByAi")
                : t("chat.roster.teamByRules")}
            </div>
          ) : null}
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <Button onClick={() => setDraft(null)} disabled={confirming}>
              {t("chat.roster.teamBack")}
            </Button>
            <Button type="primary" loading={confirming} onClick={() => void confirm()}>
              {t("chat.roster.teamConfirm")}
            </Button>
          </div>
        </div>
      ) : loading ? (
        <div style={{ padding: 40, textAlign: "center" }}>
          <Spin />
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", gap: 8 }}>
            <Input
              value={text}
              onChange={(event) => setText(event.target.value)}
              onPressEnter={() => void composeDraft()}
              placeholder={t("chat.roster.teamComposePlaceholder")}
              maxLength={200}
            />
            <Button loading={composing} onClick={() => void composeDraft()}>
              {t("chat.roster.teamComposeBtn")}
            </Button>
          </div>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "1fr 1fr",
              gap: 8,
              maxHeight: 360,
              overflow: "auto",
            }}
          >
            {templates.map((template) => (
              <button
                key={template.id}
                type="button"
                data-template-id={template.id}
                onClick={() => openTemplate(template)}
                style={{
                  textAlign: "left",
                  padding: "10px 12px",
                  border: "1px solid var(--fn-border-secondary)",
                  borderRadius: 10,
                  background: "var(--fn-bg-primary)",
                  boxShadow: "0 1px 2px rgba(16, 24, 40, 0.06)",
                  cursor: "pointer",
                }}
              >
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  {template.label.zh}
                  <span style={{ color: "var(--fn-text-tertiary)", fontWeight: 400 }}>
                    {" "}
                    · {template.member_slugs.length}
                  </span>
                </div>
                <div
                  style={{
                    color: "var(--fn-text-tertiary)",
                    fontSize: 12,
                    marginTop: 2,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {template.scene}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </Modal>
  );
}
