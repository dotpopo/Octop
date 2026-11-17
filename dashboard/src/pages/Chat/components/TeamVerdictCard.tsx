import { Fragment, useState, type ReactNode } from "react";
import { ChevronDown, ChevronUp, Users } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { VerdictSection } from "../utils/teamVerdict";

interface TeamVerdictCardProps {
  sections: VerdictSection[];
  speakerCount?: number;
}

const ACCENT: Record<string, string> = {
  conclusion: "var(--fn-color-brand)",
  evidence: "var(--fn-text-secondary)",
  disagreement: "var(--fn-color-warning, #d97706)",
  next: "var(--fn-text-secondary)",
};

const BULLET = /^\s*[-*·]\s+(.*)$/;

/** Render the section body, keeping list markers as real bullets. */
function renderBody(body: string): ReactNode {
  const lines = body.split(/\r?\n/);
  return lines.map((line, index) => {
    const bullet = BULLET.exec(line);
    if (!bullet) {
      return (
        <Fragment key={index}>
          {line}
          {index < lines.length - 1 ? <br /> : null}
        </Fragment>
      );
    }
    return (
      <span
        key={index}
        style={{ display: "flex", gap: 6, alignItems: "flex-start", paddingLeft: 2 }}
      >
        <span aria-hidden style={{ opacity: 0.6, lineHeight: "1.6" }}>
          ·
        </span>
        <span>{bullet[1]}</span>
      </span>
    );
  });
}

/**
 * The room's single answer, shown as a card.
 *
 * Members still speak above this in their own bubbles; this is the part a
 * reader should be able to act on without merging four opinions themselves, so
 * the conclusion is the only line set at reading size and the rest is a scannable
 * outline underneath.
 */
export default function TeamVerdictCard({ sections, speakerCount }: TeamVerdictCardProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(true);
  const [conclusion, ...rest] = sections;

  return (
    <div
      data-verdict-card="1"
      style={{
        border: "1px solid var(--fn-border-secondary)",
        borderLeft: "3px solid var(--fn-color-brand)",
        borderRadius: 10,
        background: "var(--fn-bg-primary)",
        padding: "12px 14px",
        display: "flex",
        flexDirection: "column",
        gap: 10,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <Users size={13} style={{ color: "var(--fn-color-brand)" }} />
        <span style={{ fontWeight: 600, fontSize: 12, letterSpacing: 0.2 }}>
          {t("chat.verdict.title")}
        </span>
        {speakerCount ? (
          <span style={{ color: "var(--fn-text-tertiary)", fontSize: 11 }}>
            {t("chat.verdict.from", { count: speakerCount })}
          </span>
        ) : null}
        {rest.length ? (
          <button
            type="button"
            onClick={() => setOpen((prev) => !prev)}
            style={{
              marginLeft: "auto",
              display: "inline-flex",
              alignItems: "center",
              gap: 2,
              padding: 0,
              border: "none",
              background: "transparent",
              color: "var(--fn-text-tertiary)",
              fontSize: 11,
              cursor: "pointer",
            }}
          >
            {open ? t("chat.verdict.collapse") : t("chat.verdict.expand")}
            {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
        ) : null}
      </div>
      {conclusion ? (
        <div
          style={{
            fontSize: 14,
            lineHeight: 1.65,
            fontWeight: 500,
            color: "var(--fn-text-primary)",
          }}
        >
          {renderBody(conclusion.body)}
        </div>
      ) : null}
      {open
        ? rest.map((section) => (
            <div
              key={section.key}
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 3,
                paddingTop: 8,
                borderTop: "1px solid var(--fn-border-secondary)",
              }}
            >
              <span
                style={{
                  fontSize: 11,
                  fontWeight: 600,
                  letterSpacing: 0.3,
                  color: ACCENT[section.key] ?? "var(--fn-text-secondary)",
                }}
              >
                {section.title}
              </span>
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 2,
                  fontSize: 13,
                  lineHeight: 1.65,
                  color: "var(--fn-text-secondary)",
                }}
              >
                {renderBody(section.body)}
              </div>
            </div>
          ))
        : null}
    </div>
  );
}
