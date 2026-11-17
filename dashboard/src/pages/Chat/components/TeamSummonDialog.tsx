import { useEffect, useMemo, useState } from "react";
import { Button, Input, Modal, Popover, Spin } from "antd";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import { threadMembersApi, type ThreadMember } from "../../../api/modules/threadMembers";
import {
  expertAgentApi,
  expertLabelsApi,
  teamTemplatesApi,
  type ComposedRole,
  type ExpertCandidate,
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
  candidates?: ExpertCandidate[];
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
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");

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

  const descOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of labels) {
      const text = (item.description?.zh || "").trim();
      if (text) map.set(item.id, text.slice(0, 60));
    }
    return (slug: string) => map.get(slug) ?? "";
  }, [labels]);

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
        duty: descOf(slug),
        handoff: hop ? `${nameOf(hop.to)} · ${hop.artifact}` : "",
        handoff_to: hop?.to,
      };
    });
    setDraft({
      key: template.id,
      title: template.label.zh,
      reason: template.scene,
      roles,
      leader: template.leader_slug,
      candidates: labels.map((item) => ({
        slug: item.id,
        label: item.label?.zh || item.id,
        scene: "",
      })),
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
          handoff_to: role.handoff_to,
        })),
        source: result.composed_by,
        candidates: result.candidates,
      });
    } catch {
      message.error(t("chat.roster.teamComposeFailed"));
    } finally {
      setComposing(false);
    }
  };

  const labelOf = (slug: string) =>
    (draft?.candidates ?? []).find((item) => item.slug === slug)?.label ?? slug;

  const poolFor = (index: number) => {
    if (!draft) return [];
    const used = new Set(draft.roles.map((role) => role.slug));
    const own = draft.roles[index]?.alternatives ?? [];
    const rest = (draft.candidates ?? []).map((item) => item.slug);
    return Array.from(new Set([...own, ...rest])).filter((slug) => !used.has(slug)).slice(0, 8);
  };

  const swapRole = (index: number, slug: string) => {
    setDraft((prev) => {
      if (!prev) return prev;
      const roles = prev.roles.map((role, i) =>
        i === index
          ? {
              slug,
              label: labelOf(slug),
              duty:
                (prev.candidates ?? []).find((item) => item.slug === slug)?.description ||
                t("chat.roster.teamManualPick"),
              handoff: "",
              why: "",
            }
          : role,
      );
      const leader = roles.some((role) => role.slug === prev.leader)
        ? prev.leader
        : roles[0]?.slug;
      return { ...prev, roles, leader };
    });
  };

  const removeRole = (index: number) => {
    setDraft((prev) => {
      if (!prev || prev.roles.length <= 2) return prev;
      const roles = prev.roles.filter((_, i) => i !== index);
      const leader = roles.some((role) => role.slug === prev.leader)
        ? prev.leader
        : roles[0]?.slug;
      return { ...prev, roles, leader };
    });
  };

  const addRole = (slug: string) => {
    setDraft((prev) => {
      if (!prev || prev.roles.length >= 6) return prev;
      if (prev.roles.some((role) => role.slug === slug)) return prev;
      return {
        ...prev,
        roles: [...prev.roles, { slug, label: labelOf(slug), duty: "", handoff: "", why: "" }],
      };
    });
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
            {editingTitle ? (
              <Input
                size="small"
                autoFocus
                value={titleDraft}
                maxLength={40}
                onChange={(event) => setTitleDraft(event.target.value)}
                onBlur={() => {
                  const next = titleDraft.trim();
                  setDraft((prev) => (prev ? { ...prev, title: next || prev.title } : prev));
                  setEditingTitle(false);
                }}
                onPressEnter={() => {
                  const next = titleDraft.trim();
                  setDraft((prev) => (prev ? { ...prev, title: next || prev.title } : prev));
                  setEditingTitle(false);
                }}
              />
            ) : (
              <div
                style={{ fontWeight: 600, fontSize: 15, cursor: "text" }}
                title={t("chat.roster.teamRename")}
                onClick={() => {
                  setTitleDraft(draft.title);
                  setEditingTitle(true);
                }}
              >
                {draft.title}
              </div>
            )}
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
                  ) : (
                    <button
                      type="button"
                      onClick={() =>
                        setDraft((prev) => (prev ? { ...prev, leader: role.slug } : prev))
                      }
                      style={{
                        padding: 0,
                        border: "none",
                        background: "transparent",
                        color: "var(--fn-text-tertiary)",
                        fontSize: 11,
                        cursor: "pointer",
                      }}
                    >
                      {t("chat.roster.teamMakeLeader")}
                    </button>
                  )}
                  <span style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
                    <Popover
                      trigger="click"
                      placement="left"
                      content={
                        <div style={{ display: "flex", flexDirection: "column", gap: 2, width: 180 }}>
                          {poolFor(index).length === 0 ? (
                            <span style={{ fontSize: 12, color: "var(--fn-text-tertiary)" }}>
                              {t("chat.roster.teamNoSwap")}
                            </span>
                          ) : (
                            poolFor(index).map((slug) => (
                              <button
                                key={slug}
                                type="button"
                                onClick={() => swapRole(index, slug)}
                                style={{
                                  padding: "4px 6px",
                                  border: "none",
                                  borderRadius: 6,
                                  background: "transparent",
                                  textAlign: "left",
                                  fontSize: 12,
                                  cursor: "pointer",
                                }}
                              >
                                {labelOf(slug)}
                              </button>
                            ))
                          )}
                        </div>
                      }
                    >
                      <button
                        type="button"
                        style={{
                          padding: 0,
                          border: "none",
                          background: "transparent",
                          color: "var(--fn-color-brand)",
                          fontSize: 11,
                          cursor: "pointer",
                        }}
                      >
                        {t("chat.roster.teamSwap")}
                      </button>
                    </Popover>
                    <button
                      type="button"
                      disabled={draft.roles.length <= 2}
                      onClick={() => removeRole(index)}
                      style={{
                        padding: 0,
                        border: "none",
                        background: "transparent",
                        color: "var(--fn-text-tertiary)",
                        fontSize: 11,
                        cursor: draft.roles.length <= 2 ? "default" : "pointer",
                        opacity: draft.roles.length <= 2 ? 0.4 : 1,
                      }}
                    >
                      {t("chat.roster.teamRemove")}
                    </button>
                  </span>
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
                {role.handoff_to &&
                !draft.roles.some((item) => item.slug === role.handoff_to) ? (
                  <div
                    style={{
                      marginLeft: 22,
                      marginTop: 2,
                      color: "var(--fn-color-warning, #d97706)",
                      fontSize: 11,
                    }}
                  >
                    {t("chat.roster.teamMissingDep", {
                      name: labelOf(role.handoff_to),
                    })}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
          <Popover
            trigger="click"
            content={
              <div style={{ display: "flex", flexDirection: "column", gap: 2, width: 180 }}>
                {(draft.candidates ?? [])
                  .filter((item) => !draft.roles.some((role) => role.slug === item.slug))
                  .slice(0, 10)
                  .map((item) => (
                    <button
                      key={item.slug}
                      type="button"
                      onClick={() => addRole(item.slug)}
                      style={{
                        padding: "4px 6px",
                        border: "none",
                        borderRadius: 6,
                        background: "transparent",
                        textAlign: "left",
                        fontSize: 12,
                        cursor: "pointer",
                      }}
                    >
                      {item.label}
                    </button>
                  ))}
              </div>
            }
          >
            <button
              type="button"
              disabled={draft.roles.length >= 6}
              style={{
                alignSelf: "flex-start",
                padding: "2px 8px",
                border: "1px dashed var(--fn-border-secondary)",
                borderRadius: 6,
                background: "transparent",
                color: "var(--fn-text-secondary)",
                fontSize: 12,
                cursor: draft.roles.length >= 6 ? "default" : "pointer",
                opacity: draft.roles.length >= 6 ? 0.4 : 1,
              }}
            >
              {t("chat.roster.teamAdd")}
            </button>
          </Popover>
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
