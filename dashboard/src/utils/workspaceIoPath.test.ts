import { describe, expect, it } from "vitest";
import {
  fileUrlToPath,
  isHostAbsolutePath,
  normalizeIoPath,
  stripVirtualWorkspaceRoot,
  toDockWorkspaceApiPath,
  toWorkspaceApiPath,
} from "./workspaceIoPath";

describe("workspaceIoPath", () => {
  it("detects host abs vs outbound keys", () => {
    expect(isHostAbsolutePath("/Users/me/a.html")).toBe(true);
    expect(isHostAbsolutePath("file:///tmp/x")).toBe(true);
    expect(isHostAbsolutePath("/outbound/a.png")).toBe(false);
    expect(isHostAbsolutePath("outbound/a.png")).toBe(false);
    expect(isHostAbsolutePath("generated/a.html")).toBe(false);
  });

  it("strips only virtual /workspace/ prefix", () => {
    expect(stripVirtualWorkspaceRoot("/workspace/x.py")).toBe("x.py");
    expect(stripVirtualWorkspaceRoot("/workspace")).toBe("");
    expect(
      stripVirtualWorkspaceRoot(
        "/Users/jubaoliang/workspace/sapiens_intro/a.pptx",
      ),
    ).toBe("/Users/jubaoliang/workspace/sapiens_intro/a.pptx");
  });

  it("keeps agent-home absolute as file:// for BackendWorkspace failback", () => {
    const abs =
      "/Users/jubaoliang/.octop/agents/SBGM5Q/earth-presentation.html";
    expect(toWorkspaceApiPath(abs)).toBe(`file://${abs}`);
    expect(toDockWorkspaceApiPath(abs)).toBe(`file://${abs}`);
    expect(
      toDockWorkspaceApiPath("/home/wally/.octop/agents/main/generated/a.pptx"),
    ).toBe("file:///home/wally/.octop/agents/main/generated/a.pptx");
  });

  it("rewrites legacy /outbound to relative", () => {
    expect(toWorkspaceApiPath("/outbound/a.txt")).toBe("outbound/a.txt");
    expect(toDockWorkspaceApiPath("/outbound/a.txt")).toBe("outbound/a.txt");
  });
});

describe("file:// Windows drive letters", () => {
  it("keeps the drive in every spelling", () => {
    expect(fileUrlToPath("file:///d:/shared/x.html")).toBe("d:/shared/x.html");
    expect(fileUrlToPath("file://d:/shared/x.html")).toBe("d:/shared/x.html");
    expect(fileUrlToPath("file://d/shared/x.html")).toBe("d:/shared/x.html");
    expect(fileUrlToPath("file://D:" + String.fromCharCode(92) + "shared" + String.fromCharCode(92) + "x.html")).toBe("D:/shared/x.html");
    expect(fileUrlToPath("file:///c:/")).toBe("c:/");
  });

  it("leaves POSIX absolutes alone", () => {
    expect(fileUrlToPath("file:///Users/me/a.png")).toBe("/Users/me/a.png");
    expect(fileUrlToPath("file:///home/wally/.octop/agents/main/a.pptx")).toBe(
      "/home/wally/.octop/agents/main/a.pptx",
    );
    // 目录名以单个字母开头时不能被误判成盘符
    expect(fileUrlToPath("file:///usr/local/x")).toBe("/usr/local/x");
  });

  it("normalizeIoPath round-trips through toWorkspaceApiPath", () => {
    for (const raw of [
      "file://d/shared/manual-test-checklist.html",
      "file:///d:/shared/manual-test-checklist.html",
      "d:/shared/manual-test-checklist.html",
    ]) {
      const normalized = normalizeIoPath(raw);
      expect(normalized).toBe("d:/shared/manual-test-checklist.html");
      expect(toWorkspaceApiPath(normalized)).toBe(
        "file:///d:/shared/manual-test-checklist.html",
      );
    }
  });
})
