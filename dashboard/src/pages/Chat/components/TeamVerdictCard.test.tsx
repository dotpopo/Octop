import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const copyText = vi.hoisted(() => vi.fn().mockResolvedValue(true));
vi.mock("../../../utils/copyText", () => ({ copyText: (...args: unknown[]) => copyText(...args) }));

import TeamVerdictCard from "./TeamVerdictCard";

const SECTIONS = [
  { key: "conclusion" as const, title: "结论", body: "先补越权校验再上线。" },
  { key: "evidence" as const, title: "依据", body: "- 安全：订单详情缺少 owner 校验\n- 架构：权限判断散在三处" },
  { key: "disagreement" as const, title: "分歧", body: "无" },
  { key: "next" as const, title: "下一步", body: "补一条越权回归用例" },
];

describe("TeamVerdictCard", () => {
  it("shows the conclusion and every section", () => {
    render(<TeamVerdictCard sections={SECTIONS} speakerCount={3} />);
    expect(screen.getByText("先补越权校验再上线。")).toBeTruthy();
    for (const section of SECTIONS.slice(1)) {
      expect(screen.getByText(section.title)).toBeTruthy();
    }
    expect(screen.getByText("安全：订单详情缺少 owner 校验")).toBeTruthy();
    expect(screen.getByText("架构：权限判断散在三处")).toBeTruthy();
  });

  it("hands the next step to the composer instead of sending it", () => {
    const seen: string[] = [];
    const onPrefill = (event: Event) => {
      seen.push((event as CustomEvent<{ text: string }>).detail.text);
    };
    window.addEventListener("octop:composer-prefill", onPrefill);
    render(<TeamVerdictCard sections={SECTIONS} />);
    fireEvent.click(screen.getByRole("button", { name: /chat\.verdict\.nextAction/ }));
    window.removeEventListener("octop:composer-prefill", onPrefill);
    expect(seen).toEqual(["补一条越权回归用例"]);
  });

  it("copies the verdict as plain labelled sections", async () => {
    render(<TeamVerdictCard sections={SECTIONS} />);
    fireEvent.click(screen.getByRole("button", { name: /chat\.verdict\.copy/ }));
    await waitFor(() => expect(copyText).toHaveBeenCalledTimes(1));
    const copied = copyText.mock.calls[0][0] as string;
    expect(copied).toContain("结论：先补越权校验再上线。");
    expect(copied).toContain("下一步：补一条越权回归用例");
    expect(screen.getByText("chat.verdict.copied")).toBeTruthy();
  });

  it("collapses to the conclusion alone", () => {
    render(<TeamVerdictCard sections={SECTIONS} />);
    fireEvent.click(screen.getByRole("button", { name: /chat\.verdict\.collapse/ }));
    expect(screen.getByText("先补越权校验再上线。")).toBeTruthy();
    expect(screen.queryByText("分歧")).toBeNull();
  });
});
