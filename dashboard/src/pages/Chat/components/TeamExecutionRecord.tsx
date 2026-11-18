import { useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, Users } from "lucide-react";
import { useTranslation } from "react-i18next";

interface TeamExecutionRecordProps {
  count: number;
  names: string[];
  /** A member is still talking; the reader should see it without clicking. */
  live: boolean;
  children: ReactNode;
}

/**
 * The team's member answers, folded into one row.
 *
 * The design keeps the room's main flow to the host's answer plus a verdict;
 * this is where the members' own words live, one click away. While a member is
 * still speaking it opens itself, because collapsing a live answer hides the
 * only thing happening.
 */
export default function TeamExecutionRecord({
  count,
  names,
  live,
  children,
}: TeamExecutionRecordProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(live);
  const expanded = open || live;

  return (
    <div
      data-team-record="1"
      style={{
        border: "1px solid var(--fn-border-secondary)",
        borderRadius: 10,
        background: "var(--fn-bg-secondary)",
        overflow: "hidden",
      }}
    >
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={expanded}
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          gap: 6,
          padding: "8px 12px",
          border: "none",
          background: "transparent",
          cursor: "pointer",
          color: "var(--fn-text-secondary)",
          fontSize: 12,
          textAlign: "left",
        }}
      >
        {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        <Users size={13} />
        <span style={{ fontWeight: 500 }}>
          {t("chat.teamRecord.title", { count })}
        </span>
        {names.length > 0 ? (
          <span
            style={{
              color: "var(--fn-text-tertiary)",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
              minWidth: 0,
            }}
          >
            {names.join(" · ")}
          </span>
        ) : null}
        {live ? (
          <span style={{ marginLeft: "auto", color: "var(--fn-color-brand)" }}>
            {t("chat.teamRecord.live")}
          </span>
        ) : null}
      </button>
      {expanded ? (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 6,
            padding: "0 12px 10px",
          }}
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}
