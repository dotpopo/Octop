"""Import curated roles from agency-agents-zh into Octop expert packages.

Read-only on the source repository. Writes only into the expert library, one
directory per role, idempotent by slug. Run once, or again after editing the
curated list; nothing here runs at runtime.

    uv run python scripts/import_agency_agents.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SOURCE = Path(r"D:/workplace/agents/bots/repos/agency-agents-zh")
LIBRARY = Path(__file__).resolve().parents[1] / "src/octop/infra/agents/experts/library"

# (source path, slug, department). First batch: the members the team templates
# and the intent composer need, not the whole 313-role catalogue.
CURATED: list[tuple[str, str, str]] = [
    ("engineering/engineering-software-architect.md", "software-architect", "engineering"),
    ("engineering/engineering-frontend-developer.md", "frontend-developer", "engineering"),
    ("engineering/engineering-security-engineer.md", "security-engineer", "engineering"),
    ("design/design-ux-architect.md", "ux-architect", "design"),
    (
        "project-management/project-manager-senior.md",
        "project-manager-senior",
        "project-management",
    ),
    ("product/product-manager.md", "product-manager", "product"),
    ("marketing/marketing-content-creator.md", "content-creator", "marketing"),
    ("marketing/marketing-xiaohongshu-operator.md", "xiaohongshu-operator", "marketing"),
    ("testing/testing-evidence-collector.md", "evidence-collector", "testing"),
    ("testing/testing-reality-checker.md", "reality-checker", "testing"),
    ("finance/finance-financial-analyst.md", "financial-analyst", "finance"),
    ("research/research-synthesist.md", "research-synthesist", "research"),
]

ICON_BY_DEPT = {
    "engineering": "code",
    "design": "pen-tool",
    "testing": "check-circle",
    "product": "package",
    "project-management": "clipboard-list",
    "finance": "wallet",
    "marketing": "megaphone",
    "research": "search",
}

SCENE_BY_DEPT = {
    "engineering": "tech",
    "design": "design",
    "testing": "tech",
    "product": "tech",
    "project-management": "tech",
    "finance": "finance",
    "marketing": "marketing",
    "research": "academic",
}

COLOR_BY_NAME = {
    "indigo": "#6366f1",
    "blue": "#3b82f6",
    "cyan": "#06b6d4",
    "teal": "#14b8a6",
    "green": "#22c55e",
    "lime": "#84cc16",
    "amber": "#f59e0b",
    "orange": "#f97316",
    "red": "#ef4444",
    "rose": "#f43f5e",
    "pink": "#ec4899",
    "purple": "#a855f7",
    "violet": "#8b5cf6",
    "slate": "#64748b",
    "gray": "#6b7280",
}

DEPT_COLOR = {
    "engineering": "#3b82f6",
    "design": "#a855f7",
    "testing": "#14b8a6",
    "product": "#f59e0b",
    "project-management": "#6366f1",
    "finance": "#22c55e",
    "marketing": "#ec4899",
    "research": "#06b6d4",
}

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
NUMBERED = re.compile(r"^\s*\d+\.\s+\*\*(.+?)\*\*\s*[—:：-]?\s*(.*)$")


def parse_role(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER.match(text)
    if not match:
        raise ValueError("missing frontmatter")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, text[match.end() :].strip()


def split_sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    title = ""
    buffer: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            if title or buffer:
                sections.append((title, "\n".join(buffer).strip()))
            title = line[3:].strip()
            buffer = []
            continue
        buffer.append(line)
    if title or buffer:
        sections.append((title, "\n".join(buffer).strip()))
    return sections


def pick_section(sections: list[tuple[str, str]], *needles: str) -> str:
    for title, content in sections:
        if any(needle in title for needle in needles):
            return content
    return ""


FILLER_PROMPTS = (
    ("上手诊断", "Diagnose", "先给出现状判断与下一步", "touchpoints"),
    ("给出方案", "Plan", "列出可执行步骤与取舍", "list-checks"),
    ("检查风险", "Check risks", "指出最容易出问题的点", "shield-alert"),
    ("快速复盘", "Review", "用三条说清做成了什么", "clipboard-check"),
    ("找一个反例", "Find a counterexample", "给出一个能推翻当前判断的例子", "search"),
    ("写交接说明", "Write a handover", "让下一位接手的人能直接开始", "notebook-pen"),
)

CARD_ICONS = ("target", "list-checks", "shield-alert", "sparkles", "compass", "flask-conical")
CARD_COLORS = ("#eef2ff", "#ecfdf5", "#fef3c7", "#fdf2f8", "#eff6ff", "#f5f3ff")


def quick_prompts(mission: str, en_name: str) -> list[dict[str, object]]:
    pairs: list[tuple[str, str, str]] = []
    for line in mission.splitlines():
        found = NUMBERED.match(line)
        if not found:
            continue
        title = found.group(1).strip()[:24]
        detail = found.group(2).strip()[:60] or title
        if any(title == item[0] for item in pairs):
            continue
        pairs.append((title, detail, "mission"))
        if len(pairs) == 3:
            break
    for title, en_title, detail, _icon in FILLER_PROMPTS:
        if len(pairs) == 6:
            break
        if any(title == item[0] for item in pairs):
            continue
        pairs.append((title, detail, en_title))

    out: list[dict[str, object]] = []
    for index, (title, detail, kind) in enumerate(pairs):
        en_title = kind if kind not in ("mission",) else f"Focus {index + 1}"
        out.append(
            {
                "title": {"zh": title, "en": en_title},
                "description": {
                    "zh": detail,
                    "en": f"{en_name}: {en_title.lower()} first, then the steps.",
                },
                "prompt": {
                    "zh": f"请以「{title}」为目标开始工作，先说明判断依据再给步骤。",
                    "en": (
                        f"Act as {en_name}. {en_title} first: state the reasoning, "
                        "then the concrete steps."
                    ),
                },
                "icon_name": CARD_ICONS[index % len(CARD_ICONS)],
                "color": CARD_COLORS[index % len(CARD_COLORS)],
            }
        )
    return out


def task_examples(mission: str, name: str, en_name: str) -> dict[str, list[str]]:
    focus = []
    for line in mission.splitlines():
        found = NUMBERED.match(line)
        if found:
            focus.append(found.group(1).strip()[:20])
        if len(focus) == 1:
            break
    topic = focus[0] if focus else name
    return {
        "zh": [
            f"每天「09:00」推进「{topic}」，说明进展与下一步",
            f"每周一「10:00」汇总与「{topic}」相关的风险，列出待决事项",
            f"每周五「17:00」复盘本周「{name}」的产出",
        ],
        "en": [
            f"Every day at 09:00, advance {en_name} work and name the next step",
            f"Every Monday at 10:00, list open risks and decisions for {en_name}",
            f"Every Friday at 17:00, review what {en_name} shipped this week",
        ],
    }


AVATAR_DIR = Path(__file__).resolve().parents[1] / "dashboard/public/experts/avatars"


def _mix_with_white(hex_color: str, ratio: float) -> str:
    value = hex_color.lstrip("#")
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    out = [round(channel + (255 - channel) * ratio) for channel in (r, g, b)]
    return "#" + "".join(f"{c:02X}" for c in out)


def write_avatar(slug: str, emoji: str, name: str, color: str, dry_run: bool) -> None:
    """A portrait per expert, generated from its emoji and division colour."""
    light = _mix_with_white(color, 0.78)
    glyph = emoji.strip() or name[:1]
    font_size = 56 if emoji.strip() else 48
    font_weight = "400" if emoji.strip() else "600"
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" role="img" aria-label="{slug}">
  <defs>
    <linearGradient id="bg-{slug}" x1="18" y1="10" x2="112" y2="118" gradientUnits="userSpaceOnUse">
      <stop stop-color="{light}"/>
      <stop offset="1" stop-color="{color}"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="32" fill="url(#bg-{slug})"/>
  <circle cx="64" cy="60" r="34" fill="#FFFFFF" opacity="0.16"/>
  <text x="64" y="64" text-anchor="middle" dominant-baseline="central"
        font-family="Apple Color Emoji, Segoe UI Emoji, Noto Color Emoji, sans-serif"
        font-size="{font_size}" font-weight="{font_weight}" fill="#FFFFFF">{glyph}</text>
</svg>
"""
    if dry_run:
        return
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    (AVATAR_DIR / f"{slug}.svg").write_text(svg, encoding="utf-8")


def build(meta: dict[str, str], body: str, slug: str, dept: str) -> dict[str, object]:
    sections = split_sections(body)
    identity = pick_section(sections, "🧠", "身份")
    mission = pick_section(sections, "🎯", "核心使命")
    if not mission:
        mission = "\n\n".join(content for _, content in sections[:2])
    name = meta.get("name") or slug
    en_name = " ".join(part.capitalize() for part in slug.split("-"))
    description = meta.get("description") or name
    color = COLOR_BY_NAME.get((meta.get("color") or "").lower(), DEPT_COLOR[dept])
    return {
        "id": slug,
        "label": {"zh": name, "en": en_name},
        "description": {"zh": description, "en": f"{en_name} for {SCENE_BY_DEPT[dept]} work."},
        "welcome_message": {"zh": description[:40], "en": f"Tell me what you need from {en_name}."},
        "icon_name": ICON_BY_DEPT[dept],
        "icon_url": f"/experts/avatars/{slug}.svg",
        "color": color,
        "scene": SCENE_BY_DEPT[dept],
        "prompt_files": ["SOUL.md", "IDENTITY.md"],
        "quick_prompts": quick_prompts(mission, en_name),
        "task_examples": task_examples(mission, name, en_name),
        "source_repo": "agency-agents-zh",
        "source_path": meta.get("_source_path", ""),
        "license": "MIT",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    written = 0
    failed: list[str] = []
    for rel, slug, dept in CURATED:
        source = SOURCE / rel
        if not source.exists():
            failed.append(f"{slug}: missing {rel}")
            continue
        meta, body = parse_role(source.read_text(encoding="utf-8"))
        meta["_source_path"] = rel
        manifest = build(meta, body, slug, dept)
        sections = split_sections(body)
        identity = pick_section(sections, "🧠", "身份") or body
        mission = pick_section(sections, "🎯", "核心使命") or body

        target = LIBRARY / slug
        if not args.dry_run:
            target.mkdir(parents=True, exist_ok=True)
            (target / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (target / "IDENTITY.md").write_text(
                f"# {manifest['label']['zh']}\n\n{identity}\n", encoding="utf-8"
            )
            (target / "SOUL.md").write_text(
                f"# {manifest['label']['zh']}\n\n{mission}\n", encoding="utf-8"
            )
            write_avatar(
                slug,
                str(meta.get("emoji") or ""),
                str(manifest["label"]["zh"]),
                str(manifest["color"]),
                False,
            )
        written += 1
        print(f"ok  {slug:26} <- {rel}")

    notices = LIBRARY / "THIRD_PARTY_NOTICES.md"
    if not args.dry_run and not notices.exists():
        notices.write_text(
            "# Third-party notices\n\n"
            "Experts under `software-architect`, `frontend-developer`, "
            "`security-engineer`, `ux-architect`, `project-manager-senior`, "
            "`product-manager`, `content-creator`, `xiaohongshu-operator`, "
            "`evidence-collector`, `reality-checker`, `financial-analyst` and "
            "`research-synthesist` are derived from `agency-agents-zh`\n"
            "(MIT, upstream `agency-agents` by Michael Sitarzewski, "
            "Chinese edition by jnMetaCode), converted by\n"
            "`scripts/import_agency_agents.py`. Original text and license stay "
            "with the source repository.\n",
            encoding="utf-8",
        )

    print(f"\nwritten={written} failed={len(failed)}")
    for item in failed:
        print("fail", item)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
