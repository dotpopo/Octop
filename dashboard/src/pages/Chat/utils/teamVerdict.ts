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

/**
 * ``结论：…`` with any decoration the model adds: ``**结论**：``, ``- 结论：``.
 * The body must follow the colon, otherwise the line is prose, not a section.
 */
const INLINE: { key: VerdictSectionKey; pattern: RegExp }[] = [
  { key: "conclusion", pattern: /^(?:[-*·]\s*)?(?:\*\*)?(?:结论|Conclusion)(?:\*\*)?\s*[:：]\s*(.+)$/i },
  { key: "evidence", pattern: /^(?:[-*·]\s*)?(?:\*\*)?(?:依据|Evidence)(?:\*\*)?\s*[:：]\s*(.+)$/i },
  { key: "disagreement", pattern: /^(?:[-*·]\s*)?(?:\*\*)?(?:分歧|Disagreement)(?:\*\*)?\s*[:：]\s*(.+)$/i },
  { key: "next", pattern: /^(?:[-*·]\s*)?(?:\*\*)?(?:下一步|Next step)(?:\*\*)?\s*[:：]\s*(.+)$/i },
];

const EDGE_BRACKETS = /^【|】$|^\[|\]$/g;

/** ``结论：… 依据：…`` on one line. Models flatten the four sections often. */
const INLINE_SPLIT = /(结论|依据|分歧|下一步)\s*[:：]/g;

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

  if (order.length < 2 || !buckets.has("conclusion")) {
    const inline = splitInline(text);
    if (inline) return inline;
    return null;
  }
  const sections = order
    .map((key) => ({ key, title: TITLES[key], body: (buckets.get(key) ?? []).join("\n").trim() }))
    .filter((section) => section.body.length > 0);
  if (sections.length < 2) return null;
  return sections;
}

function keyForLabel(label: string): VerdictSectionKey | null {
  switch (label) {
    case "结论":
      return "conclusion";
    case "依据":
      return "evidence";
    case "分歧":
      return "disagreement";
    case "下一步":
      return "next";
    default:
      return null;
  }
}

/** Last resort: labels separated by colons inside a single paragraph. */
function splitInline(text: string): VerdictSection[] | null {
  const marks: { key: VerdictSectionKey; start: number; end: number }[] = [];
  for (const match of text.matchAll(INLINE_SPLIT)) {
    const key = keyForLabel(match[1]);
    if (!key || match.index === undefined) continue;
    marks.push({ key, start: match.index, end: match.index + match[0].length });
  }
  if (marks.length < 2) return null;
  const seen = new Set<VerdictSectionKey>();
  const sections: VerdictSection[] = [];
  marks.forEach((mark, index) => {
    if (seen.has(mark.key)) return;
    seen.add(mark.key);
    const stop = index + 1 < marks.length ? marks[index + 1].start : text.length;
    const body = text.slice(mark.end, stop).trim();
    if (body) sections.push({ key: mark.key, title: TITLES[mark.key], body });
  });
  if (sections.length < 2 || !sections.some((item) => item.key === "conclusion")) return null;
  return sections;
}
