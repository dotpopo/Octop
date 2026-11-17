import { describe, expect, it } from "vitest";

import { parseTeamVerdict } from "./teamVerdict";

describe("parseTeamVerdict", () => {
  it("reads bold headings with body text", () => {
    const text = [
      "**结论**",
      "先补权限校验，再上线。",
      "",
      "**依据**",
      "- 架构师：边界不清",
      "**分歧**",
      "无",
      "**下一步**",
      "今天补完越权用例",
    ].join("\n");
    const sections = parseTeamVerdict(text);
    expect(sections?.map((item) => item.key)).toEqual([
      "conclusion",
      "evidence",
      "disagreement",
      "next",
    ]);
    expect(sections?.[1].body).toContain("边界不清");
  });

  it("reads markdown headings and inline labels", () => {
    const text = [
      "## 结论",
      "可以上线。",
      "## 依据",
      "安全同学复现了两处越权。",
      "分歧：性能与安全谁先做",
      "下一步：先修越权",
    ].join("\n");
    const sections = parseTeamVerdict(text);
    expect(sections?.find((item) => item.key === "disagreement")?.body).toBe("性能与安全谁先做");
    expect(sections?.find((item) => item.key === "next")?.body).toBe("先修越权");
  });

  it("ignores a plain reply that merely mentions a section word", () => {
    const text = "结论是这件事还得再看一遍，依据不足。";
    expect(parseTeamVerdict(text)).toBeNull();
  });

  it("needs the conclusion section", () => {
    const text = ["**依据**", "有两条", "**下一步**", "再测一次"].join("\n");
    expect(parseTeamVerdict(text)).toBeNull();
  });

  it("reads bold labels with the body after the colon", () => {
    // The live host reply: every section is `**结论**：…` on its own line.
    const text = [
      "**结论**：本轮无法形成有效会诊结论——前端开发者未产出答案。",
      "",
      "**依据**：前端开发者实际回复为「本轮没有产出」。",
      "",
      "**分歧**：无——因为没有产出，不存在可比较的立场。",
      "",
      "**下一步**：重新派发同一问题。",
    ].join("\n");
    const sections = parseTeamVerdict(text);
    expect(sections?.map((item) => item.key)).toEqual([
      "conclusion",
      "evidence",
      "disagreement",
      "next",
    ]);
    expect(sections?.[2].body).toContain("不存在可比较的立场");
  });

  it("reads four labels flattened into one paragraph", () => {
    // Taken from a real host reply: the model wrote all four sections in one
    // line, which is exactly what a heading-only parser loses.
    const text =
      "结论：本轮无法形成有效会诊结论——前端开发者未产出答案。依据：前端开发者实际回复为「本轮没有产出」。分歧：无。下一步：重新向前端开发者派发同一问题。";
    const sections = parseTeamVerdict(text);
    expect(sections?.map((item) => item.key)).toEqual([
      "conclusion",
      "evidence",
      "disagreement",
      "next",
    ]);
    expect(sections?.[1].body).toContain("本轮没有产出");
    expect(sections?.[3].body).toBe("重新向前端开发者派发同一问题。");
  });

  it("drops empty sections instead of rendering blank blocks", () => {
    const text = ["**结论**", "上线", "**依据**", "", "**分歧**", "无"].join("\n");
    const sections = parseTeamVerdict(text);
    expect(sections?.map((item) => item.key)).toEqual(["conclusion", "disagreement"]);
  });
});
