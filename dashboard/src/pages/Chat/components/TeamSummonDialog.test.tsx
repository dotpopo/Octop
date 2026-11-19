import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";

const h = vi.hoisted(() => {
  const templates = [
    {
      id: "arch-review",
      label: { zh: "技术方案评审", en: "Architecture review" },
      scene: "定架构",
      opening: "评审这套架构，先找坑。",
      leader_slug: "software-architect",
      member_slugs: ["software-architect", "frontend-developer", "security-engineer"],
      handoffs: [
        { from: "software-architect", to: "frontend-developer", artifact: "边界" },
        { from: "frontend-developer", to: "security-engineer", artifact: "攻击面" },
      ],
      cost_tier: "2",
      source: "test",
    },
    {
      id: "leader-only",
      label: { zh: "只有主理人", en: "Leader only" },
      scene: "s",
      leader_slug: "software-architect",
      member_slugs: ["frontend-developer", "security-engineer"],
      handoffs: [],
      cost_tier: "1",
      source: "test",
    },
  ];
  const labels = [
    { id: "software-architect", label: { zh: "架构师" } },
    { id: "frontend-developer", label: { zh: "前端" } },
    { id: "security-engineer", label: { zh: "安全" } },
  ];
  return {
    templates,
    labels,
    saveTemplate: vi.fn(),
    ensure: vi.fn(),
    toast: { success: vi.fn(), warning: vi.fn(), info: vi.fn(), error: vi.fn() },
    listMine: vi.fn(() => Promise.resolve({ templates: [] })),
    removeTemplate: vi.fn(),
    summonBatch: vi.fn(),
    composeStream: vi.fn(),
  };
});

vi.mock("../../../api/modules/teamTemplates", () => ({
  teamTemplatesApi: {
    list: () => Promise.resolve({ templates: h.templates }),
    compose: vi.fn(),
    composeStream: (...args: unknown[]) => h.composeStream(...args),
  },
  myTeamTemplatesApi: {
    list: () => h.listMine(),
    save: (...args: unknown[]) => h.saveTemplate(...args),
    remove: (...args: unknown[]) => h.removeTemplate(...args),
  },
  expertLabelsApi: {
    list: () => Promise.resolve(h.labels),
  },
  expertAgentApi: {
    ensure: (...args: unknown[]) => h.ensure(...args),
  },
}));

vi.mock("@/utils/antdMessage", () => ({
  message: {
    success: (...args: unknown[]) => h.toast.success(...args),
    warning: (...args: unknown[]) => h.toast.warning(...args),
    info: (...args: unknown[]) => h.toast.info(...args),
    error: (...args: unknown[]) => h.toast.error(...args),
  },
}));

vi.mock("../../../api/modules/threadMembers", () => ({
  threadMembersApi: {
    summonBatch: (...args: unknown[]) => h.summonBatch(...args),
  },
}));

vi.mock("react-i18next", () => ({
  // The global setup mock returns the key; these assertions are about copy the
  // user reads, so resolve the handful of strings this dialog uses.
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
        "chat.roster.teamLeader": "主理人",
        "chat.roster.teamModeIntent": "意图配对",
        "chat.roster.teamModeSmart": "智能组队",
        "chat.roster.teamSmartHint": "翻遍 300+ 位专家库，让模型挑人并说明理由；慢一点，但找得到对的人。",
        "chat.roster.teamIntentHint": "按关键词立刻配对，认识常见需求；匹配不上时给你通用搭档。",
        "chat.roster.teamSaveAs": "存为模板",
        "chat.roster.teamSaveName": "给模板起个名",
        "chat.roster.teamSaveConfirm": "保存",
        "chat.roster.teamSaveCancel": "取消",
        "chat.roster.teamMyTemplates": "我的模板",
        "chat.roster.teamMoveUp": "上移",
        "chat.roster.teamMoveDown": "下移",
        "chat.roster.teamCost": "{{count}} 位专家",
        "chat.roster.teamSaved": "已保存「{{name}}」",
        "chat.roster.teamMakeLeader": "设为主理人",
        "chat.roster.teamAdd": "加人",
        "chat.roster.teamBack": "返回",
        "chat.roster.teamConfirm": "召唤这个团",
        "chat.roster.teamTitle": "组队",
        "chat.roster.teamComposePlaceholder": "说一句",
        "chat.roster.teamComposeBtn": "组队",
      };
      const template = copy[key] ?? key;
      if (!options) return template;
      return template.replace(/\{\{(\w+)\}\}/g, (match, name: string) =>
        name in options ? String(options[name]) : match,
      );
    },
    i18n: { language: "zh" },
  }),
}));

import TeamSummonDialog from "./TeamSummonDialog";

function roleOrder(): string[] {
  return Array.from(document.querySelectorAll("[data-role-slug]")).map(
    (node) => node.getAttribute("data-role-slug") ?? "",
  );
}

async function openDraft() {
  render(
    <TeamSummonDialog
      open
      threadId="thr_1"
      agentId="agt_host"
      onClose={() => {}}
      onSummoned={() => {}}
    />,
  );
  const card = await screen.findByText("技术方案评审");
  await act(async () => {
    fireEvent.click(card);
  });
  await waitFor(() => {
    expect(roleOrder()).toEqual(["software-architect", "frontend-developer", "security-engineer"]);
  });
}

describe("TeamSummonDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    h.listMine.mockResolvedValue({ templates: [] });
    h.saveTemplate.mockResolvedValue({
      template_id: "utpl_1",
      name: "我的评审团",
      reason: "定架构",
      roles: [],
      size: 3,
      created_at: 1,
      updated_at: 1,
    });
  });

  it("moves a role down without touching the leader", async () => {
    await openDraft();
    const buttons = document.querySelectorAll('[data-role-slug="software-architect"] [data-action="move-down"]');
    expect(buttons).toHaveLength(1);
    await act(async () => {
      fireEvent.click(buttons[0]);
    });
    expect(roleOrder()).toEqual(["frontend-developer", "software-architect", "security-engineer"]);
    // Reordering is about speaking order, not about who leads.
    expect(screen.getAllByText("主理人").length).toBeGreaterThan(0);
  });

  it("puts a leader who is not in the member list into the draft", async () => {
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const card = await screen.findByText("只有主理人");
    await act(async () => {
      fireEvent.click(card);
    });
    await waitFor(() => {
      expect(roleOrder()).toEqual([
        "software-architect",
        "frontend-developer",
        "security-engineer",
      ]);
    });
    expect(screen.getAllByText("主理人").length).toBeGreaterThan(0);
  });

  it("offers both ways to build a team, and says what each costs", async () => {
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    await waitFor(() => {
      expect(document.querySelector('[data-mode="intent"]')).not.toBeNull();
    });
    expect(document.querySelector('[data-mode="smart"]')).not.toBeNull();
    // The fast path says what it knows.
    expect(screen.getByText(/关键词/)).toBeTruthy();
    // The slow path has to say it is slow, and that it searches more.
    await act(async () => {
      fireEvent.click(document.querySelector('[data-mode="smart"]') as HTMLElement);
    });
    expect(screen.getByText(/300\+/)).toBeTruthy();
  });

  it("composes in the smart mode only when the user picked it", async () => {
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    await waitFor(() => {
      expect(document.querySelector('[data-mode="smart"]')).not.toBeNull();
    });
    const input = document.querySelector(".ant-modal input") as HTMLInputElement;
    await act(async () => {
      fireEvent.change(input, { target: { value: "做个爬虫" } });
    });
    await act(async () => {
      fireEvent.click(document.querySelector('[data-mode="smart"]') as HTMLElement);
    });
    await act(async () => {
      fireEvent.click(
        Array.from(document.querySelectorAll("button")).find(
          (b) => (b.textContent || "").replace(/\s/g, "") === "组队",
        ) as HTMLElement,
      );
    });
    await waitFor(() => {
      expect(h.composeStream).toHaveBeenCalled();
    });
    const args = h.composeStream.mock.calls[0] as unknown[];
    expect(args[3]).toBe("smart");
  });

  it("keeps the first role pinned at the top", async () => {
    await openDraft();
    const up = document.querySelectorAll(
      '[data-role-slug="software-architect"] [data-action="move-up"]',
    );
    expect((up[0] as HTMLButtonElement).disabled).toBe(true);
  });

  it("saves the edited draft as a template", async () => {
    await openDraft();
    await act(async () => {
      fireEvent.click(screen.getByText("存为模板"));
    });
    const input = screen.getByPlaceholderText("给模板起个名");
    await act(async () => {
      fireEvent.change(input, { target: { value: "我的评审团" } });
    });
    await act(async () => {
      // antd inserts a space between two CJK glyphs ("保 存").
      fireEvent.click(screen.getByRole("button", { name: /保\s*存/ }));
    });
    await waitFor(() => expect(h.saveTemplate).toHaveBeenCalledTimes(1));
    const payload = h.saveTemplate.mock.calls[0][0] as {
      name: string;
      roles: { slug: string }[];
    };
    expect(payload.name).toBe("我的评审团");
    expect(payload.roles.map((role) => role.slug)).toEqual([
      "software-architect",
      "frontend-developer",
      "security-engineer",
    ]);
  });

  it("disables confirm and explains why when the chat has no thread yet", async () => {
    render(
      <TeamSummonDialog
        open
        threadId={null}
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const card = await screen.findByText("技术方案评审");
    await act(async () => {
      fireEvent.click(card);
    });
    const confirm = await screen.findByRole("button", { name: /召唤这个团/ });
    await act(async () => {
      fireEvent.click(confirm);
    });
    expect(h.toast.info).toHaveBeenCalledWith("chat.roster.teamNeedThread");
    expect(h.ensure).not.toHaveBeenCalled();
    expect(h.summonBatch).not.toHaveBeenCalled();
  });

  it("shows progress on the button while summoning", async () => {
    h.ensure.mockImplementation((slug: string) =>
      Promise.resolve({ agent_id: `agt_${slug}`, name: slug }),
    );
    let release: (value: unknown) => void = () => {};
    h.summonBatch.mockImplementation(
      () =>
        new Promise((resolve) => {
          release = resolve;
        }),
    );
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const card = await screen.findByText("技术方案评审");
    await act(async () => {
      fireEvent.click(card);
    });
    const confirm = await screen.findByRole("button", { name: /召唤这个团/ });
    await act(async () => {
      fireEvent.click(confirm);
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /chat\.roster\.teamSummoning/ })).toBeTruthy(),
    );
    await act(async () => {
      release({ added: [{ agent_id: "agt_a" }], skipped: [], failed: [] });
    });
  });

  it("leaves the template brief in the composer after summoning", async () => {
    h.ensure.mockImplementation((slug: string) =>
      Promise.resolve({ agent_id: `agt_${slug}`, name: slug }),
    );
    h.summonBatch.mockResolvedValue({
      added: [{ agent_id: "agt_a" }],
      skipped: [],
      failed: [],
    });
    const seen: string[] = [];
    const onPrefill = (event: Event) => {
      seen.push((event as CustomEvent<{ text: string }>).detail.text);
    };
    window.addEventListener("octop:composer-prefill", onPrefill);
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const card = await screen.findByText("技术方案评审");
    await act(async () => {
      fireEvent.click(card);
    });
    const confirm = await screen.findByRole("button", { name: /召唤这个团/ });
    await act(async () => {
      fireEvent.click(confirm);
    });
    window.removeEventListener("octop:composer-prefill", onPrefill);
    expect(seen).toEqual(["评审这套架构，先找坑。"]);
  });

  it("says so when every expert was already in the room", async () => {
    h.ensure.mockImplementation((slug: string) =>
      Promise.resolve({ agent_id: `agt_${slug}`, name: slug }),
    );
    h.summonBatch.mockResolvedValue({
      added: [],
      skipped: [{ agent_id: "agt_a" }, { agent_id: "agt_b" }],
      failed: [],
    });
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const card = await screen.findByText("技术方案评审");
    await act(async () => {
      fireEvent.click(card);
    });
    const confirm = await screen.findByRole("button", { name: /召唤这个团/ });
    await act(async () => {
      fireEvent.click(confirm);
    });
    await waitFor(() => expect(h.toast.info).toHaveBeenCalled());
    expect(h.toast.success).not.toHaveBeenCalled();
  });

  it("lists saved templates and opens one", async () => {
    h.listMine.mockResolvedValue({
      templates: [
        {
          template_id: "utpl_9",
          name: "季度复盘团",
          reason: "看数据",
          roles: [
            { slug: "security-engineer", label: "安全", duty: "", handoff: "", why: "" },
            { slug: "frontend-developer", label: "前端", duty: "", handoff: "", why: "" },
          ],
          size: 2,
          created_at: 1,
          updated_at: 1,
        },
      ],
    });
    render(
      <TeamSummonDialog
        open
        threadId="thr_1"
        agentId="agt_host"
        onClose={() => {}}
        onSummoned={() => {}}
      />,
    );
    const chip = await screen.findByText("季度复盘团");
    expect(screen.getByText("我的模板")).toBeTruthy();
    await act(async () => {
      fireEvent.click(chip);
    });
    await waitFor(() => {
      expect(roleOrder()).toEqual(["security-engineer", "frontend-developer"]);
    });
  });
});
