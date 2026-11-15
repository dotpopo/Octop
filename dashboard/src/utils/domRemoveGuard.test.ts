import { beforeAll, describe, expect, it } from "vitest";
import { installDomRemoveGuard } from "./domRemoveGuard";

beforeAll(() => installDomRemoveGuard());

describe("installDomRemoveGuard", () => {
  it("keeps normal removeChild behaviour untouched", () => {
    const parent = document.createElement("div");
    const child = document.createElement("span");
    parent.appendChild(child);
    expect(parent.removeChild(child)).toBe(child);
    expect(parent.childNodes.length).toBe(0);
  });

  it("does not throw when an extension moved the child elsewhere", () => {
    const parent = document.createElement("div");
    const other = document.createElement("div");
    const child = document.createElement("span");
    document.body.append(parent, other);
    other.appendChild(child);

    expect(() => parent.removeChild(child)).not.toThrow();
    expect(other.childNodes.length).toBe(0);

    parent.remove();
    other.remove();
  });

  it("leaves detached children alone instead of throwing", () => {
    const parent = document.createElement("div");
    const child = document.createElement("span");
    expect(() => parent.removeChild(child)).not.toThrow();
  });

  it("is idempotent", () => {
    const before = Node.prototype.removeChild;
    installDomRemoveGuard();
    expect(Node.prototype.removeChild).toBe(before);
  });
});
