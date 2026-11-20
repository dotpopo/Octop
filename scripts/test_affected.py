"""Run only the tests the working tree affected.

The full suites are the acceptance check, not the working check: the backend
takes 10m40s and the frontend 17m47s, and neither answer changes while the
code is still being edited. This runs the narrow set instead.

Backend: ``pytest --testmon`` selects the tests whose covered source lines
moved. Frontend: ``vitest run --changed HEAD`` selects the files the tree
touched.

An interrupted test run leaves the testmon database without fingerprints,
which makes testmon select everything; this repairs that first.

Usage:
    python scripts/test_affected.py            # both, what the tree touched
    python scripts/test_affected.py backend
    python scripts/test_affected.py frontend
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboard"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"


def run(label: str, command: list[str], cwd: Path) -> int:
    print(f"\n[{label}] {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=cwd)
    return result.returncode


def repair_testmon() -> None:
    """Fill in the fingerprints an interrupted run left empty."""
    run("repair-testmon", [str(PYTHON), "scripts/repair_testmon_db.py"], ROOT)


def backend() -> int:
    repair_testmon()
    return run("pytest: affected", [str(PYTHON), "-m", "pytest", "--testmon"], ROOT)


def changed_frontend_tests() -> list[str]:
    """The test files the working tree touched, as vitest paths.

    Two sources, both cheap:

    1. A test file that changed runs itself.
    2. A source file that changed runs the test beside it — the repo keeps
       ``Foo.tsx`` and ``Foo.test.tsx`` together, so the name maps.

    ``vitest --changed`` also finds the files a change *reaches* through the
    import graph, but it builds that graph first: 60s against the 20s that
    naming the files costs. The name mapping covers the common case at a
    fraction of the price; a change that reaches a test in another directory
    needs the full run, which is what the acceptance check is for.
    """
    result = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    prefix = "dashboard/"
    changed: list[str] = []
    for line in result.stdout.splitlines():
        if line.startswith(prefix):
            changed.append(line[len(prefix) :])

    tests: set[str] = set()
    for relative in changed:
        if relative.endswith((".test.ts", ".test.tsx")):
            tests.add(relative)
            continue
        if not relative.endswith((".ts", ".tsx")):
            continue
        stem = relative[: -len(".ts")] if relative.endswith(".ts") else relative[: -len(".tsx")]
        for suffix in (".test.ts", ".test.tsx"):
            candidate = stem + suffix
            if (DASHBOARD / candidate).is_file():
                tests.add(candidate)
    return sorted(tests)


def frontend() -> int:
    tests = changed_frontend_tests()
    if not tests:
        # Vitest with no file arguments runs the whole suite. That is the
        # opposite of what this script is for, and it is what an empty change
        # set would otherwise trigger.
        print("[vitest: affected] no frontend test file changed — nothing to run")
        return 0

    # On Windows `npx` is a .cmd shim, which subprocess cannot exec directly.
    npx = "npx.cmd" if sys.platform == "win32" else "npx"
    print(f"[vitest: affected] {len(tests)} changed test file(s)")
    return run("vitest: affected", [npx, "vitest", "run", *tests], DASHBOARD)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target",
        nargs="?",
        default="all",
        choices=["all", "backend", "frontend"],
        help="which suite to run (default: all)",
    )
    args = parser.parse_args()

    backend_status = backend() if args.target in ("all", "backend") else 0
    frontend_status = frontend() if args.target in ("all", "frontend") else 0

    return backend_status or frontend_status


if __name__ == "__main__":
    sys.exit(main())
