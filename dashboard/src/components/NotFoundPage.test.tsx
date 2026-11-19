import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import NotFoundPage from "./NotFoundPage";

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

describe("NotFoundPage", () => {
  it("shows a gentle missing-page message and a path back to chat", () => {
    render(
      <MemoryRouter>
        <NotFoundPage />
      </MemoryRouter>,
    );

    expect(screen.getByText("common.notFound")).toBeInTheDocument();
    expect(screen.getByText("common.notFoundHint")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "common.backToChat" }),
    ).toBeInTheDocument();
  });
});
