import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ConversationModePicker from "./ConversationModePicker";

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
    t: (key: string) => key,
  }),
}));

describe("ConversationModePicker", () => {
  it("selects a mode from the menu", async () => {
    const onChange = vi.fn();
    render(
      <ConversationModePicker conversationMode="craft" onChange={onChange} />,
    );
    const trigger = screen.getByTestId("conversation-mode-picker");
    expect(trigger).not.toHaveTextContent("chat.conversationMode.craft");
    fireEvent.click(trigger);
    const plan = await screen.findByText("chat.conversationMode.plan");
    expect(plan.closest("button")).toHaveTextContent(
      "chat.conversationMode.planHint",
    );
    fireEvent.click(plan);
    expect(onChange).toHaveBeenCalledWith("plan");
  });
});
