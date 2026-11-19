import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const h = vi.hoisted(() => ({
  search: vi.fn(),
  departments: vi.fn(),
  navigate: vi.fn(),
  agents: [] as { agent_id: string; template_name: string | null }[],
}));

vi.mock("../../../api/modules/expertLibrary", () => ({
  expertLibraryApi: {
    search: (...args: unknown[]) => h.search(...args),
    departments: () => h.departments(),
    detail: vi.fn(),
    create: vi.fn(),
  },
}));

vi.mock("../../../context/AgentContext", () => ({
  useAgent: () => ({ agents: h.agents }),
}));

vi.mock("react-router-dom", () => ({
  useNavigate: () => h.navigate,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    i18n: {
      language: "zh",
      changeLanguage: () => Promise.resolve(),
      // antd's locale-aware pieces ask whether a key exists before falling
      // back; the real i18next has this.
      exists: (key: string) => Boolean(key),
      t: (key: string, fallback?: string) => fallback ?? key,
      languageExists: (key: string) => Boolean(key),
    },
    t: (key: string, options?: Record<string, unknown>) => {
      const copy: Record<string, string> = {
        "experts.library.total": "共 {{total}} 位",
        "experts.library.create": "用这位创建",
        "experts.library.openCreated": "已创建 · 打开",
        "experts.library.loadMore": "加载更多（还有 {{count}} 位）",
        "experts.library.allDepartments": "全部部门",
        "experts.library.empty": "没有匹配的角色",
        "experts.library.searchPlaceholder": "搜角色",
      };
      const template = copy[key] ?? key;
      if (!options) return template;
      return template.replace(/\{\{(\w+)\}\}/g, (match, name: string) =>
        name in options ? String(options[name]) : match,
      );
    },
  }),
}));

import ExpertLibraryTab from "./ExpertLibraryTab";

const frontend = {
  entry_id: "engineering/engineering-frontend-developer",
  department_key: "engineering",
  department: { zh: "工程", en: "Engineering" },
  slug: "engineering-frontend-developer",
  label: { zh: "前端开发者", en: "Frontend developer" },
  summary: { zh: "做页面", en: "Builds pages" },
  emoji: "💻",
};

const security = {
  ...frontend,
  entry_id: "engineering/engineering-security-engineer",
  slug: "engineering-security-engineer",
  label: { zh: "安全工程师", en: "Security engineer" },
  emoji: "🛡",
};

describe("ExpertLibraryTab", () => {
  it("offers create for a role the user does not have", async () => {
    h.agents = [];
    h.search.mockResolvedValue({ items: [frontend], total: 1, limit: 24, offset: 0 });
    h.departments.mockResolvedValue({ departments: [] });
    const onCreate = vi.fn();
    render(<ExpertLibraryTab lang="zh" onCreate={onCreate} />);

    const button = await screen.findByText("用这位创建");
    fireEvent.click(button);
    expect(onCreate).toHaveBeenCalledWith(frontend);
    expect(h.navigate).not.toHaveBeenCalled();
  });

  it("opens the existing expert instead of creating a duplicate", async () => {
    h.agents = [
      {
        agent_id: "AG1234",
        template_name: "library:engineering/engineering-frontend-developer",
      },
    ];
    h.search.mockResolvedValue({
      items: [frontend, security],
      total: 2,
      limit: 24,
      offset: 0,
    });
    h.departments.mockResolvedValue({ departments: [] });
    const onCreate = vi.fn();
    render(<ExpertLibraryTab lang="zh" onCreate={onCreate} />);

    const open = await screen.findByText("已创建 · 打开");
    fireEvent.click(open);
    expect(h.navigate).toHaveBeenCalledWith("/chat/AG1234");
    // The other row is still a plain create.
    fireEvent.click(screen.getByText("用这位创建"));
    expect(onCreate).toHaveBeenCalledWith(security);
  });

  it("asks for the next page with the remaining count", async () => {
    h.agents = [];
    h.search.mockResolvedValue({
      items: [frontend],
      total: 30,
      limit: 24,
      offset: 0,
    });
    h.departments.mockResolvedValue({ departments: [] });
    render(<ExpertLibraryTab lang="zh" onCreate={() => {}} />);

    const more = await screen.findByText("加载更多（还有 29 位）");
    fireEvent.click(more);
    // React may run the effect twice under StrictMode; what matters is that the
    // follow-up request continues from the rows already shown.
    await waitFor(() =>
      expect(h.search.mock.calls.at(-1)?.[0]).toMatchObject({ offset: 1 }),
    );
  });

  it("stops the empty state from looking like a filter bug", async () => {
    h.agents = [];
    h.search.mockResolvedValue({ items: [], total: 0, limit: 24, offset: 0 });
    h.departments.mockResolvedValue({ departments: [] });
    render(<ExpertLibraryTab lang="zh" onCreate={() => {}} />);
    expect(await screen.findByText("没有匹配的角色")).toBeTruthy();
    expect(screen.getByText("共 0 位")).toBeTruthy();
  });
});
