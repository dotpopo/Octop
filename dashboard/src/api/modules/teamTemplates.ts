import { request } from "../request";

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
}

export interface ComposedRole {
  slug: string;
  label: string;
  duty: string;
  handoff: string;
}

export interface ComposeDraft {
  kind: "intent" | "division" | "none";
  intent_id?: string;
  label?: string;
  reason?: string;
  roles: ComposedRole[];
  size: number;
}

export interface ExpertLabel {
  id: string;
  label: TemplateLabel;
  icon_name?: string;
  color?: string;
}

export const teamTemplatesApi = {
  list: () => request<{ templates: TeamTemplate[] }>("/teams/templates"),
  compose: (text: string) =>
    request<ComposeDraft>("/teams/compose", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
};

export const expertLabelsApi = {
  list: async (): Promise<ExpertLabel[]> => {
    const raw = await request<ExpertLabel[] | { experts: ExpertLabel[] }>("/experts");
    return Array.isArray(raw) ? raw : (raw.experts ?? []);
  },
};

export const expertAgentApi = {
  ensure: (slug: string, name?: string) =>
    request<{ agent_id: string; name: string; reused?: boolean }>(
      `/agents/from-expert/${encodeURIComponent(slug)}`,
      { method: "POST", body: JSON.stringify(name ? { name } : {}) },
    ),
};
