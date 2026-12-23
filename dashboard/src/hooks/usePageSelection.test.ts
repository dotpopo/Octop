import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { usePageSelection } from "./usePageSelection";

/**
 * Put a selection over a known rectangle, the way the browser reports one.
 */
function selectText(
  text: string,
  rect = { top: 100, left: 200, width: 120, height: 18 },
) {
  const range = document.createRange();
  const node = document.createTextNode(text);
  document.body.appendChild(node);
  range.selectNodeContents(node);
  range.getBoundingClientRect = () =>
    ({
      ...rect,
      x: rect.left,
      y: rect.top,
      right: rect.left + rect.width,
      bottom: rect.top + rect.height,
      toJSON: () => rect,
    }) as DOMRect;
  const selection = window.getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
  return selection;
}

function clearSelection() {
  window.getSelection()?.removeAllRanges();
}

describe("page selection", () => {
  it("reports the selected text and where it sits", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(() => usePageSelection(50));
      act(() => {
        selectText("闭包是什么");
        document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        vi.advanceTimersByTime(80);
      });
      expect(result.current.selection?.text).toBe("闭包是什么");
      expect(result.current.selection?.rect).toEqual({
        top: 100,
        left: 200,
        width: 120,
        height: 18,
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("waits for the selection to settle before reporting it", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(() => usePageSelection(200));
      act(() => {
        selectText("一半");
        document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        vi.advanceTimersByTime(100);
      });
      // Still dragging: nothing reported yet.
      expect(result.current.selection).toBeNull();

      act(() => {
        vi.advanceTimersByTime(200);
      });
      expect(result.current.selection?.text).toBe("一半");
    } finally {
      vi.useRealTimers();
    }
  });

  it("drops the selection when it goes away", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(() => usePageSelection(50));
      act(() => {
        selectText("文字");
        document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        vi.advanceTimersByTime(80);
      });
      expect(result.current.selection).not.toBeNull();

      act(() => {
        clearSelection();
        document.dispatchEvent(new Event("selectionchange"));
        vi.advanceTimersByTime(80);
      });
      expect(result.current.selection).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("ignores an empty selection", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(() => usePageSelection(50));
      act(() => {
        selectText("   ");
        document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        vi.advanceTimersByTime(80);
      });
      expect(result.current.selection).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("dismisses the panel on request", () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(() => usePageSelection(50));
      act(() => {
        selectText("文字");
        document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        vi.advanceTimersByTime(80);
      });
      expect(result.current.selection).not.toBeNull();
      act(() => {
        result.current.dismiss();
      });
      expect(result.current.selection).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
