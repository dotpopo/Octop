import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Input, Modal, Popover, Spin } from "antd";
import { ArrowDown, ArrowUp, Check, Save, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import { requestComposerPrefill } from "../utils/composerPrefill";
import { threadMembersApi, type ThreadMember } from "../../../api/modules/threadMembers";
import {
  expertAgentApi,
  expertLabelsApi,
  myTeamTemplatesApi,
  teamTemplatesApi,
  type ComposeMode,
  type ComposedRole,
  type ExpertCandidate,
  type ExpertLabel,
  type SavedTeamTemplate,
  type TeamTemplate,
} from "../../../api/modules/teamTemplates";

/** The two ways to get a team, and what each one costs. */
const MODES: { id: ComposeMode; label: string; hint: string }[] = [
  {
    id: "intent",
    label: "chat.roster.teamModeIntent",
    hint: "chat.roster.teamIntentHint",
  },
  {
    id: "smart",
    label: "chat.roster.teamModeSmart",
    hint: "chat.roster.teamSmartHint",
  },
];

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
  /** How the draft was produced; "library" means the smart path. */
  kind?: string;
  source?: "ai" | "rules";
  candidates?: ExpertCandidate[];
  opening?: string;
  /** Set when the draft came from a team template, so its plan is kept. */
  templateId?: string;
}

/** The dispatch order and handoffs, expressed in agent ids. */
function buildPlan(
  prepared: { role: ComposedRole; agent: { agent_id: string; name: string } }[],
  templateId: string,
  leaderSlug?: string,
): {
  template_id: string;
  order: string[];
  handoffs: { from: string; to: string; artifact: string }[];
  leader?: string;
} {
  const bySlug = new Map<string, string>();
  prepared.forEach(({ role, agent }) => bySlug.set(role.slug, agent.agent_id));
  const order = prepared.map(({ agent }) => agent.agent_id);
  // Nobody chosen means the first in the order chairs it — same rule the
  // compose table uses, so the two paths cannot disagree.
  const leader = (leaderSlug ? bySlug.get(leaderSlug) : undefined) ?? order[0];
  const handoffs = prepared
    .map(({ role }) => {
      const from = bySlug.get(role.slug);
      const to = role.handoff_to ? bySlug.get(role.handoff_to) : undefined;
      if (!from || !to) return null;
      const artifact = (role.handoff || "").replace(/^.*·\s*/, "");
      return { from, to, artifact };
    })
    .filter((hop): hop is { from: string; to: string; artifact: string } => hop !== null);
  return { template_id: templateId, order, handoffs, leader };
}

function toDraftRoles(roles: ComposedRole[]): ComposedRole[] {
  return roles.map((role) => ({
    slug: role.slug,
    label: role.label,
    duty: role.duty,
    handoff: role.handoff,
    why: role.why,
    handoff_to: role.handoff_to,
  }));
}

/**
 * Summoning a team in two moves: pick a ready-made shape, or describe the job
 * and take the draft it offers. Nothing is created until the draft is
 * confirmed, and the confirmation text says how many experts will answer.
 *
 * Member order is the handoff order, so it is editable: the number on the left
 * is what the team actually follows.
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
  const [saved, setSaved] = useState<SavedTeamTemplate[]>([]);
  const [labels, setLabels] = useState<ExpertLabel[]>([]);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [text, setText] = useState("");
  const [composing, setComposing] = useState(false);
  const [refining, setRefining] = useState(false);
  const [composeMode, setComposeMode] = useState<ComposeMode>("intent");
  const [searching, setSearching] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [phase, setPhase] = useState<"idle" | "preparing" | "summoning">("idle");
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [savingName, setSavingName] = useState<string | null>(null);
  const editedRef = useRef(false);
  const composeAbort = useRef<AbortController | null>(null);

  // ``t`` is read through a ref so the loader keeps a stable identity: an
  // effect that re-runs on every render would refetch the template list in a
  // loop.
  const tRef = useRef(t);
  tRef.current = t;

  const loadTemplates = useCallback(async (isAlive: () => boolean) => {
    try {
      const [list, experts, mine] = await Promise.all([
        teamTemplatesApi.list(),
        expertLabelsApi.list(),
        myTeamTemplatesApi.list(),
      ]);
      if (!isAlive()) return;
      setTemplates(list.templates ?? []);
      setLabels(experts);
      setSaved(mine.templates ?? []);
    } catch {
      if (isAlive()) message.error(tRef.current("chat.roster.teamLoadFailed"));
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    void loadTemplates(() => alive).finally(() => {
      if (alive) setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, [loadTemplates, open]);

  useEffect(() => {
    if (!open) {
      composeAbort.current?.abort();
      setDraft(null);
      setText("");
      setRefining(false);
      setComposing(false);
      setSavingName(null);
      editedRef.current = false;
    }
  }, [open]);

  const descOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of labels) {
      const value = (item.description?.zh || "").trim();
      if (value) map.set(item.id, value.slice(0, 60));
    }
    return (slug: string) => map.get(slug) ?? "";
  }, [labels]);

  const nameOf = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of labels) map.set(item.id, item.label?.zh || item.id);
    return (slug: string) => map.get(slug) ?? slug;
  }, [labels]);

  const markEdited = () => {
    editedRef.current = true;
  };

  const openTemplate = (template: TeamTemplate) => {
    editedRef.current = false;
    // The leader is part of the team, not a separate seat: a draft where the
    // leader is missing from the list has nobody to mark as 主理人 and no one
    // to trust with the verdict.
    const slugs = Array.from(
      new Set([template.leader_slug, ...template.member_slugs].filter(Boolean)),
    );
    const roles: ComposedRole[] = slugs.map((slug) => {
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
      opening: template.opening || "",
      templateId: template.id,
      candidates: labels.map((item) => ({
        slug: item.id,
        label: item.label?.zh || item.id,
        scene: "",
      })),
    });
  };

  const openSaved = (template: SavedTeamTemplate) => {
    editedRef.current = false;
    setDraft({
      key: template.template_id,
      title: template.name,
      reason: template.reason,
      roles: toDraftRoles(template.roles),
      leader: template.roles[0]?.slug,
      candidates: labels.map((item) => ({
        slug: item.id,
        label: item.label?.zh || item.id,
        scene: "",
      })),
    });
  };

  const composeDraft = () => {
    const query = text.trim();
    if (!query) return;
    composeAbort.current?.abort();
    setComposing(true);
    setRefining(true);
    setSearching(composeMode === "smart");
    editedRef.current = false;
    const controller = teamTemplatesApi.composeStream(query, agentId, {
      onSearching: () => setSearching(true),
      onDraft: (result) => {
        setComposing(false);
        setDraft({
          key: `compose:${result.intent_id ?? "none"}`,
          title: result.label ?? t("chat.roster.teamDraftTitle"),
          reason: result.reason ?? "",
          roles: toDraftRoles(result.roles),
          leader: result.leader ?? result.roles[0]?.slug,
          kind: result.kind,
          source: result.composed_by,
          candidates: result.candidates,
        });
      },
      onRefined: (result) => {
        if (editedRef.current) return;
        setDraft({
          key: `compose:${result.intent_id ?? "none"}`,
          title: result.label ?? t("chat.roster.teamDraftTitle"),
          reason: result.reason ?? "",
          roles: toDraftRoles(result.roles),
          leader: result.leader ?? result.roles[0]?.slug,
          kind: result.kind,
          source: result.composed_by,
          candidates: result.candidates,
        });
      },
      onDone: () => {
        setComposing(false);
        setRefining(false);
        setSearching(false);
      },
    }, composeMode);
    composeAbort.current = controller;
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
    markEdited();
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
    markEdited();
    setDraft((prev) => {
      if (!prev || prev.roles.length <= 2) return prev;
      const roles = prev.roles.filter((_, i) => i !== index);
      const leader = roles.some((role) => role.slug === prev.leader)
        ? prev.leader
        : roles[0]?.slug;
      return { ...prev, roles, leader };
    });
  };

  const moveRole = (index: number, delta: number) => {
    markEdited();
    setDraft((prev) => {
      if (!prev) return prev;
      const target = index + delta;
      if (target < 0 || target >= prev.roles.length) return prev;
      const roles = [...prev.roles];
      const [moved] = roles.splice(index, 1);
      roles.splice(target, 0, moved);
      return { ...prev, roles };
    });
  };

  const addRole = (slug: string) => {
    markEdited();
    setDraft((prev) => {
      if (!prev || prev.roles.length >= 6) return prev;
      if (prev.roles.some((role) => role.slug === slug)) return prev;
      return {
        ...prev,
        roles: [...prev.roles, { slug, label: labelOf(slug), duty: "", handoff: "", why: "" }],
      };
    });
  };

  const saveTemplate = async (name: string) => {
    if (!draft) return;
    const title = name.trim();
    if (!title) return;
    try {
      const stored = await myTeamTemplatesApi.save({
        name: title,
        reason: draft.reason,
        roles: draft.roles,
      });
      setSaved((prev) => [stored, ...prev.filter((item) => item.template_id !== stored.template_id)]);
      setSavingName(null);
      message.success(t("chat.roster.teamSaved", { name: stored.name }));
    } catch {
      message.error(t("chat.roster.teamSaveFailed"));
    }
  };

  const deleteTemplate = async (templateId: string) => {
    try {
      await myTeamTemplatesApi.remove(templateId);
      setSaved((prev) => prev.filter((item) => item.template_id !== templateId));
    } catch {
      message.error(t("chat.roster.teamDeleteFailed"));
    }
  };

  const confirm = async () => {
    if (!draft || draft.roles.length === 0) return;
    // The roster lives on a thread. In a brand-new chat there is no id yet, and
    // returning silently is what made the button look dead.
    if (!threadId) {
      message.info(t("chat.roster.teamNeedThread"));
      return;
    }
    setConfirming(true);
    setPhase("preparing");
    try {
      const settled = await Promise.allSettled(
        draft.roles.map((role) => expertAgentApi.ensure(role.slug, role.label)),
      );
      // Keep each role with its own agent: a role that failed to prepare must
      // not shift the others, or the plan would point at the wrong member.
      const prepared = settled
        .map((item, index) =>
          item.status === "fulfilled"
            ? { role: draft.roles[index], agent: item.value }
            : null,
        )
        .filter(
          (item): item is { role: ComposedRole; agent: { agent_id: string; name: string } } =>
            item !== null,
        );
      const resolved = prepared.map((item) => item.agent);
      if (resolved.length === 0) {
        message.error(t("chat.roster.teamSummonFailed"));
        return;
      }
      const missing = settled.length - resolved.length;
      if (missing > 0) {
        // Say who could not be prepared, but bring the rest of the team in.
        message.warning(t("chat.roster.teamPartialFailed", { count: missing }));
      }
      const agentIds = Array.from(new Set(resolved.map((item) => item.agent_id)));
      setPhase("summoning");
      const result = await threadMembersApi.summonBatch(
        threadId,
        agentIds,
        draft.templateId
          ? buildPlan(prepared, draft.templateId, draft.leader)
          : undefined,
      );
      const names: Record<string, string> = {};
      for (const item of resolved) names[item.agent_id] = item.name;
      onSummoned([...result.added, ...result.skipped], names);
      // Leave the user with the brief instead of an empty box: the template
      // already knows what this team is for.
      if (draft.opening) requestComposerPrefill(draft.opening);
      if (result.failed.length) {
        message.warning(t("chat.roster.teamPartialFailed", { count: result.failed.length }));
      } else if (result.added.length === 0) {
        // Saying "召唤了 3 位" when all three were already there reads like a
        // no-op the user cannot explain.
        message.info(t("chat.roster.allSummoned"));
      } else {
        message.success(t("chat.roster.teamSummoned", { count: result.added.length }));
      }
      onClose();
    } catch {
      message.error(t("chat.roster.teamSummonFailed"));
    } finally {
      setConfirming(false);
      setPhase("idle");
    }
  };

  const reorderButtons = (index: number, total: number) => (
    <span style={{ display: "inline-flex", gap: 2 }}>
      <button
        type="button"
        aria-label={t("chat.roster.teamMoveUp")}
        data-action="move-up"
        disabled={index === 0}
        onClick={() => moveRole(index, -1)}
        style={{
          display: "inline-flex",
          padding: 2,
          border: "none",
          background: "transparent",
          color: "var(--fn-text-tertiary)",
          cursor: index === 0 ? "default" : "pointer",
          opacity: index === 0 ? 0.3 : 1,
        }}
      >
        <ArrowUp size={12} />
      </button>
      <button
        type="button"
        aria-label={t("chat.roster.teamMoveDown")}
        data-action="move-down"
        disabled={index === total - 1}
        onClick={() => moveRole(index, 1)}
        style={{
          display: "inline-flex",
          padding: 2,
          border: "none",
          background: "transparent",
          color: "var(--fn-text-tertiary)",
          cursor: index === total - 1 ? "default" : "pointer",
          opacity: index === total - 1 ? 0.3 : 1,
        }}
      >
        <ArrowDown size={12} />
      </button>
    </span>
  );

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
                data-role-slug={role.slug}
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
                      onClick={() => {
                        markEdited();
                        setDraft((prev) => (prev ? { ...prev, leader: role.slug } : prev));
                      }}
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
                  <span style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8 }}>
                    {reorderButtons(index, draft.roles.length)}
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
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            {searching ? (
              <span
                style={{
                  color: "var(--fn-text-tertiary)",
                  fontSize: 11,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                <Spin size="small" />
                {t("chat.roster.teamSearching")}
              </span>
            ) : draft.source ? (
              <span style={{ color: "var(--fn-text-tertiary)", fontSize: 11 }}>
                {draft.kind === "library"
                  ? t("chat.roster.teamByLibrary")
                  : draft.source === "ai"
                    ? t("chat.roster.teamByAi")
                    : refining
                      ? t("chat.roster.teamRefining")
                      : t("chat.roster.teamByRules")}
              </span>
            ) : null}
            {savingName === null ? (
              <button
                type="button"
                onClick={() => setSavingName(draft.title)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 4,
                  padding: 0,
                  border: "none",
                  background: "transparent",
                  color: "var(--fn-color-brand)",
                  fontSize: 11,
                  cursor: "pointer",
                }}
              >
                <Save size={12} />
                {t("chat.roster.teamSaveAs")}
              </button>
            ) : (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Input
                  size="small"
                  autoFocus
                  value={savingName}
                  maxLength={40}
                  style={{ width: 160 }}
                  placeholder={t("chat.roster.teamSaveName")}
                  onChange={(event) => setSavingName(event.target.value)}
                  onPressEnter={() => void saveTemplate(savingName)}
                />
                <Button size="small" type="primary" onClick={() => void saveTemplate(savingName)}>
                  {t("chat.roster.teamSaveConfirm")}
                </Button>
                <Button size="small" onClick={() => setSavingName(null)}>
                  {t("chat.roster.teamSaveCancel")}
                </Button>
              </span>
            )}
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <Button onClick={() => setDraft(null)} disabled={confirming}>
              {t("chat.roster.teamBack")}
            </Button>
            <Button
              type="primary"
              loading={confirming}
              disabled={confirming}
              onClick={() => void confirm()}
              title={!threadId ? t("chat.roster.teamNeedThread") : undefined}
            >
              {confirming
                ? phase === "preparing"
                  ? t("chat.roster.teamPreparing")
                  : t("chat.roster.teamSummoning")
                : t("chat.roster.teamConfirm")}
            </Button>
          </div>
        </div>
      ) : loading ? (
        <div style={{ padding: 40, textAlign: "center" }}>
          <Spin />
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {/* The two ways to get a team, and the price of each. The keyword
              table is instant but only knows eleven intents; the smart mode
              searches the whole library and costs a model call. The user
              picks, so the slow one is never sprung on them. */}
          <div
            role="radiogroup"
            aria-label={t("chat.roster.teamModeLabel")}
            style={{
              display: "inline-flex",
              alignSelf: "flex-start",
              gap: 2,
              padding: 3,
              borderRadius: 8,
              background: "var(--fn-bg-secondary)",
              border: "1px solid var(--fn-border-secondary)",
            }}
          >
            {MODES.map((mode) => {
              const active = composeMode === mode.id;
              return (
                <button
                  key={mode.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  data-mode={mode.id}
                  onClick={() => setComposeMode(mode.id)}
                  title={t(mode.hint)}
                  style={{
                    padding: "5px 12px",
                    border: "none",
                    borderRadius: 6,
                    cursor: "pointer",
                    fontSize: 13,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    background: active ? "var(--fn-bg-primary)" : "transparent",
                    color: active
                      ? "var(--fn-text-primary)"
                      : "var(--fn-text-secondary)",
                    boxShadow: active ? "0 1px 2px rgba(16, 24, 40, 0.08)" : "none",
                    fontWeight: active ? 600 : 400,
                  }}
                >
                  {active ? <Check size={13} /> : null}
                  {t(mode.label)}
                </button>
              );
            })}
          </div>
          <div
            style={{
              fontSize: 12,
              color: "var(--fn-text-secondary)",
              marginTop: -4,
            }}
          >
            {t(composeMode === "smart" ? "chat.roster.teamSmartHint" : "chat.roster.teamIntentHint")}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <Input
              value={text}
              onChange={(event) => setText(event.target.value)}
              onPressEnter={() => composeDraft()}
              placeholder={t(
                composeMode === "smart"
                  ? "chat.roster.teamComposePlaceholderSmart"
                  : "chat.roster.teamComposePlaceholder",
              )}
              maxLength={200}
            />
            <Button loading={composing} onClick={() => composeDraft()}>
              {t("chat.roster.teamComposeBtn")}
            </Button>
          </div>
          {saved.length ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div
                style={{
                  color: "var(--fn-text-secondary)",
                  fontSize: 12,
                  fontWeight: 500,
                }}
              >
                {t("chat.roster.teamMyTemplates")}
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {saved.map((item) => (
                  <span
                    key={item.template_id}
                    data-saved-template={item.template_id}
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 6,
                      padding: "5px 10px",
                      border: "1px solid var(--fn-border-secondary)",
                      borderRadius: 999,
                      background: "var(--fn-bg-primary)",
                      fontSize: 12,
                      boxShadow: "0 1px 2px rgba(16, 24, 40, 0.06)",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => openSaved(item)}
                      style={{
                        padding: 0,
                        border: "none",
                        background: "transparent",
                        fontSize: 12,
                        cursor: "pointer",
                      }}
                    >
                      {item.name}
                      <span style={{ color: "var(--fn-text-tertiary)" }}>{` · ${item.size}`}</span>
                    </button>
                    <button
                      type="button"
                      aria-label={t("chat.roster.teamDeleteTemplate")}
                      title={t("chat.roster.teamDeleteTemplate")}
                      onClick={() => void deleteTemplate(item.template_id)}
                      style={{
                        display: "inline-flex",
                        padding: 2,
                        marginRight: -2,
                        border: "none",
                        borderRadius: 999,
                        background: "transparent",
                        color: "var(--fn-text-tertiary)",
                        cursor: "pointer",
                      }}
                    >
                      <Trash2 size={12} />
                    </button>
                  </span>
                ))}
              </div>
            </div>
          ) : null}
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
                    ·{" "}
                    {new Set([template.leader_slug, ...template.member_slugs]).size}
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
