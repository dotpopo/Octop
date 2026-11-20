"""Repo invariants that no linter expresses.

Run with `make check-standards`. Keep each check deterministic and cheap. When a
check here becomes expressible as a lint or a test, move it there and delete the
duplicate rule from CODING_STANDARDS.md.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "src/octop/infra/agents/experts/library"
BACKEND_LOCALES = ROOT / "src/octop/i18n"
DASHBOARD_LOCALES = ROOT / "dashboard/src/locales"

MANIFEST_KEYS = {
    "id",
    "label",
    "description",
    "welcome_message",
    "icon_name",
    "color",
    "scene",
    "prompt_files",
}

failures: list[str] = []


def fail(message: str) -> None:
    failures.append(message)


def key_tree(node: object, prefix: str = "") -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            out.add(path)
            out |= key_tree(value, path)
    return out


def check_manifests() -> None:
    if not LIBRARY.exists():
        fail(f"expert library missing: {LIBRARY}")
        return
    seen: set[str] = set()
    for entry in sorted(LIBRARY.iterdir()):
        if not entry.is_dir():
            continue
        manifest_path = entry / "manifest.json"
        if not manifest_path.exists():
            # Some library folders only carry skills/ or scripts/ payloads for
            # market installs. A folder is an intended package only when it has
            # content files, and that package must then have a manifest.
            if any((entry / name).exists() for name in ("SOUL.md", "IDENTITY.md", "AGENTS.md")):
                fail(f"{entry.name}: package content without manifest.json")
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            fail(f"{entry.name}: manifest.json is not valid JSON ({exc})")
            continue
        missing = MANIFEST_KEYS - set(data)
        if missing:
            fail(f"{entry.name}: manifest missing {sorted(missing)}")
        if data.get("id") != entry.name:
            fail(f"{entry.name}: manifest id is {data.get('id')!r}, directory says otherwise")
        if entry.name in seen:
            fail(f"{entry.name}: duplicate expert id")
        seen.add(entry.name)
        for rel in data.get("prompt_files") or []:
            if not (entry / rel).exists():
                fail(f"{entry.name}: prompt file {rel} missing")


def check_team_templates() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from octop.infra.agents.teams.templates import TEMPLATES
    except Exception as exc:  # noqa: BLE001 - report, do not crash
        fail(f"cannot import team templates: {exc}")
        return
    available = {entry.name for entry in LIBRARY.iterdir() if (entry / "manifest.json").exists()}
    for template in TEMPLATES:
        for slug in template.all_slugs():
            if slug not in available:
                fail(f"template {template.id}: unknown expert slug {slug!r}")


def check_locale_parity() -> None:
    for folder in (BACKEND_LOCALES, DASHBOARD_LOCALES):
        zh = folder / "zh.json"
        en = folder / "en.json"
        if not zh.exists() or not en.exists():
            fail(f"{folder}: zh.json and en.json must both exist")
            continue
        zh_keys = key_tree(json.loads(zh.read_text(encoding="utf-8")))
        en_keys = key_tree(json.loads(en.read_text(encoding="utf-8")))
        only_zh = sorted(zh_keys - en_keys)[:5]
        only_en = sorted(en_keys - zh_keys)[:5]
        if only_zh:
            fail(f"{folder}: keys only in zh.json {only_zh}")
        if only_en:
            fail(f"{folder}: keys only in en.json {only_en}")


def check_staged_paths() -> None:
    """Hard bans that are decidable from the staged file list.

    CI checkouts have nothing staged, so this is a no-op there and a real gate
    in the pre-commit hook.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
    except OSError:
        return
    for path in out.splitlines():
        if path.startswith("src/octop/dashboard/"):
            fail(f"{path}: built dashboard is generated; edit dashboard/ and rebuild")
        if path.startswith("data/portable/"):
            fail(f"{path}: data/portable is a shipped dependency; never patch it")


REQUIRED_DOCS = (
    "CODING_STANDARDS.md",
    "docs/UI-SPEC.md",
    "docs/agent-notes/patterns.md",
    "docs/agent-notes/local-dev.md",
    "docs/agent-notes/bombadil.md",
    "docs/agent-notes/tooling.md",
    "docs/agent-notes/verification.md",
    "docs/agent-notes/fast-verification.md",
    "docs/experts/README.md",
    "docs/experts/design.md",
    "docs/experts/start.md",
    "docs/experts/contract.md",
)


def check_docs() -> None:
    """A pointer to a missing file is worse than no pointer."""
    for rel in REQUIRED_DOCS:
        if not (ROOT / rel).exists():
            fail(f"missing documented file: {rel}")


HISTORY_MARKERS = re.compile(
    r"(已修|修复了|改回|改为|曾经|之前是|原来|已废弃|未建|不再使用"
    r"|previously|used to|no longer|deprecated|fix for)"
)


def check_comment_archaeology() -> None:
    """Comments describe the code. History belongs in the commit and the test name."""
    try:
        diff = subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "diff",
                "--cached",
                "--unified=0",
                "--",
                "*.py",
                "*.ts",
                "*.tsx",
                "*.less",
                "*.css",
            ],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
    except OSError:
        return
    for line in diff.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        text = line[1:].strip()
        if not text.startswith(("#", "//", "/*", "*", "<!--", "--")):
            continue
        if "noqa" in text or "type: ignore" in text:
            continue
        if HISTORY_MARKERS.search(text):
            fail(f"history-style comment: {text[:90]}")


DOC_HISTORY = re.compile(r"(之前是|曾经|已修|previously|used to|no longer)")

OWNED_DOCS = (
    "AGENTS.md",
    "docs/UI-SPEC.md",
)


def check_doc_archaeology() -> None:
    """The docs state rules, not what the rules replaced."""
    targets = [ROOT / name for name in OWNED_DOCS]
    targets += sorted((ROOT / "docs/agent-notes").glob("*.md"))
    targets += sorted((ROOT / "docs/experts").glob("*.md"))
    for path in targets:
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if DOC_HISTORY.search(line):
                rel = path.relative_to(ROOT).as_posix()
                fail(f"{rel}:{number}: history-style wording: {line.strip()[:80]}")


AUTONOMY_BREACH = re.compile(
    r"(停下汇报|停下等待|请示|等待确认|等用户确认"
    r"|pause for approval|wait for approval|wait for confirmation|stop and report)"
)


def check_autonomy_wording() -> None:
    """A rule that hands control back mid-task is how a run stalls."""
    targets = [ROOT / "AGENTS.md", ROOT / "CODING_STANDARDS.md"]
    targets += sorted((ROOT / "docs/agent-notes").glob("*.md"))
    targets += sorted((ROOT / "docs/experts").glob("*.md"))
    for path in targets:
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if AUTONOMY_BREACH.search(line):
                rel = path.relative_to(ROOT).as_posix()
                fail(f"{rel}:{number}: hands control back mid-task: {line.strip()[:70]}")


TRANSITION_NARRATION = re.compile(
    r"(落地形态|目标形态|在此之前不引入|两套 turn 路径|暂不引入|双轨|过渡方案|过渡期"
    r"|future work|target state|for now we keep both)"
)


def check_transition_narration() -> None:
    """One shape per place. A doc that keeps a target and a current version
    leaves the reader guessing which one is true."""
    targets = [ROOT / "AGENTS.md", ROOT / "CODING_STANDARDS.md"]
    targets += sorted((ROOT / "docs/agent-notes").glob("*.md"))
    targets += sorted((ROOT / "docs/experts").glob("*.md"))
    for path in targets:
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if TRANSITION_NARRATION.search(line):
                rel = path.relative_to(ROOT).as_posix()
                fail(f"{rel}:{number}: keeps a target and a current shape: {line.strip()[:70]}")


def check_incremental_test_path() -> None:
    """The fast path must exist, or every check costs the whole suite.

    A repository that only offers the full run makes the full run the default,
    and the full run is the one that fills the disk and burns an hour.
    """
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for target in ("test-affected", "test-frontend-affected", "test-affected-all"):
        if f"{target}:" not in makefile:
            fail(f"Makefile has no {target} target; the incremental test path is missing")

    # The script is the path that works without make, which some machines
    # do not have.
    script = ROOT / "scripts/test_affected.py"
    if not script.exists():
        fail("scripts/test_affected.py is missing; the incremental path needs a way in")
    else:
        text = script.read_text(encoding="utf-8")
        if "--testmon" not in text:
            fail("scripts/test_affected.py does not use pytest --testmon")
        if "vitest" not in text:
            fail("scripts/test_affected.py does not run vitest")

    repair = ROOT / "scripts/repair_testmon_db.py"
    if not repair.exists():
        fail("scripts/repair_testmon_db.py is missing; an interrupted test run leaves testmon unable to select")


def main() -> int:
    check_manifests()
    check_team_templates()
    check_locale_parity()
    check_staged_paths()
    check_docs()
    check_comment_archaeology()
    check_doc_archaeology()
    check_autonomy_wording()
    check_transition_narration()
    check_incremental_test_path()
    if failures:
        print(f"check-standards: {len(failures)} problem(s)")
        for item in failures:
            print(" -", item)
        return 1
    print("check-standards: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
