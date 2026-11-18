import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import TeamExecutionRecord from "./TeamExecutionRecord";

describe("TeamExecutionRecord", () => {
  it("stays folded until the reader asks", () => {
    render(
      <TeamExecutionRecord count={2} names={["安全工程师", "前端开发者"]} live={false}>
        <div>成员内容</div>
      </TeamExecutionRecord>,
    );
    expect(screen.getByText("安全工程师 · 前端开发者")).toBeTruthy();
    expect(screen.queryByText("成员内容")).toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("成员内容")).toBeTruthy();
  });

  it("opens itself while a member is still answering", () => {
    render(
      <TeamExecutionRecord count={1} names={["安全工程师"]} live>
        <div>正在输出的内容</div>
      </TeamExecutionRecord>,
    );
    expect(screen.getByText("正在输出的内容")).toBeTruthy();
    expect(screen.getByText("chat.teamRecord.live")).toBeTruthy();
  });
});
