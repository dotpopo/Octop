import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SelectionExplainHost } from "./SelectionExplainHost";

const explain = vi.fn(async () => ({ text: "闭包是一个函数。" }));

vi.mock("../api/modules/textExplain", () => ({
  textExplainApi: {
    explain: (...args: unknown[]) => explain(...(args as [])),
  },
}));

/** Select text the way the browser reports it. */
function selectText(text: string) {
  const range = document.createRange();
  const node = document.createTextNode(text);
  document.body.appendChild(node);
  range.selectNodeContents(node);
  range.getBoundingClientRect = () =>
    ({
      top: 100,
      left: 200,
      width: 120,
      height: 18,
      x: 200,
      y: 100,
      right: 320,
      bottom: 118,
      toJSON: () => ({}),
    }) as DOMRect;
  const selection = window.getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
  document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
}

describe("selection actions", () => {
  it("opens an action bar on a selection without asking anything", async () => {
    explain.mockClear();
    render(<SelectionExplainHost />);

    selectText("闭包是什么");

    // The bar is there…
    await waitFor(() => {
      expect(screen.getByRole("toolbar")).toBeInTheDocument();
    });
    // …and nothing was requested yet.
    expect(explain).not.toHaveBeenCalled();
  });

  it("explains only when the explain action is chosen", async () => {
    explain.mockClear();
    render(<SelectionExplainHost />);

    selectText("闭包是什么");
    await waitFor(() => {
      expect(screen.getByRole("toolbar")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Explain|解释/ }));

    await waitFor(() => {
      expect(explain).toHaveBeenCalledTimes(1);
    });
    expect(explain.mock.calls[0][0]).toMatchObject({ text: "闭包是什么" });
    await waitFor(() => {
      expect(screen.getByText("闭包是一个函数。")).toBeInTheDocument();
    });
  });

  it("closes the bar on escape", async () => {
    explain.mockClear();
    render(<SelectionExplainHost />);

    selectText("闭包是什么");
    await waitFor(() => {
      expect(screen.getByRole("toolbar")).toBeInTheDocument();
    });

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => {
      expect(screen.queryByRole("toolbar")).not.toBeInTheDocument();
    });
    expect(explain).not.toHaveBeenCalled();
  });
});
