/**
 * Parse the host's team verdict into its four sections.
 *
 * The prompt asks for 结论 / 依据 / 分歧 / 下一步. Models decorate headings
 * freely (`**结论**`, `## 结论`, `结论：`, `【结论】`), so the parser accepts all
 * of them and gives up instead of guessing when fewer than two sections are
 * present — a normal wrap-up that merely mentions 结论 must still render as
 * prose.
 */

export type VerdictSectionKey = "conclusion" | "evidence" | "disagreement" | "next";

export interface VerdictSection {
  key: VerdictSectionKey;
  title: string;
  body: string;
}

const TITLES: Record<VerdictSectionKey, string> = {
  conclusion: "结论",
  evidence: "依据",
  disagreement: "分歧",
  next: "下一步",
};

const HEADINGS: { key: VerdictSectionKey; pattern: RegExp }[] = [
  { key: "conclusion", pattern: /^(?:#{1,4}\s*)?(?:\*\*)?(?:结论)(?:\*\*)?\s*[:：]?\s*$/ },
  { key: "evidence", pattern: /^(?:#{1,4}\s*)?(?:\*\*)?(?:依据)(?:\*\*)?\s*[:：]?\s*$/ },
  { key: "disagreement", pattern: /^(?:#{1,4}\s*)?(?:\*\*)?(?:分歧)(?:\*\*)?\s*[:：]?\s*$/ },
  { key: "next", pattern: /^(?:#{1,4}\s*)?(?:\*\*)?(?:下一步)(?:\*\*)?\s*[:：]?\s*$/ },
];

const INLINE: { key: VerdictSectionKey; pattern: RegExp }[] = [
  { key: "conclusion", pattern: /^(?:结论|Conclusion)\s*[:：]\s*(.+)$/i },
  { key: "evidence", pattern: /^(?:依据|Evidence)\s*[:：]\s*(.+)$/i },
  { key: "disagreement", pattern: /^(?:分歧|Disagreement)\s*[:：]\s*(.+)$/i },
  { key: "next", pattern: /^(?:下一步|Next step)\s*[:：]\s*(.+)$/i },
];

const EDGE_BRACKETS = /^【|】$|^\[|\]$/g;

/** Strip the decorative brackets a model may wrap a heading in. */
function normalizeHeading(line: string): string {
  return line.trim().replace(EDGE_BRACKETS, "").trim();
}

function headingKey(line: string): VerdictSectionKey | null {
  const text = normalizeHeading(line);
  if (!text) return null;
  for (const item of HEADINGS) {
    if (item.pattern.test(text)) return item.key;
  }
  return null;
}

export function parseTeamVerdict(text: string): VerdictSection[] | null {
  const lines = (text || "").split(/\r?\n/);
  const buckets = new Map<VerdictSectionKey, string[]>();
  const order: VerdictSectionKey[] = [];
  let current: VerdictSectionKey | null = null;

  const start = (key: VerdictSectionKey) => {
    if (!buckets.has(key)) {
      buckets.set(key, []);
      order.push(key);
    }
    current = key;
  };

  for (const line of lines) {
    const key = headingKey(line);
    if (key) {
      start(key);
      continue;
    }
    const trimmed = line.trim();
    const inline = INLINE.find((item) => item.pattern.test(trimmed));
    if (inline) {
      start(inline.key);
      const body = inline.pattern.exec(trimmed)?.[1];
      if (body) buckets.get(inline.key)?.push(body.trim());
      continue;
    }
    if (current !== null) buckets.get(current)?.push(line);
  }

  if (order.length < 2 || !buckets.has("conclusion")) return null;
  const sections = order
    .map((key) => ({ key, title: TITLES[key], body: (buckets.get(key) ?? []).join("\n").trim() }))
    .filter((section) => section.body.length > 0);
  if (sections.length < 2) return null;
  return sections;
}
