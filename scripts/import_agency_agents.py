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
LIBRARY = (
    Path(__file__).resolve().parents[1]
    / "src/octop/infra/agents/experts/library"
)

# (source path, slug, department). First batch: the members the team templates
# and the intent composer need, not the whole 313-role catalogue.
CURATED: list[tuple[str, str, str]] = [
    ("engineering/engineering-software-architect.md", "software-architect", "engineering"),
    ("engineering/engineering-frontend-developer.md", "frontend-developer", "engineering"),
    ("engineering/engineering-security-engineer.md", "security-engineer", "engineering"),
    ("design/design-ux-architect.md", "ux-architect", "design"),
    ("project-management/project-manager-senior.md", "project-manager-senior", "project-management"),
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
    "design": "tech",
    "testing": "tech",
    "product": "business",
    "project-management": "business",
    "finance": "business",
    "marketing": "business",
    "research": "business",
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
    return meta, text[match.end():].strip()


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


def quick_prompts(mission: str) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for line in mission.splitlines():
        found = NUMBERED.match(line)
        if not found:
            continue
        title = found.group(1).strip()
        detail = found.group(2).strip()
        out.append(
            {
                "title": {"zh": title[:24], "en": title[:24]},
                "description": {"zh": detail[:60] or title, "en": detail[:60] or title},
                "prompt": {
                    "zh": f"请以「{title}」为目标开始工作，先说明你的判断依据。",
                    "en": f"Start with {title}. State your reasoning first.",
                },
            }
        )
        if len(out) == 3:
            break
    return out


def build(meta: dict[str, str], body: str, slug: str, dept: str) -> dict[str, object]:
    sections = split_sections(body)
    identity = pick_section(sections, "🧠", "身份")
    mission = pick_section(sections, "🎯", "核心使命")
    if not mission:
        mission = "\n\n".join(content for _, content in sections[:2])
    name = meta.get("name") or slug
    description = meta.get("description") or name
    color = COLOR_BY_NAME.get((meta.get("color") or "").lower(), DEPT_COLOR[dept])
    return {
        "id": slug,
        "label": {"zh": name, "en": name},
        "description": {"zh": description, "en": description},
        "welcome_message": {"zh": description[:40], "en": description[:80]},
        "icon_name": ICON_BY_DEPT[dept],
        "color": color,
        "scene": SCENE_BY_DEPT[dept],
        "prompt_files": ["SOUL.md", "IDENTITY.md"],
        "quick_prompts": quick_prompts(mission),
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
