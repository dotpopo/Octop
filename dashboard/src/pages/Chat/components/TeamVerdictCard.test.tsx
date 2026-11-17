import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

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

  it("collapses to the conclusion alone", () => {
    render(<TeamVerdictCard sections={SECTIONS} />);
    fireEvent.click(screen.getByRole("button", { name: /chat\.verdict\.collapse/ }));
    expect(screen.getByText("先补越权校验再上线。")).toBeTruthy();
    expect(screen.queryByText("分歧")).toBeNull();
  });
});
