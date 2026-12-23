import { request } from "../request";

export interface RemoteBrowserBookmark {
  url: string;
  title: string;
}

export interface SidebarNavGroupPref {
  id: string;
  name?: string | null;
}

export interface SidebarNavItemPref {
  key: string;
  group?: string | null;
  hidden?: boolean;
}

export interface SidebarNavLayoutPref {
  groups: SidebarNavGroupPref[];
  items: SidebarNavItemPref[];
}

export interface UserPreferences {
  locale: string;
  remote_browser_bookmarks: RemoteBrowserBookmark[];
  preferred_model: string | null;
  /** The model that answers a selection explanation. */
  explain_model: string | null;
  /** The connector that answers a selection explanation. Exclusive with explain_model. */
  explain_connector: string | null;
  /** Thinking budget for selection explanations: `off` or `low`. */
  explain_reasoning: "off" | "low";
  model_reasoning: Record<
    string,
    { mode: "auto" | "enabled" | "disabled"; effort?: string | null }
  >;
  sidebar_nav?: SidebarNavLayoutPref | null;
  /** True once the user finished or skipped the welcome guide. */
  onboarding_completed?: boolean;
}

export type PatchPreferencesBody = {
  locale?: string;
  remote_browser_bookmarks?: RemoteBrowserBookmark[];
  preferred_model?: string | null;
  explain_model?: string | null;
  explain_connector?: string | null;
  explain_reasoning?: "off" | "low" | null;
  model_reasoning?: UserPreferences["model_reasoning"];
  sidebar_nav?: SidebarNavLayoutPref | null;
  onboarding_completed?: boolean;
};

export const preferencesApi = {
  get: () => request<UserPreferences>("/preferences"),

  patch: (body: PatchPreferencesBody) =>
    request<UserPreferences>("/preferences", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  setLocale: (locale: string) =>
    request<UserPreferences>("/preferences", {
      method: "PATCH",
      body: JSON.stringify({ locale }),
    }),
};
