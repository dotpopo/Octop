"""Build the browsable expert library index from ``agency-agents-zh``.

The source repo is a flat tree of ``<department>/<slug>.md`` persona files. They
are not installed packages: nothing is seeded into an agent until someone asks
for one. What this script produces is the index the search endpoint reads —
labels, a one-line summary, the department, and the persona body used when a
role is turned into an agent.

    uv run python scripts/build_expert_library.py

Writes ``src/octop/infra/agents/experts/library_index.json``. Re-run it when the
upstream repo changes; the seeder notices the new file hash on boot.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SOURCE = Path(r"D:/workplace/agents/bots/repos/agency-agents-zh")
OUT = (
    Path(__file__).resolve().parents[1]
    / "src/octop/infra/agents/experts/library_index.json"
)

DEPARTMENTS: dict[str, tuple[str, str]] = {
    "academic": ("学术研究", "Academic"),
    "company": ("高管", "Company"),
    "design": ("设计", "Design"),
    "engineering": ("工程", "Engineering"),
    "finance": ("金融", "Finance"),
    "game-development": ("游戏开发", "Game development"),
    "gis": ("地理信息", "GIS"),
    "healthcare": ("医疗健康", "Healthcare"),
    "hr": ("人力资源", "HR"),
    "integrations": ("集成", "Integrations"),
    "legal": ("法务", "Legal"),
    "marketing": ("市场营销", "Marketing"),
    "paid-media": ("付费投放", "Paid media"),
    "product": ("产品", "Product"),
    "project-management": ("项目管理", "Project management"),
    "research": ("研究", "Research"),
    "sales": ("销售", "Sales"),
    "security": ("安全", "Security"),
    "spatial-computing": ("空间计算", "Spatial computing"),
    "specialized": ("专项", "Specialized"),
    "strategy": ("战略", "Strategy"),
    "supply-chain": ("供应链", "Supply chain"),
    "support": ("客户支持", "Support"),
    "testing": ("测试", "Testing"),
}

# ``examples/`` holds workflow write-ups, not personas. Indexing them would put
# "workflow-startup-mvp" next to real roles in the search results.
SKIP_DIRS = {"assets", "evals", "examples", "scripts", "node_modules", ".github"}

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def _frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER.match(text)
    if match is None:
        return {}, text
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            fields[key] = value
    return fields, text[match.end() :]


def _first_paragraph(body: str) -> str:
    for block in body.split("\n\n"):
        text = " ".join(line.strip() for line in block.splitlines() if line.strip())
        if not text or text.startswith("#") or text.startswith(">"):
            continue
        return text[:200]
    return ""


def build() -> dict[str, object]:
    entries: list[dict[str, str]] = []
    for path in sorted(SOURCE.glob("*/*.md")):
        department_key = path.parent.name
        if department_key in SKIP_DIRS or department_key not in DEPARTMENTS:
            continue
        raw = path.read_text(encoding="utf-8")
        fields, body = _frontmatter(raw)
        slug = path.stem
        label_zh = fields.get("name") or slug
        description = fields.get("description") or _first_paragraph(body)
        label_en = ""
        summary_en = ""
        if "name_en" in fields:
            label_en = fields["name_en"]
        if "description_en" in fields:
            summary_en = fields["description_en"]
        entries.append(
            {
                "entry_id": f"{department_key}/{slug}",
                "department_key": department_key,
                "department_zh": DEPARTMENTS[department_key][0],
                "department_en": DEPARTMENTS[department_key][1],
                "slug": slug,
                "label_zh": label_zh,
                "label_en": label_en,
                "summary_zh": description,
                "summary_en": summary_en,
                "emoji": fields.get("emoji", ""),
                "color": fields.get("color", ""),
                "body": body.strip(),
            }
        )
    entries.sort(key=lambda item: (item["department_key"], item["entry_id"]))
    digest = hashlib.sha1(
        json.dumps(entries, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {"version": 1, "digest": digest, "entries": entries}


def main() -> None:
    if not SOURCE.is_dir():
        raise SystemExit(f"source repo not found: {SOURCE}")
    payload = build()
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    entries = payload["entries"]
    assert isinstance(entries, list)
    departments = {item["department_key"] for item in entries}
    print(f"wrote {OUT} — {len(entries)} roles across {len(departments)} departments")


if __name__ == "__main__":
    main()
