import { request, getAuthToken } from "../request";
import { getApiUrl } from "../config";

export interface TemplateLabel {
  zh: string;
  en?: string;
}

export interface TeamTemplate {
  id: string;
  label: TemplateLabel;
  scene: string;
  leader_slug: string;
  member_slugs: string[];
  handoffs: { from: string; to: string; artifact: string }[];
  cost_tier: string;
  source: string;
  /** Ready-to-send brief for this team; empty when the template has none. */
  opening?: string;
}

export interface ComposedRole {
  slug: string;
  label: string;
  duty: string;
  handoff: string;
  /** Why this role is needed; present when the lead's model composed the team. */
  why?: string;
  /** Swappable roles, same scene first. */
  alternatives?: string[];
  /** Who receives this role's output. */
  handoff_to?: string;
}

export interface ExpertCandidate {
  slug: string;
  label: string;
  scene: string;
  description?: string;
}

export type ComposeMode = "intent" | "smart";

export interface ComposeDraft {
  kind: "intent" | "division" | "none" | "library" | "fallback";
  intent_id?: string;
  label?: string;
  reason?: string;
  roles: ComposedRole[];
  size: number;
  /** The member who chairs the team; empty means the first in the order. */
  leader?: string;
  /** ai: the lead's model chose; rules: the keyword table matched. */
  composed_by?: "ai" | "rules";
  candidates?: ExpertCandidate[];
  /** How many roles the library holds, in the smart mode. */
  library_total?: number;
}

export interface ExpertLabel {
  id: string;
  label: TemplateLabel;
  description?: TemplateLabel;
  icon_name?: string;
  color?: string;
}

export const teamTemplatesApi = {
  list: () => request<{ templates: TeamTemplate[] }>("/teams/templates"),
  compose: (text: string, agentId?: string | null, mode: ComposeMode = "intent") =>
    request<ComposeDraft>("/teams/compose", {
      method: "POST",
      body: JSON.stringify({
        text,
        ...(agentId ? { agent_id: agentId } : {}),
        mode,
      }),
    }),
  /**
   * Rules draft first, model draft second.
   *
   * The keyword draft lands in milliseconds, so the card is editable while the
   * lead's model is still thinking. `onRefined` only fires when the model
   * produced something usable; a slow or failed model leaves the first draft.
   */
  composeStream: (
    text: string,
    agentId: string | null | undefined,
    handlers: {
      onDraft: (draft: ComposeDraft) => void;
      onRefined?: (draft: ComposeDraft) => void;
      /** The smart mode is searching the library; say so. */
      onSearching?: () => void;
      onDone?: (meta: { refined: boolean }) => void;
    },
    mode: ComposeMode = "intent",
  ): AbortController => {
    const controller = new AbortController();
    const token = getAuthToken();
    let settled = false;
    const finish = (refined: boolean) => {
      if (settled) return;
      settled = true;
      handlers.onDone?.({ refined });
    };
    void fetch(getApiUrl("/teams/compose/stream"), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        text,
        ...(agentId ? { agent_id: agentId } : {}),
        mode,
      }),
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok || !res.body) {
          finish(false);
          return;
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let refined = false;
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split("\n\n");
          buffer = parts.pop() ?? "";
          for (const part of parts) {
            const event = /^event: (.+)$/m.exec(part)?.[1]?.trim() ?? "message";
            const raw = /^data: (.+)$/m.exec(part)?.[1]?.trim();
            if (!raw) continue;
            let payload: unknown;
            try {
              payload = JSON.parse(raw);
            } catch {
              continue;
            }
            if (event === "draft") {
              handlers.onDraft(payload as ComposeDraft);
            } else if (event === "searching") {
              handlers.onSearching?.();
            } else if (event === "refined") {
              refined = true;
              handlers.onRefined?.(payload as ComposeDraft);
            } else if (event === "done") {
              finish(refined);
              return;
            }
          }
        }
        finish(refined);
      })
      .catch((err: unknown) => {
        if ((err as Error).name !== "AbortError") finish(false);
      });
    return controller;
  },
};

export interface SavedTeamTemplate {
  template_id: string;
  name: string;
  reason: string;
  roles: ComposedRole[];
  size: number;
  created_at: number;
  updated_at: number;
}

export const myTeamTemplatesApi = {
  list: () => request<{ templates: SavedTeamTemplate[] }>("/teams/my-templates"),
  save: (body: { name: string; reason?: string; roles: SavedTeamTemplate["roles"] }) =>
    request<SavedTeamTemplate>("/teams/my-templates", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  remove: (templateId: string) =>
    request<void>(`/teams/my-templates/${encodeURIComponent(templateId)}`, {
      method: "DELETE",
    }),
};

export const expertLabelsApi = {
  list: async (): Promise<ExpertLabel[]> => {
    const raw = await request<ExpertLabel[] | { experts: ExpertLabel[] }>("/experts");
    return Array.isArray(raw) ? raw : (raw.experts ?? []);
  },
};

export const expertAgentApi = {
  /**
   * Make sure one role exists as an agent.
   *
   * A bundled expert is addressed by its slug; a library role by its
   * ``department/slug`` entry id. The slash is what tells them apart, and the
   * library has no separate "ensure" endpoint, so it goes through the same
   * create call the drawer uses.
   */
  ensure: (slug: string, name?: string) =>
    request<{ agent_id: string; name: string; reused?: boolean }>(
      slug.includes("/")
        ? `/agents/from-library/${encodeURIComponent(slug)}`
        : `/agents/from-expert/${encodeURIComponent(slug)}`,
      { method: "POST", body: JSON.stringify(name ? { name } : {}) },
    ),
};
