import { request } from "../request";

export interface LocalizedPair {
  zh: string;
  en: string;
}

export interface LibraryEntry {
  entry_id: string;
  department_key: string;
  department: LocalizedPair;
  slug: string;
  label: LocalizedPair;
  summary: LocalizedPair;
  emoji: string;
}

export interface LibraryDetail extends LibraryEntry {
  body: string;
  file_contents: { name: string; content: string }[];
  welcome_message: LocalizedPair;
  quick_prompts: unknown[];
}

export interface LibraryDepartment {
  key: string;
  label: LocalizedPair;
  total: number;
}

export interface LibraryPage {
  items: LibraryEntry[];
  total: number;
  limit: number;
  offset: number;
}

export const expertLibraryApi = {
  search: (params: { q?: string; department?: string; limit?: number; offset?: number }) => {
    const query = new URLSearchParams();
    if (params.q) query.set("q", params.q);
    if (params.department) query.set("department", params.department);
    query.set("limit", String(params.limit ?? 24));
    query.set("offset", String(params.offset ?? 0));
    return request<LibraryPage>(`/experts/library?${query.toString()}`);
  },
  departments: () =>
    request<{ departments: LibraryDepartment[] }>("/experts/library/departments"),
  detail: (entryId: string) =>
    request<LibraryDetail>(`/experts/library/${entryId.split("/").map(encodeURIComponent).join("/")}`),
  create: (entryId: string, body: Record<string, unknown>) =>
    request<{ agent_id: string; name: string; reused?: boolean }>(
      `/agents/from-library/${entryId.split("/").map(encodeURIComponent).join("/")}`,
      { method: "POST", body: JSON.stringify(body) },
    ),
};
